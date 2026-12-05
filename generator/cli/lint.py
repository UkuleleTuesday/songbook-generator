import contextlib
import json
import sys

import click
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from ..common.caching import init_cache
from ..common.config import get_settings
from ..common.filters import parse_filters
from ..common.gdrive import GoogleDriveClient
from ..tablint.report import json_report, rule_counts, text_lines
from ..tablint.model import from_docs_json
from ..tablint.rules import lint, select_rules
from ..worker.gcp import get_credentials
from ..worker.pdf import _make_song_source, collect_and_sort_files
from .utils import _resolve_file_id

# Exit codes: 0 clean, 1 issues found, 2 tab not found, ambiguous or unreadable.
EXIT_NOT_FOUND = 2
GDOC_MIME = "application/vnd.google-apps.document"


@click.command("lint")
@click.argument("tab", nargs=-1)
@click.option(
    "--edition",
    "-e",
    help="Lint every song in this edition instead of a single TAB.",
)
@click.option(
    "--folder",
    "-f",
    "folders",
    multiple=True,
    help="Drive folder ID to search for TAB by name (can be passed multiple "
    "times). Defaults to the song sheet folders.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="text for people; json for scripts.",
)
@click.option(
    "--statistics",
    is_flag=True,
    help="Show a count per rule instead of every issue (text format).",
)
@click.option(
    "--select",
    "select",
    multiple=True,
    help="Only run these rules, by code (T003) or name (instruction-style). "
    "Repeatable, or comma-separated.",
)
@click.option(
    "--ignore",
    "ignore",
    multiple=True,
    help="Skip these rules, by code or name. Repeatable, or comma-separated.",
)
@click.pass_context
def lint_tab(ctx, tab, edition, folders, output_format, statistics, select, ignore):
    """Check tabs against the mechanical rules of the tabbing guide.

    TAB is a Drive file ID or (part of) the tab's name; quotes around a name
    are optional. Use --edition instead to lint every song in an edition.
    Exits 1 if anything is found, 2 if a tab can't be found or read, or the
    name matches more than one tab.
    """
    if bool(tab) == bool(edition):
        raise click.UsageError("Pass either a TAB or --edition.")
    select, ignore = _split(select), _split(ignore)
    try:
        select_rules(select, ignore)
    except ValueError as e:
        raise click.UsageError(str(e)) from e

    settings = get_settings()
    credential_config = settings.google_cloud.credentials.get("tab-linter")
    if not credential_config:
        click.echo("Error: credential config 'tab-linter' not found.", err=True)
        raise click.Abort()

    creds = get_credentials(
        scopes=credential_config.scopes, target_principal=credential_config.principal
    )
    docs = build("docs", "v1", credentials=creds)
    drive = build("drive", "v3", credentials=creds)
    cache = init_cache()
    gdrive_client = GoogleDriveClient(cache=cache, drive=drive)

    # Lookup chatter goes to stderr so --format json stays parseable.
    with contextlib.redirect_stdout(sys.stderr):
        if edition:
            files = _edition_files(settings, edition, drive, cache)
        else:
            try:
                file_id = _resolve_file_id(
                    gdrive_client, " ".join(tab), list(folders) or None
                )
            except click.Abort:
                ctx.exit(EXIT_NOT_FOUND)
            files = gdrive_client.get_files_metadata_by_ids([file_id])
            if not files:
                click.echo(f"Error: can't open tab {file_id}.", err=True)
                ctx.exit(EXIT_NOT_FOUND)

    results, unreadable = [], []
    for f in files:
        try:
            document = (
                docs.documents().get(documentId=f.id, includeTabsContent=True).execute()
            )
        except HttpError as e:
            click.echo(f"Error: can't read {f.name} ({f.id}): {e.reason}", err=True)
            unreadable.append(f)
            continue
        results.append(
            (f, lint(from_docs_json(document, f.name), select=select, ignore=ignore))
        )
    if not edition and unreadable:
        ctx.exit(EXIT_NOT_FOUND)

    if output_format == "json":
        reports = [json_report(f.id, f.name, findings) for f, findings in results]
        click.echo(
            json.dumps(reports if edition else reports[0], ensure_ascii=False)
            if reports
            else "[]"
        )
    elif edition:
        _echo_edition(results, statistics)
    else:
        f, findings = results[0]
        click.echo(f.name)
        for line in text_lines(findings, statistics):
            click.echo(line)
        click.echo(f"{len(findings)} issue(s) found.")

    if unreadable:
        ctx.exit(EXIT_NOT_FOUND)
    if any(findings for _, findings in results):
        ctx.exit(1)


def _split(values: tuple[str, ...]) -> set[str]:
    """Flatten repeatable, comma-separated option values."""
    return {v.strip() for value in values for v in value.split(",") if v.strip()}


def _edition_files(settings, edition, drive, cache):
    edition_config = next((e for e in settings.editions if e.id == edition), None)
    if not edition_config:
        raise click.BadParameter(f"Edition '{edition}' not found in configuration.")
    files = collect_and_sort_files(
        song_source=_make_song_source(drive, cache),
        source_folders=settings.song_sheets.folder_ids,
        client_filter=parse_filters(edition_config.sections.songs.filters),
    )
    return [f for f in files if f.mimeType == GDOC_MIME]


def _echo_edition(results, statistics):
    all_findings = [finding for _, findings in results for finding in findings]
    if statistics:
        click.echo("Issues per rule:")
        for line in text_lines(all_findings, statistics=True):
            click.echo(line)
        click.echo("Issues per tab:")
        for f, findings in sorted(results, key=lambda r: -len(r[1])):
            counts = ", ".join(
                f"{code}×{n}" for (code, _), n in rule_counts(findings).most_common()
            )
            click.echo(f"  {len(findings):>5}  {f.name}  {counts}".rstrip())
    else:
        for f, findings in results:
            if findings:
                click.echo(f.name)
                for line in text_lines(findings):
                    click.echo(line)
    dirty = sum(1 for _, findings in results if findings)
    click.echo(
        f"{len(all_findings)} issue(s) found in {dirty} of {len(results)} tab(s)."
    )
