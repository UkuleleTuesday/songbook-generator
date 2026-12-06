import json

import pytest
from googleapiclient.errors import HttpError

from ..tablint.drive import GDOC_MIME
from ..tablint.testing import run, template_like
from ..worker.models import File
from . import lint as api_lint
from .main import api_main

SONG_FOLDER = "song-sheets-folder"


class _Req:
    def __init__(self, path, **args):
        self.method = "GET"
        self.path = path
        self.args = args


@pytest.fixture
def clients(mocker):
    mocker.patch("generator.api.main._get_services", return_value=_services(mocker))
    mocker.patch(
        "generator.tablint.drive.get_settings",
        return_value=mocker.Mock(
            song_sheets=mocker.Mock(folder_ids=[SONG_FOLDER]),
            google_cloud=mocker.Mock(drive_client=mocker.Mock(api_retries=0)),
        ),
    )
    mocker.patch(
        "generator.api.lint.get_settings",
        return_value=mocker.Mock(song_sheets=mocker.Mock(folder_ids=[SONG_FOLDER])),
    )
    c = mocker.Mock()
    mocker.patch.object(api_lint, "_clients", c)
    return c


def _services(mocker):
    tracer = mocker.MagicMock()
    return {"tracer": tracer}


def _get(path, **args):
    body, status, headers = api_main(_Req(path, **args))
    assert headers["Access-Control-Allow-Origin"] == "*"
    return json.loads(body), status


def _doc_file(id="doc1", name="Song - Artist", parents=(SONG_FOLDER,)):
    return File(id=id, name=name, mimeType=GDOC_MIME, parents=list(parents))


def _messy_doc():
    doc = template_like()
    doc["body"]["content"].append({"paragraph": {"elements": [run("(C)why not?\n")]}})
    return doc


def test_rules_lists_every_rule(clients):
    body, status = _get("/lint/rules")

    assert status == 200
    codes = [r["code"] for r in body["rules"]]
    assert codes == sorted(codes) and "T001" in codes
    assert all(r["summary"] and r["title"] for r in body["rules"])
    assert {r["severity"] for r in body["rules"]} == {"error", "warning"}


def test_tab_returns_report(clients):
    clients.gdrive.get_files_metadata_by_ids.return_value = [_doc_file()]
    clients.docs.documents.return_value.get.return_value.execute.return_value = (
        _messy_doc()
    )

    body, status = _get("/lint/tab", id="doc1")

    assert status == 200
    assert body["tab"]["name"] == "Song - Artist"
    assert body["count"] == len(body["findings"]) > 0
    assert {"code", "rule", "line", "message", "quote"} <= set(body["findings"][0])


def test_tab_outside_song_sheet_folders_is_refused(clients):
    clients.gdrive.get_files_metadata_by_ids.return_value = [
        _doc_file(parents=["somewhere-else"])
    ]

    clients.docs.documents.return_value.get.return_value.execute.return_value = (
        _messy_doc()
    )

    body, status = _get("/lint/tab", id="doc1")

    assert status == 403
    assert set(body) == {"error"}  # nothing from the document leaks out


def test_unknown_tab_is_404(clients):
    clients.gdrive.get_files_metadata_by_ids.return_value = []

    _, status = _get("/lint/tab", id="nope")

    assert status == 404


def test_unreadable_tab_is_502(clients, mocker):
    clients.gdrive.get_files_metadata_by_ids.return_value = [_doc_file()]
    clients.docs.documents.return_value.get.return_value.execute.side_effect = (
        HttpError(mocker.Mock(status=403, reason="Forbidden"), b"")
    )

    body, status = _get("/lint/tab", id="doc1")

    assert status == 502
    assert "Song - Artist" in body["error"]


def test_tab_without_id_is_400(clients):
    _, status = _get("/lint/tab")

    assert status == 400


def test_search_returns_google_docs_only(clients):
    clients.gdrive.search_files_by_name.return_value = [
        _doc_file(id="a", name="Wonderwall - Oasis"),
        File(id="b", name="Wonderwall - Oasis.pdf", mimeType="application/pdf"),
    ]

    body, status = _get("/lint/search", q=" wonderwall ")

    assert status == 200
    assert [t["id"] for t in body["tabs"]] == ["a"]
    clients.gdrive.search_files_by_name.assert_called_once_with(
        "wonderwall", [SONG_FOLDER]
    )


def test_edition_lists_its_tabs(clients, mocker):
    mocker.patch(
        "generator.api.lint.tabs.edition_files",
        return_value=("Current", [_doc_file(id="a"), _doc_file(id="b")]),
    )

    body, status = _get("/lint/edition", id="current")

    assert status == 200
    assert body["edition"] == {"id": "current", "title": "Current"}
    assert [t["id"] for t in body["tabs"]] == ["a", "b"]


def test_unknown_edition_is_404(clients, mocker):
    mocker.patch(
        "generator.api.lint.tabs.edition_files",
        side_effect=LookupError("edition 'x' not found"),
    )

    body, status = _get("/lint/edition", id="x")

    assert status == 404
    assert "not found" in body["error"]


def test_unknown_lint_path_falls_through_to_job_lookup(clients, mocker):
    handle_get_job = mocker.patch(
        "generator.api.main.handle_get_job", return_value=("{}", 404, {})
    )

    api_main(_Req("/lint/nope"))

    handle_get_job.assert_called_once()
