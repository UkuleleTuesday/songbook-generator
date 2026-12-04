import json

import pytest
from click.testing import CliRunner

from ..cli import cli
from ..tablint.test_rules import _run, _template_like
from ..worker.models import File

DOC_ID = "1Cy-Q2_UbpWLl_wok01gpHt2HtAQ4ICweciVg0690ltk"


@pytest.fixture
def runner():
    return CliRunner()


def _mock_services(mocker, document, found=None):
    """Patch the Drive and Docs plumbing behind `lint`."""
    mocker.patch("generator.cli.lint.get_credentials")
    mocker.patch("generator.cli.lint.init_cache")
    docs = mocker.Mock()
    docs.documents.return_value.get.return_value.execute.return_value = document
    mocker.patch(
        "generator.cli.lint.build",
        side_effect=lambda name, *a, **kw: docs if name == "docs" else mocker.Mock(),
    )
    gdrive = mocker.Mock()
    gdrive.search_files_by_name.return_value = found or []
    gdrive.get_files_metadata_by_ids.side_effect = lambda ids: [
        File(id=ids[0], name="Song - Artist")
    ]
    mocker.patch("generator.cli.lint.GoogleDriveClient", return_value=gdrive)
    return gdrive, docs


def _messy_doc():
    doc = _template_like()
    # An unbolded chord and a "?" in the lyrics.
    doc["body"]["content"].append(
        {"paragraph": {"elements": [_run("(C)why not?\n")]}}
    )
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
