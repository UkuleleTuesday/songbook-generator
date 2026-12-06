"""Instruction rules (guide section "Instructions")."""

from __future__ import annotations

import re

from ..model import Tab
from ..text import (
    BPM_RE,
    BRACKET_RE,
    PAREN_RE,
    REPEAT_RE,
    SECTION_LABEL_RE,
    TEMPO_WORDS_RE,
    instructions,
    is_chord,
    is_label_or_repeat,
    quote,
    visible,
)
from .base import rule

# A repeat marker at the end of a line, outside brackets: "you x2", "(x2)".
TRAILING_REPEAT_RE = re.compile(
    r"(?:\(\s*)?(?<![\w(])[x×]\s?\d+\s*\)?\s*$", re.IGNORECASE
)


@rule("T003", "instruction-style", "Instruction style", guide_rule="Instruction style")
def instruction_style(tab: Tab):
    """Instructions are italic, lower-case, in square brackets."""
    legend = tab.legend_line
    names = set(re.findall(r"[A-Za-zÀ-ÿ]+", legend.text)) if legend else set()
    for line, m, body, q in instructions(tab):
        if is_label_or_repeat(body):
            continue
        if not visible(line.style_at(), line.text, m.start(), m.end(), "italic"):
            yield line.number, q, f"[{body}] should be italic"
        words = re.findall(r"[^\W\d_]+", body)
        if any(w != w.lower() and w not in names and not is_chord(w) for w in words):
            yield line.number, q, f"[{body}] should be lower-case"
    # (SOLO)-style instructions in round brackets: all-caps, not a chord.
    for line in tab.body_lines:
        for m in PAREN_RE.finditer(line.text):
            body = m.group(1).strip()
            if (
                len(body) >= 3
                and body.isalpha()
                and body.isupper()
                and not is_chord(body)
            ):
                yield (
                    line.number,
                    quote(line.text, m.start(), m.end()),
                    f"({body}) looks like an instruction: use italic lower-case [{body.lower()}]",
                )


@rule("T013", "section-label", "Section label", guide_rule=None)
def section_label(tab: Tab):
    """No section labels such as [Verse 1] or [Chorus]: a blank line separates sections."""
    for line, _, body, q in instructions(tab):
        if SECTION_LABEL_RE.match(body):
            yield (
                line.number,
                q,
                f"[{body}] is a section label: separate sections with a blank line instead",
            )


@rule(
    "T012", "repeat-marker", "Repeat marker", guide_rule="No tables or repeat markers"
)
def repeat_marker(tab: Tab):
    """No repeat markers such as [x2] or [repeat]: write the section out."""
    for line, _, body, q in instructions(tab):
        if not SECTION_LABEL_RE.match(body) and REPEAT_RE.search(f" {body} "):
            yield line.number, q, f"[{body}] is a repeat marker: write the section out"
    for line in tab.body_lines:
        text = line.text
        tail = TRAILING_REPEAT_RE.search(text)
        if tail and not BRACKET_RE.search(text[tail.start() :]):
            yield (
                line.number,
                quote(text, tail.start(), tail.end()),
                "repeat marker: write the section out",
            )


@rule(
    "T014",
    "tempo-change",
    "Tempo change",
    guide_rule="Tempo changes inline",
    severity="warning",
)
def tempo_change(tab: Tab):
    """A tempo change is better given as the new bpm inline, e.g. [100bpm].

    A warning: [free tempo] or [slowing down] can be fine, a bpm is just
    easier to follow.
    """
    for line, _, body, q in instructions(tab):
        if is_label_or_repeat(body):
            continue
        if TEMPO_WORDS_RE.search(body) and not BPM_RE.search(body):
            yield (
                line.number,
                q,
                f"[{body}]: prefer annotating a bpm change, e.g. [100bpm]",
            )
