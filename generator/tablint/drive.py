"""Fetch tabs from Drive and Docs for linting.

Shared by the ``songbook-tools lint`` command and the API's ``/lint`` routes.
"""

from dataclasses import dataclass

from googleapiclient.discovery import build

from ..common.config import get_settings
from ..common.filters import parse_filters
from ..common.gdrive import GoogleDriveClient
from ..worker.gcp import get_credentials
from ..worker.models import File
from .model import Finding, from_docs_json
from .rules import lint

GDOC_MIME = "application/vnd.google-apps.document"
# Not an edition: every tab in the song sheet folders, whatever its status.
ALL_TABS = "all"
ALL_TABS_TITLE = "All tabs"


@dataclass
class Clients:
    docs: object
    drive: object
    gdrive: GoogleDriveClient


def clients(cache=None) -> Clients:
    """Docs and Drive clients acting as the tab-linter service account."""
    settings = get_settings()
    credential_config = settings.google_cloud.credentials.get("tab-linter")
    if not credential_config:
        raise RuntimeError("credential config 'tab-linter' not found")
    creds = get_credentials(
        scopes=credential_config.scopes, target_principal=credential_config.principal
    )
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    docs = build("docs", "v1", credentials=creds, cache_discovery=False)
    return Clients(docs, drive, GoogleDriveClient(cache=cache, drive=drive))


def fetch_document(c: Clients, file_id: str) -> dict:
    """The Docs API document, with every tab's content. Raises HttpError."""
    return (
        c.docs.documents()
        .get(documentId=file_id, includeTabsContent=True)
        .execute(num_retries=get_settings().google_cloud.drive_client.api_retries)
    )


def lint_file(c: Clients, f: File, select=(), ignore=()) -> list[Finding]:
    """Read one Google Doc and lint it. Raises HttpError if it can't be read."""
    document = fetch_document(c, f.id)
    return lint(from_docs_json(document, f.name), select=select, ignore=ignore)


def edition_files(c: Clients, edition_id: str) -> tuple[str, list[File]]:
    """The title and the Google Docs songs of an edition.

    *edition_id* is a configured edition's id, the Drive folder id of a
    ``.songbook.yaml`` edition, or ``all`` for every tab in the song sheet
    folders. Raises LookupError if it is none of those.
    """
    # Imported here: the worker modules pull in PDF tooling the API only needs
    # for this path.
    from ..worker.pdf import (
        _song_source_for,
        collect_and_sort_files,
        load_edition_from_drive_folder,
    )

    settings = get_settings()
    if edition_id == ALL_TABS:
        files = collect_and_sort_files(
            song_source=_song_source_for(c.gdrive),
            source_folders=settings.song_sheets.folder_ids,
        )
        return ALL_TABS_TITLE, [f for f in files if f.mimeType == GDOC_MIME]
    edition = next((e for e in settings.editions if e.id == edition_id), None)
    files = None
    if edition is None:
        try:
            edition, files = load_edition_from_drive_folder(c.gdrive, edition_id)
        except ValueError as e:
            raise LookupError(f"edition '{edition_id}' not found: {e}") from e
    if files is None:
        files = collect_and_sort_files(
            song_source=_song_source_for(c.gdrive),
            source_folders=settings.song_sheets.folder_ids,
            client_filter=parse_filters(edition.sections.songs.filters),
        )
    return edition.title, [f for f in files if f.mimeType == GDOC_MIME]


def in_song_sheet_folders(f: File) -> bool:
    """Whether *f* lives directly in one of the song sheet folders."""
    return bool(set(f.parents or ()) & set(get_settings().song_sheets.folder_ids))
