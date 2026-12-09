import os
import json
import uuid
from datetime import datetime, timedelta
from google.auth.exceptions import GoogleAuthError
from google.cloud import pubsub_v1, firestore
from googleapiclient.errors import HttpError
from loguru import logger

# Initialize tracing
from ..common.tracing import get_tracer, setup_tracing
from ..common.config import get_settings
from ..common.gdrive import GoogleDriveClient, client as build_drive_client
from ..common.editions import resolve_editions, scan_drive_editions, validate_config_ref
from ..worker.gcp import get_credentials
from .lint import handle_lint

_DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"

# Cache for initialized clients to avoid re-initialization on warm starts
_services = None
_drive_client = None


def _get_services():
    """Initializes and returns services, using a cache for warm starts."""
    global _services
    if _services is not None:
        return _services

    project_id = os.environ["GOOGLE_CLOUD_PROJECT"]
    service_name = os.environ.get("K_SERVICE", "songbook-generator-api")
    os.environ["GCP_PROJECT_ID"] = project_id
    setup_tracing(service_name)
    tracer = get_tracer(__name__)

    pubsub_topic = os.environ["PUBSUB_TOPIC"]
    firestore_collection = os.environ["FIRESTORE_COLLECTION"]
    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(project_id, pubsub_topic)
    db = firestore.Client(project=project_id, database=os.getenv("FIRESTORE_DATABASE"))

    _services = {
        "tracer": tracer,
        "db": db,
        "publisher": publisher,
        "topic_path": topic_path,
        "firestore_collection": firestore_collection,
    }
    return _services


def _get_drive_client():
    """Lazily initializes and returns a GoogleDriveClient for Drive scanning.

    Impersonates the ``api`` service account principal so that the API can
    access the same Drive files as the worker and cache updater.
    """
    global _drive_client
    if _drive_client is not None:
        return _drive_client

    tracer = get_tracer(__name__)
    with tracer.start_as_current_span("init_drive_client") as span:
        settings = get_settings()
        credential_config = settings.google_cloud.credentials.get("api")
        if credential_config:
            span.set_attribute("credentials.principal", credential_config.principal)
            span.set_attribute("credentials.scopes", ",".join(credential_config.scopes))
            span.set_attribute("credentials.source", "config:api")
            creds = get_credentials(
                scopes=credential_config.scopes,
                target_principal=credential_config.principal,
            )
        else:
            logger.warning(
                "Credential config 'api' not found; "
                "falling back to ambient credentials for Drive scan."
            )
            span.set_attribute("credentials.source", "ambient")
            span.set_attribute("credentials.scopes", _DRIVE_READONLY_SCOPE)
            creds = get_credentials(scopes=[_DRIVE_READONLY_SCOPE])

        drive = build_drive_client(credentials=creds)
        _drive_client = GoogleDriveClient(cache=None, drive=drive)
    return _drive_client


def _cors_headers():
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
    }


def handle_post(req, services):
    with services["tracer"].start_as_current_span("handle_post") as span:
        logger.info(f"Received POST request with payload: {req.get_data(as_text=True)}")
        payload = req.get_json(silent=True) or {}

        # config_ref is the only externally-supplied part of the GCS config
        # lookup (the worker builds the bucket/path itself), so reject
        # malformed refs here instead of enqueueing a doomed job. The worker
        # re-validates regardless.
        if config_ref := payload.get("config_ref"):
            try:
                validate_config_ref(config_ref)
            except ValueError as e:
                body = json.dumps({"error": str(e)})
                span.set_attribute("response.status_code", 400)
                return (
                    body,
                    400,
                    {**_cors_headers(), "Content-Type": "application/json"},
                )

        job_id = uuid.uuid4().hex

        span.set_attribute("job_id", job_id)
        span.set_attribute("payload_size", len(json.dumps(payload)))

        # 1) Create Firestore job doc
        with services["tracer"].start_as_current_span(
            "create_firestore_job"
        ) as firestore_span:
            job_doc = {
                "status": "QUEUED",
                "created_at": firestore.SERVER_TIMESTAMP,
                "expire_at": datetime.utcnow() + timedelta(minutes=30),
                "params": payload,
            }
            logger.info(f"Creating Firestore job document with ID: {job_id}")
            services["db"].collection(services["firestore_collection"]).document(
                job_id
            ).set(job_doc)
            firestore_span.set_attribute(
                "firestore.collection", services["firestore_collection"]
            )
            firestore_span.set_attribute("firestore.document_id", job_id)

        # 2) Publish Pub/Sub event
        with services["tracer"].start_as_current_span(
            "publish_pubsub_message"
        ) as pubsub_span:
            message = {"job_id": job_id, "params": payload}
            serialized_message = json.dumps(message)
            logger.info(
                f"Publishing message to Pub/Sub topic: {services['topic_path']}"
            )
            future = services["publisher"].publish(
                services["topic_path"], serialized_message.encode("utf-8")
            )
            future.result()
            pubsub_span.set_attribute("pubsub.topic", os.environ["PUBSUB_TOPIC"])
            pubsub_span.set_attribute("pubsub.message_size", len(serialized_message))

        # 3) Return job ID
        body = json.dumps({"job_id": job_id, "status": "queued"})
        span.set_attribute("response.status_code", 200)
        return (body, 200, {**_cors_headers(), "Content-Type": "application/json"})


def handle_get_job(job_id, services):
    with services["tracer"].start_as_current_span("handle_get_job") as span:
        span.set_attribute("job_id", job_id)

        logger.info(f"Fetching Firestore document for job ID: {job_id}")

        with services["tracer"].start_as_current_span(
            "fetch_firestore_document"
        ) as firestore_span:
            doc_ref = (
                services["db"]
                .collection(services["firestore_collection"])
                .document(job_id)
            )
            snapshot = doc_ref.get()
            firestore_span.set_attribute(
                "firestore.collection", services["firestore_collection"]
            )
            firestore_span.set_attribute("firestore.document_id", job_id)
            firestore_span.set_attribute("firestore.document_exists", snapshot.exists)

        logger.info(f"Firestore document exists: {snapshot.exists}")
        if not snapshot.exists:
            body = json.dumps({"error": "job not found", "job_id": job_id})
            span.set_attribute("response.status_code", 404)
            span.set_attribute("error", "job not found")
            return (body, 404, {**_cors_headers(), "Content-Type": "application/json"})

        data = snapshot.to_dict()
        response = {
            "job_id": job_id,
            "status": data.get("status", "").lower(),
        }

        # Add progress information if available
        if "progress" in data:
            response["progress"] = data["progress"]
            span.set_attribute("job.progress", data["progress"])

        if "last_message" in data:
            response["last_message"] = data["last_message"]

        if "result_url" in data:
            response["result_url"] = data["result_url"]
            span.set_attribute("job.has_result_url", True)
        if "created_at" in data:
            ts = data["created_at"]
            try:
                response["created_at"] = ts.isoformat()
            except AttributeError:
                # ts is not a datetime object, can't be formatted.
                # It is optional in the response, so we can ignore.
                pass

        span.set_attribute("job.status", data.get("status", ""))
        span.set_attribute("response.status_code", 200)
        body = json.dumps(response)
        return (body, 200, {**_cors_headers(), "Content-Type": "application/json"})


def handle_get_editions(services):
    """Return all available songbook editions (static config + Drive-detected)."""
    with services["tracer"].start_as_current_span("handle_get_editions") as span:
        settings = get_settings()

        # Always include repo-config editions (from the GCS-published blob
        # when available, baked-in config otherwise)
        config_editions, config_source = resolve_editions()
        editions = [
            {
                "id": e.id,
                "title": e.title,
                "description": e.description,
                "source": "config",
            }
            for e in config_editions
        ]
        span.set_attribute("config_editions_count", len(editions))
        span.set_attribute("config_editions_source", config_source)
        logger.info(
            f"Loaded {len(editions)} edition(s) from repo config "
            f"(source: {config_source})"
        )

        # Attempt to augment with Drive-detected editions
        credential_config = settings.google_cloud.credentials.get("api")
        drive_editions_count = 0
        drive_error = None
        with services["tracer"].start_as_current_span(
            "scan_drive_editions_api"
        ) as drive_span:
            if credential_config:
                drive_span.set_attribute(
                    "credentials.principal", credential_config.principal
                )
                drive_span.set_attribute(
                    "credentials.scopes",
                    ",".join(credential_config.scopes),
                )
                drive_span.set_attribute("credentials.source", "config:api")
            else:
                drive_span.set_attribute("credentials.source", "ambient")
                drive_span.set_attribute("credentials.scopes", _DRIVE_READONLY_SCOPE)
            try:
                gdrive_client = _get_drive_client()
                drive_scan_editions, drive_scan_errors = scan_drive_editions(
                    gdrive_client
                )
                for folder_id, edition in drive_scan_editions:
                    editions.append(
                        {
                            "id": folder_id,
                            "title": edition.title,
                            "description": edition.description,
                            "source": "drive",
                            "folder_id": folder_id,
                        }
                    )
                    drive_editions_count += 1
                for entry in drive_scan_errors:
                    editions.append(
                        {
                            "id": entry.folder_id,
                            "folder_id": entry.folder_id,
                            "folder_name": entry.folder_name,
                            "source": "drive",
                            "status": "error",
                            "error": entry.error,
                        }
                    )
                drive_span.set_attribute(
                    "drive.scan.editions_found", drive_editions_count
                )
                drive_span.set_attribute(
                    "drive.scan.editions_errors", len(drive_scan_errors)
                )
                drive_span.set_attribute("drive.scan.available", True)
                logger.info(
                    f"Drive scan found {drive_editions_count} additional edition(s), "
                    f"{len(drive_scan_errors)} with errors"
                )
            except HttpError as e:
                drive_error = f"Drive API error: {e}"
                drive_span.set_attribute("drive.scan.available", False)
                drive_span.set_attribute("drive.scan.error", drive_error)
                logger.error(
                    f"handle_get_editions: Drive API error scanning for editions "
                    f"(HTTP {e.resp.status if e.resp else 'unknown'}): {e}"
                )
            except GoogleAuthError as e:
                drive_error = f"Drive auth error ({type(e).__name__}): {e}"
                drive_span.set_attribute("drive.scan.available", False)
                drive_span.set_attribute("drive.scan.error", drive_error)
                logger.error(
                    f"handle_get_editions: auth error scanning Drive for editions "
                    f"({type(e).__name__}): {e}"
                )

        span.set_attribute("drive_editions_count", drive_editions_count)
        span.set_attribute("total_editions_count", len(editions))
        span.set_attribute("drive.scan.available", drive_error is None)

        response: dict = {"editions": editions}
        if drive_error:
            response["drive_error"] = drive_error

        body = json.dumps(response)
        span.set_attribute("response.status_code", 200)
        return (body, 200, {**_cors_headers(), "Content-Type": "application/json"})


def api_main(req):
    services = _get_services()
    with services["tracer"].start_as_current_span("api_main") as span:
        span.set_attribute("http.method", req.method)
        span.set_attribute("http.path", req.path)

        # CORS preflight
        if req.method == "OPTIONS":
            span.set_attribute("request.type", "cors_preflight")
            return ("", 204, _cors_headers())

        # POST to enqueue new job
        if req.method == "POST" and req.path == "/":
            logger.info("Handling POST request at root path")
            span.set_attribute("request.type", "enqueue_job")
            return handle_post(req, services)

        # GET healthcheck at root
        if req.method == "GET" and req.path == "/":
            logger.info("Handling GET healthcheck at root path")
            span.set_attribute("request.type", "healthcheck")
            return ("OK", 200, _cors_headers())

        # GET all available editions
        if req.method == "GET" and req.path == "/editions":
            logger.info("Handling GET request for editions")
            span.set_attribute("request.type", "get_editions")
            return handle_get_editions(services)

        # GET /lint/... : lint song sheets for the UI's Lint tab
        if req.method == "GET" and req.path.startswith("/lint/"):
            span.set_attribute("request.type", "lint")
            response = handle_lint(req, _cors_headers())
            if response is not None:
                return response

        # GET job status at /{job_id}
        if req.method == "GET":
            # strip leading slash
            job_id = req.path.lstrip("/")
            if job_id:
                logger.info(f"Handling GET request for job ID: {job_id}")
                span.set_attribute("request.type", "get_job_status")
                return handle_get_job(job_id, services)

        logger.error(f"Unhandled request method: {req.method}, path: {req.path}")
        span.set_attribute("request.type", "unhandled")
        span.set_attribute("error", "method not allowed")
        return ("Method Not Allowed", 405, _cors_headers())
