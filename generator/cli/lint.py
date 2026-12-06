import contextlib
import json
import sys

import click
from googleapiclient.errors import HttpError

from ..tablint import drive as tabs
from ..tablint.inventory import Inventory, markdown
from ..tablint.model import from_docs_json
from ..tablint.report import count_line, errors, json_report, rule_counts, text_lines
from ..tablint.rules import select_rules
from .utils import _resolve_file_id

# Exit codes: 0 clean or only warnings, 1 errors found, 2 tab not found,
# ambiguous or unreadable.
EXIT_NOT_FOUND = 2


@click.command("lint")
@click.argument("tab", nargs=-1)
@click.option(
    "--edition",
    "-e",
    help="Lint every song in this edition instead of a single TAB; 'all' for "
    "every tab in the song sheet folders.",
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
    Exits 1 if an error is found (warnings alone exit 0), 2 if a tab can't be
    found or read, or the
    name matches more than one tab.
    """
    if bool(tab) == bool(edition):
        raise click.UsageError("Pass either a TAB or --edition.")
    select, ignore = _split(select), _split(ignore)
    try:
        select_rules(select, ignore)
    except ValueError as e:
        raise click.UsageError(str(e)) from e

    try:
        c = tabs.clients()
    except RuntimeError as e:
        click.echo(f"Error: {e}.", err=True)
        raise click.Abort() from e

    # Lookup chatter goes to stderr so --format json stays parseable.
    with contextlib.redirect_stdout(sys.stderr):
        if edition:
            try:
                _, files = tabs.edition_files(c, edition)
            except LookupError as e:
                raise click.BadParameter(str(e), param_hint="--edition") from e
        else:
            try:
                file_id = _resolve_file_id(
                    c.gdrive, " ".join(tab), list(folders) or None
                )
            except click.Abort:
                ctx.exit(EXIT_NOT_FOUND)
            files = c.gdrive.get_files_metadata_by_ids([file_id])
            if not files:
                click.echo(f"Error: can't open tab {file_id}.", err=True)
                ctx.exit(EXIT_NOT_FOUND)

    results, unreadable = [], []
    for f in files:
        try:
            results.append((f, tabs.lint_file(c, f, select=select, ignore=ignore)))
        except HttpError as e:
            click.echo(f"Error: can't read {f.name} ({f.id}): {e.reason}", err=True)
            unreadable.append(f)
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
        click.echo(count_line(findings))

    if unreadable:
        ctx.exit(EXIT_NOT_FOUND)
    # Warnings are reported but, unlike errors, don't fail the run.
    if any(errors(findings) for _, findings in results):
        ctx.exit(1)


def _split(values: tuple[str, ...]) -> set[str]:
    """Flatten repeatable, comma-separated option values."""
    return {v.strip() for value in values for v in value.split(",") if v.strip()}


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
    click.echo(count_line(all_findings, f" in {dirty} of {len(results)} tab(s)"))


@click.command("chord-spellings")
@click.option(
    "--edition",
    "-e",
    default=tabs.ALL_TABS,
    show_default=True,
    help="Edition to survey; 'all' for every tab in the song sheet folders.",
)
def chord_spellings(edition):
    """Count how chords are spelled across tabs, as a Markdown report.

    Lines up the ways the same chord is written (Bb / B♭, Cmaj7 / CM7,
    A# / Bb, ...) to decide chord-naming rules, and lists chord look-alikes
    (near misses, other bold brackets).
    """
    try:
        c = tabs.clients()
    except RuntimeError as e:
        click.echo(f"Error: {e}.", err=True)
        raise click.Abort() from e
    with contextlib.redirect_stdout(sys.stderr):
        try:
            title, files = tabs.edition_files(c, edition)
        except LookupError as e:
            raise click.BadParameter(str(e), param_hint="--edition") from e
    inv = Inventory()
    for i, f in enumerate(files, 1):
        click.echo(f"[{i}/{len(files)}] {f.name}", err=True)
        try:
            inv.add(from_docs_json(tabs.fetch_document(c, f.id), f.name), f.name)
        except HttpError as e:
            click.echo(f"Warning: can't read {f.name} ({f.id}): {e.reason}", err=True)
    click.echo(markdown(inv, title), nl=False)
