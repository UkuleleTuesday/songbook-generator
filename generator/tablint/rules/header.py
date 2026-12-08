"""Header rules: title and legend (guide section "Header")."""

from __future__ import annotations

import re

from ..model import Tab
from ..text import (
    BPM_RE,
    GENDER_WORDS_RE,
    TIME_SIG_RE,
    instructions,
    is_label_or_repeat,
    visible,
)
from .base import rule


def _typographic(s: str) -> str:
    """Docs auto-curls quotes in the title line; filenames keep straight ones."""
    return s.translate(str.maketrans("‘’“”", "''\"\""))


@rule("T006", "title", "Title format", guide_rule="Title format")
def title(tab: Tab):
    """The first line is ``Title - Artist`` and matches the filename."""
    line = tab.title_line
    if line is None:
        yield 0, "", "empty document"
        return
    text = re.sub(r"\s+", " ", line.text).strip()
    if " - " not in text:
        yield line.number, text, "title line should be 'Title - Artist'"
    if tab.filename is not None:
        filename = re.sub(r"\s+", " ", tab.filename).strip()
        if _typographic(text) != _typographic(filename):
            yield (
                line.number,
                text,
                f"title line doesn't match the filename '{filename}'",
            )


@rule(
    "T005",
    "tempo-and-count",
    "Tempo and count",
    guide_rule="Tempo and count in the legend",
)
def tempo_and_count(tab: Tab):
    """The legend shows the bpm and the time signature, both in bold."""
    legend = tab.legend_line
    if legend is None:
        yield 0, "", "no legend line with the bpm and time signature"
        return
    text, styles = legend.text, legend.style_at()
    bpm = BPM_RE.search(text)
    sig = TIME_SIG_RE.search(text)
    if bpm is None:
        yield legend.number, text.strip(), "legend has no bpm"
    elif bpm.group(1).upper().startswith("XX"):
        yield legend.number, bpm.group(0), "bpm placeholder not filled in"
    elif not visible(styles, text, bpm.start(), bpm.end(), "bold"):
        yield legend.number, bpm.group(0), "bpm should be bold"
    if sig is None:
        yield legend.number, text.strip(), "legend has no time signature"
    elif not visible(styles, text, sig.start(), sig.end(), "bold"):
        yield legend.number, sig.group(0), "time signature should be bold"


@rule("T015", "legend-order", "Legend order", guide_rule="Legend order")
def legend_order(tab: Tab):
    """Legend items run: indications, decorations, bpm, time signature, strumming."""
    legend = tab.legend_line
    if legend is None:
        return
    bpm = BPM_RE.search(legend.text)
    sig = TIME_SIG_RE.search(legend.text)
    if bpm and sig and sig.start() < bpm.start():
        yield (
            legend.number,
            legend.text.strip(),
            "legend order: bpm comes before the time signature",
        )


@rule("T016", "name-the-parts", "Name the parts", guide_rule="Name the parts")
def name_the_parts(tab: Tab):
    """Vocal parts are named after people, never by gender."""
    legend = tab.legend_line
    if legend is not None:
        for m in GENDER_WORDS_RE.finditer(legend.text):
            yield (
                legend.number,
                m.group(0),
                "vocal parts are named after people, never by gender",
            )
    for line, _, body, quote in instructions(tab):
        if GENDER_WORDS_RE.search(body) and not is_label_or_repeat(body):
            yield (
                line.number,
                quote,
                f"[{body}] names a part by gender: use people's names",
            )
