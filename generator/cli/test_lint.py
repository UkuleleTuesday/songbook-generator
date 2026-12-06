import json

import pytest
from click.testing import CliRunner
from googleapiclient.errors import HttpError

from ..cli import cli
from ..tablint.testing import run as _run, template_like as _template_like
from ..worker.models import File

DOC_ID = "1Cy-Q2_UbpWLl_wok01gpHt2HtAQ4ICweciVg0690ltk"


@pytest.fixture
def runner():
    return CliRunner()


def _mock_services(mocker, document, found=None):
    """Patch the Drive and Docs plumbing behind `lint`."""
    mocker.patch("generator.tablint.drive.get_credentials")
    docs = mocker.Mock()
    docs.documents.return_value.get.return_value.execute.return_value = document
    mocker.patch(
        "generator.tablint.drive.build",
        side_effect=lambda name, *a, **kw: docs if name == "docs" else mocker.Mock(),
    )
    gdrive = mocker.Mock()
    gdrive.search_files_by_name.return_value = found or []
    gdrive.get_files_metadata_by_ids.side_effect = lambda ids: [
        File(id=ids[0], name="Song - Artist")
    ]
    mocker.patch("generator.tablint.drive.GoogleDriveClient", return_value=gdrive)
    return gdrive, docs


def _messy_doc():
    doc = _template_like()
    # An unbolded chord and a "?" in the lyrics.
    doc["body"]["content"].append({"paragraph": {"elements": [_run("(C)why not?\n")]}})
    return doc


def test_clean_tab_exits_0(runner, mocker):
    _, docs = _mock_services(mocker, _template_like())

    result = runner.invoke(cli, ["lint", DOC_ID])

    assert result.exit_code == 0, result.output
    assert "0 issue(s) found." in result.output
    docs.documents.return_value.get.assert_called_once_with(
        documentId=DOC_ID, includeTabsContent=True
    )


def test_issues_exit_1_with_rule_codes(runner, mocker):
    _mock_services(mocker, _messy_doc())

    result = runner.invoke(cli, ["lint", DOC_ID])

    assert result.exit_code == 1, result.output
    assert "T001 chord-style" in result.output
    assert "T004 lyric-punctuation" in result.output


def test_unquoted_name_is_searched_in_the_given_folder(runner, mocker):
    gdrive, _ = _mock_services(
        mocker, _template_like(), found=[File(id=DOC_ID, name="Song - Artist")]
    )

    result = runner.invoke(cli, ["lint", "--folder", "review", "song", "artist"])

    assert result.exit_code == 0, result.output
    gdrive.search_files_by_name.assert_called_once_with("song artist", ["review"])


def test_unknown_name_exits_2(runner, mocker):
    _mock_services(mocker, _template_like(), found=[])

    result = runner.invoke(cli, ["lint", "no such song"])

    assert result.exit_code == 2


def test_ambiguous_name_exits_2(runner, mocker):
    _mock_services(
        mocker,
        _template_like(),
        found=[File(id="a", name="Help!"), File(id="b", name="Help Me Rhonda")],
    )

    result = runner.invoke(cli, ["lint", "help"])

    assert result.exit_code == 2


def test_statistics_counts_per_rule(runner, mocker):
    _mock_services(mocker, _messy_doc())

    result = runner.invoke(cli, ["lint", DOC_ID, "--statistics"])

    assert "1  T001 chord-style" in result.output
    assert "«" not in result.output


def test_json_output_is_parseable(runner, mocker):
    _mock_services(mocker, _messy_doc())

    result = runner.invoke(cli, ["lint", DOC_ID, "--format", "json"])

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["tab"]["id"] == DOC_ID
    assert report["tab"]["url"].endswith(f"/d/{DOC_ID}/edit")
    assert report["count"] == len(report["findings"]) == 2
    assert set(report["statistics"]) == {"T001", "T004"}


def test_needs_a_tab_or_an_edition(runner, mocker):
    _mock_services(mocker, _template_like())

    assert runner.invoke(cli, ["lint"]).exit_code == 2
    assert runner.invoke(cli, ["lint", DOC_ID, "--edition", "current"]).exit_code == 2


def _titled(document, name):
    """Give a fixture document a title line matching its filename."""
    first_run = document["body"]["content"][0]["paragraph"]["elements"][0]
    first_run["textRun"]["content"] = f"{name}\n"
    return document


def _mock_edition(mocker, documents):
    """An edition whose songs are the given {name: document}, plus a PDF."""
    _, docs = _mock_services(mocker, None)
    docs.documents.return_value.get.side_effect = lambda documentId, **kw: mocker.Mock(
        execute=mocker.Mock(return_value=_titled(documents[documentId], documentId))
    )
    mocker.patch("generator.worker.pdf._song_source_for")
    collect = mocker.patch(
        "generator.worker.pdf.collect_and_sort_files",
        return_value=[
            *(
                File(
                    id=name, name=name, mimeType="application/vnd.google-apps.document"
                )
                for name in documents
            ),
            File(id="pdf", name="Scan - Artist", mimeType="application/pdf"),
        ],
    )
    return collect


def test_edition_lints_every_google_doc(runner, mocker):
    collect = _mock_edition(
        mocker, {"Clean - Artist": _template_like(), "Messy - Artist": _messy_doc()}
    )

    result = runner.invoke(cli, ["lint", "--edition", "current"])

    assert result.exit_code == 1, result.output
    assert collect.call_args.kwargs["client_filter"] is not None
    assert "Messy - Artist" in result.output
    assert "Clean - Artist" not in result.output
    assert "Scan - Artist" not in result.output
    assert "2 issue(s) found in 1 of 2 tab(s)." in result.output


def test_edition_statistics_totals_per_rule_and_per_tab(runner, mocker):
    _mock_edition(
        mocker, {"Clean - Artist": _template_like(), "Messy - Artist": _messy_doc()}
    )

    result = runner.invoke(cli, ["lint", "--edition", "current", "--statistics"])

    assert "1  T001 chord-style" in result.output
    assert "2  Messy - Artist  T001×1, T004×1" in result.output
    assert "0  Clean - Artist" in result.output


def test_edition_json_is_a_list_of_reports(runner, mocker):
    _mock_edition(mocker, {"Clean - Artist": _template_like()})

    result = runner.invoke(cli, ["lint", "--edition", "current", "--format", "json"])

    assert result.exit_code == 0, result.output
    assert [r["tab"]["name"] for r in json.loads(result.stdout)] == ["Clean - Artist"]


def test_unknown_edition_is_a_usage_error(runner, mocker):
    _mock_edition(mocker, {})
    mocker.patch(
        "generator.worker.pdf.load_edition_from_drive_folder",
        side_effect=ValueError("No .songbook.yaml found"),
    )

    result = runner.invoke(cli, ["lint", "--edition", "no-such-edition"])

    assert result.exit_code == 2
    assert "not found" in result.output


def test_unreadable_doc_exits_2(runner, mocker):
    _, docs = _mock_services(mocker, None)
    docs.documents.return_value.get.return_value.execute.side_effect = HttpError(
        mocker.Mock(status=403, reason="Forbidden"), b""
    )

    result = runner.invoke(cli, ["lint", DOC_ID])

    assert result.exit_code == 2
    assert "can't read" in result.output


def test_select_and_ignore_rules(runner, mocker):
    _mock_services(mocker, _messy_doc())

    result = runner.invoke(
        cli, ["lint", DOC_ID, "--select", "T001,T004", "--ignore", "lyric-punctuation"]
    )

    assert result.exit_code == 1, result.output
    assert "T001 chord-style" in result.output
    assert "T004" not in result.output


def test_unknown_rule_is_a_usage_error(runner, mocker):
    _mock_services(mocker, _template_like())

    result = runner.invoke(cli, ["lint", DOC_ID, "--ignore", "T999"])

    assert result.exit_code == 2
    assert "unknown rule(s): T999" in result.output


def test_chord_spellings_reports_every_tab(runner, mocker):
    _mock_edition(
        mocker, {"Clean - Artist": _template_like(), "Messy - Artist": _messy_doc()}
    )

    result = runner.invoke(cli, ["chord-spellings", "--edition", "current"])

    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("## Chord spellings: ")
    assert "in 2 tabs." in result.stdout
    assert "| `C` |" in result.stdout


def _warning_only_doc():
    doc = _template_like()
    doc["body"]["content"].append(
        {"paragraph": {"elements": [_run("(X↓↓)\n", bold=True)]}}
    )
    return doc


def test_warnings_alone_exit_0(runner, mocker):
    _mock_services(mocker, _warning_only_doc())

    result = runner.invoke(cli, ["lint", DOC_ID])

    assert result.exit_code == 0, result.output
    assert "T022 muted-strum-run" in result.output
    assert "warning: (X↓↓)" in result.output
    assert "1 issue(s) found. 1 of them are warnings, not blockers." in result.output


def test_json_reports_severity(runner, mocker):
    _mock_services(mocker, _warning_only_doc())

    result = runner.invoke(cli, ["lint", DOC_ID, "--format", "json"])

    report = json.loads(result.stdout)
    assert report["count"] == 1 and report["errors"] == 0
    assert report["findings"][0]["severity"] == "warning"
    assert report["statistics"]["T022"]["severity"] == "warning"
