"""Layout and formatting rules (guide section "Layout").

The formatting rules need fonts, sizes, margins and underline, which only the
Docs API carries, so they skip tabs built from Markdown.
"""

from __future__ import annotations

from ..model import Tab
from ..text import chord_spans, quote
from .base import rule

# Template v5 values (from the "_UT Tab Template v5_" Doc).
TEMPLATE_FONT = "Verdana"
TEMPLATE_MARGINS = {
    "marginTop": 21.26,
    "marginBottom": 20.41,
    "marginLeft": 36.85,
    "marginRight": 36.85,
}
TITLE_SIZE = 14.0
LEGEND_SIZE = 12.0
BODY_SIZES = {10.0, 11.0, 12.0}
PUNCT_NOT_UNDERLINED = set(",.;:!?")


@rule("T007", "no-tables", guide_rule="No tables or repeat markers")
def no_tables(tab: Tab):
    """No tables: write sections out instead of boxing them."""
    if tab.has_table:
        yield 0, "", "tables (boxes around sections) aren't used: write sections out"


@rule("T008", "untouched-formatting", guide_rule="Untouched formatting")
def untouched_formatting(tab: Tab):
    """The template's font family and margins never change."""
    if tab.source != "docs":
        return
    fonts = {r.font for ln in tab.lines for r in ln.runs if r.text.strip() and r.font}
    for font in sorted(fonts - {TEMPLATE_FONT}):
        yield 0, font, f"font {font} used: tabs use {TEMPLATE_FONT} throughout"
    for key, want in TEMPLATE_MARGINS.items():
        got = tab.margins.get(key)
        if got is not None and abs(got - want) > 0.5:
            yield 0, key, f"{key} is {got:.1f}pt, template is {want:.1f}pt"


@rule("T017", "fixed-sizes", guide_rule="Fixed sizes")
def fixed_sizes(tab: Tab):
    """Title 14pt, legend 12pt, body text 12pt (11 or 10 if needed)."""
    if tab.source != "docs":
        return
    title = tab.title_line
    if title and {r.size for r in title.runs if r.text.strip()} - {TITLE_SIZE}:
        yield title.number, title.text.strip(), "title should be 14pt"
    legend = tab.legend_line
    if legend and {r.size for r in legend.runs if r.text.strip()} - {LEGEND_SIZE}:
        yield legend.number, legend.text.strip(), "legend should be 12pt"
    for line in tab.body_lines:
        bad = {
            r.size for r in line.runs if r.text.strip() and r.size is not None
        } - BODY_SIZES
        if bad:
            sizes = ", ".join(f"{s:g}pt" for s in sorted(bad))
            yield (
                line.number,
                line.text.strip()[:40],
                f"body text at {sizes}: use 12, 11 or 10",
            )


@rule("T009", "underline", guide_rule=None)
def underline(tab: Tab):
    """Underline marks a part's lyrics: never chords or punctuation.

    Not in the guide yet, but reviewers' most common mechanical comment is
    "remove underline" on a chord or a comma.
    """
    if tab.source != "docs":
        return
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        in_chord = [False] * len(text)
        for start, end, body in chord_spans(text):
            in_chord[start:end] = [True] * (end - start)
            if any(styles[i].underline for i in range(start, end)):
                yield (
                    line.number,
                    quote(text, start, end),
                    f"chord ({body}) is underlined: only lyrics are",
                )
        for i, ch in enumerate(text):
            if ch in PUNCT_NOT_UNDERLINED and styles[i].underline and not in_chord[i]:
                yield (
                    line.number,
                    quote(text, i, i + 1),
                    f"'{ch}' is underlined: only lyrics are",
                )
