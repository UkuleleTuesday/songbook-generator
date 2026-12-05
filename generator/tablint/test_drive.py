import pytest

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
