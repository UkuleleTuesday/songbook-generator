import contextlib
import json
import sys

import click
from googleapiclient.discovery import build

from ..common.caching import init_cache
from ..common.config import get_settings
from ..common.gdrive import GoogleDriveClient
from ..tablint.report import json_report, text_lines
from ..tablint.rules import from_docs_json, lint
from ..worker.gcp import get_credentials
from .utils import _resolve_file_id

# Exit codes: 0 clean, 1 issues found, 2 tab not found or ambiguous.
EXIT_NOT_FOUND = 2


@click.command("lint")
@click.argument("tab", nargs=-1, required=True)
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
@click.pass_context
def lint_tab(ctx, tab, folders, output_format, statistics):
    """Check a tab against the mechanical rules of the tabbing guide.

    TAB is a Drive file ID or (part of) the tab's name; quotes around a name
    are optional. Exits 1 if anything is found, 2 if the tab can't be found or
    the name matches more than one tab.
    """
    settings = get_settings()
    credential_config = settings.google_cloud.credentials.get("tab-linter")
    if not credential_config:
        click.echo("Error: credential config 'tab-linter' not found.", err=True)
        raise click.Abort()

    creds = get_credentials(
        scopes=credential_config.scopes, target_principal=credential_config.principal
    )
    docs = build("docs", "v1", credentials=creds)
    gdrive_client = GoogleDriveClient(
        cache=init_cache(), drive=build("drive", "v3", credentials=creds)
    )

    # Lookup chatter goes to stderr so --format json stays parseable.
    with contextlib.redirect_stdout(sys.stderr):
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
    name = files[0].name

    document = (
        docs.documents().get(documentId=file_id, includeTabsContent=True).execute()
    )
    findings = lint(from_docs_json(document, name))

    if output_format == "json":
        click.echo(json.dumps(json_report(file_id, name, findings), ensure_ascii=False))
    else:
        click.echo(name)
        for line in text_lines(findings, statistics):
            click.echo(line)
        click.echo(f"{len(findings)} issue(s) found.")
    if findings:
        ctx.exit(1)
