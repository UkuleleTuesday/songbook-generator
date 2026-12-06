"""Lyric rules (guide section "Lyrics")."""

from __future__ import annotations

from ..model import Tab
from ..text import LYRIC_PUNCT, chord_spans, lyric_mask, quote
from .base import rule


@rule("T004", "lyric-punctuation", "Lyric punctuation", guide_rule="No punctuation")
def lyric_punctuation(tab: Tab):
    """No ? ! ; " in lyrics."""
    for line in tab.body_lines:
        text = line.text
        mask = lyric_mask(text)
        for i, ch in enumerate(text):
            if mask[i] and ch in LYRIC_PUNCT:
                yield line.number, quote(text, i, i + 1), f"no '{ch}' in lyrics"


@rule(
    "T011",
    "comma-before-chord",
    "Comma before a chord",
    guide_rule="Commas for phrasing",
)
def comma_before_chord(tab: Tab):
    """No comma where a chord already separates two phrases."""
    for line in tab.body_lines:
        text = line.text
        mask = lyric_mask(text)
        for start, _, _ in chord_spans(text):
            k = start - 1
            while k >= 0 and text[k] == " ":
                k -= 1
            if k >= 0 and text[k] == "," and mask[k]:
                yield (
                    line.number,
                    quote(text, k, start + 1),
                    "comma before a chord: the chord already separates the phrases",
                )
