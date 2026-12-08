"""``/lint`` routes: lint song sheets for the UI's Lint tab.

The UI lints a whole edition by listing its tabs with ``/lint/edition`` and
then calling ``/lint/tab`` for each, so no single request has to read every
document before the function times out, and the report fills in as it goes.

Only tabs in the song sheet folders can be linted: the API is public, and a
report quotes the document's text.
"""

import json
from concurrent.futures import ThreadPoolExecutor

from google.auth.exceptions import GoogleAuthError
from googleapiclient.errors import HttpError
from loguru import logger

from ..common.config import get_settings
from ..tablint import drive as tabs
from ..tablint.model import from_docs_json
from ..tablint.report import json_report
from ..tablint.rules import RULES, lint

_clients = None
# Reads the document while the request checks where it lives: the two Drive
# round trips are most of a request's time.
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lint")


def _get_clients():
    global _clients
    if _clients is None:
        _clients = tabs.clients()
    return _clients


def _tab_ref(f):
    return {
        "id": f.id,
        "name": f.name,
        "url": f"https://docs.google.com/document/d/{f.id}/edit",
    }


def _json(body, status, headers):
    return (
        json.dumps(body, ensure_ascii=False),
        status,
        {**headers, "Content-Type": "application/json"},
    )


def _error(message, status, headers):
    return _json({"error": message}, status, headers)


def handle_rules(headers):
    """Every rule, for the report's legend."""
    rules = [
        {
            "code": r.code,
            "name": r.name,
            "title": r.title,
            "guide_rule": r.guide_rule,
            "severity": r.severity,
            "summary": r.summary,
        }
        for r in RULES
    ]
    return _json({"rules": rules}, 200, headers)


def handle_search(query, headers):
    """Song sheets whose name contains *query*."""
    if not query or not query.strip():
        return _error("pass ?q=<part of a tab's name>", 400, headers)
    c = _get_clients()
    found = c.gdrive.search_files_by_name(
        query.strip(), get_settings().song_sheets.folder_ids
    )
    docs = [f for f in found if f.mimeType == tabs.GDOC_MIME]
    return _json({"tabs": [_tab_ref(f) for f in docs]}, 200, headers)


def handle_edition(edition_id, headers):
    """The tabs of an edition, to lint one by one."""
    if not edition_id:
        return _error("pass ?id=<edition id>", 400, headers)
    c = _get_clients()
    try:
        title, files = tabs.edition_files(c, edition_id)
    except LookupError as e:
        return _error(str(e), 404, headers)
    body = {
        "edition": {"id": edition_id, "title": title},
        "tabs": [_tab_ref(f) for f in files],
    }
    return _json(body, 200, headers)


def handle_tab(file_id, headers):
    """Lint one tab and return its report."""
    if not file_id:
        return _error("pass ?id=<Google Doc id>", 400, headers)
    c = _get_clients()
    # Started now, but only returned once the checks below pass.
    # One short wait on a quota refusal: a web request can't sit out a minute.
    document = _executor.submit(tabs.fetch_document, c, file_id, (5,))
    try:
        files = c.gdrive.get_files_metadata_by_ids([file_id])
    except HttpError:
        files = []
    if not files:
        return _error(f"no tab with id {file_id}", 404, headers)
    f = files[0]
    if f.mimeType != tabs.GDOC_MIME:
        return _error(f"{f.name} is not a Google Doc", 400, headers)
    if not tabs.in_song_sheet_folders(f):
        return _error(
            f"{f.name} is not in the song sheet folders; only tabs there can be linted",
            403,
            headers,
        )
    try:
        findings = lint(from_docs_json(document.result(), f.name))
    except HttpError as e:
        logger.error(f"lint: can't read {f.name} ({f.id}): {e}")
        return _error(f"can't read {f.name}: {e.reason}", 502, headers)
    return _json(json_report(f.id, f.name, findings), 200, headers)


ROUTES = {
    "/lint/rules": lambda req, h: handle_rules(h),
    "/lint/search": lambda req, h: handle_search(req.args.get("q"), h),
    "/lint/edition": lambda req, h: handle_edition(req.args.get("id"), h),
    "/lint/tab": lambda req, h: handle_tab(req.args.get("id"), h),
}


def handle_lint(req, headers):
    """Dispatch a GET under /lint, or return None if the path isn't one."""
    route = ROUTES.get(req.path.rstrip("/"))
    if route is None:
        return None
    try:
        return route(req, headers)
    except (GoogleAuthError, RuntimeError) as e:
        logger.error(f"lint: can't reach Drive as the tab linter: {e}")
        return _error(f"can't reach Drive: {e}", 503, headers)
