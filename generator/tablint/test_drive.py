import pytest
from googleapiclient.errors import HttpError

from ..common.config import Edition
from ..worker.models import File
from . import drive as tabs

DOC = File(id="d", name="Song - Artist", mimeType=tabs.GDOC_MIME)
PDF = File(id="p", name="Scan - Artist", mimeType="application/pdf")


@pytest.fixture
def c(mocker):
    return mocker.Mock()


def test_config_edition_filters_song_sheets(c, mocker):
    collect = mocker.patch(
        "generator.worker.pdf.collect_and_sort_files", return_value=[DOC, PDF]
    )
    mocker.patch("generator.worker.pdf._song_source_for")

    title, files = tabs.edition_files(c, "current")

    assert files == [DOC]
    assert title
    assert collect.call_args.kwargs["client_filter"] is not None


def test_drive_edition_uses_its_songs_folder(c, mocker):
    edition = Edition(id="x", title="Drive book", description="")
    mocker.patch(
        "generator.worker.pdf.load_edition_from_drive_folder",
        return_value=(edition, [PDF, DOC]),
    )
    collect = mocker.patch("generator.worker.pdf.collect_and_sort_files")

    assert tabs.edition_files(c, "folder-id") == ("Drive book", [DOC])
    collect.assert_not_called()


def test_unknown_edition_raises_lookup_error(c, mocker):
    mocker.patch(
        "generator.worker.pdf.load_edition_from_drive_folder",
        side_effect=ValueError("No .songbook.yaml found"),
    )

    with pytest.raises(LookupError, match="not found"):
        tabs.edition_files(c, "nope")


def test_all_is_every_song_sheet_unfiltered(c, mocker):
    collect = mocker.patch(
        "generator.worker.pdf.collect_and_sort_files", return_value=[DOC, PDF]
    )
    mocker.patch("generator.worker.pdf._song_source_for")

    assert tabs.edition_files(c, "all") == ("All tabs", [DOC])
    assert "client_filter" not in collect.call_args.kwargs


def _quota_error(mocker, status=429):
    return HttpError(mocker.Mock(status=status, reason="Too Many Requests"), b"")


@pytest.fixture
def no_sleep(mocker):
    mocker.patch("generator.tablint.drive.get_settings")
    return mocker.patch("generator.tablint.drive.time.sleep")


def test_fetch_document_waits_out_quota_refusals(c, mocker, no_sleep):
    execute = c.docs.documents.return_value.get.return_value.execute
    execute.side_effect = [_quota_error(mocker), _quota_error(mocker), {"ok": 1}]

    assert tabs.fetch_document(c, "doc") == {"ok": 1}
    assert [call.args[0] for call in no_sleep.call_args_list] == [15, 30]


def test_fetch_document_gives_up_after_its_waits(c, mocker, no_sleep):
    c.docs.documents.return_value.get.return_value.execute.side_effect = (
        _quota_error(mocker)
    )

    with pytest.raises(HttpError):
        tabs.fetch_document(c, "doc", quota_waits=(1,))
    assert no_sleep.call_count == 1


def test_fetch_document_does_not_retry_other_errors(c, mocker, no_sleep):
    c.docs.documents.return_value.get.return_value.execute.side_effect = (
        _quota_error(mocker, status=403)
    )

    with pytest.raises(HttpError):
        tabs.fetch_document(c, "doc")
    no_sleep.assert_not_called()
