"""Chord rules (guide section "Chords")."""

from __future__ import annotations

import re

from ..model import Tab
from ..text import (
    BRACKET_RE,
    NC_LOOKALIKE_RE,
    PAREN_RE,
    chord_names,
    chord_spans,
    is_chord,
    is_wordchar,
    quote,
    repaired_chord,
    visible,
)
from .base import rule


@rule("T001", "chord-style", guide_rule="Chord style")
def chord_style(tab: Tab):
    """Chords are bold, in round brackets."""
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        for start, end, body in chord_spans(text):
            if not visible(styles, text, start, end, "bold"):
                yield (
                    line.number,
                    quote(text, start, end),
                    f"chord ({body}) is not bold",
                )
        for m in BRACKET_RE.finditer(text):
            if is_chord(m.group(1)):
                yield (
                    line.number,
                    quote(text, m.start(), m.end()),
                    f"chord [{m.group(1)}] should be in round brackets: ({m.group(1)})",
                )


@rule("T010", "special-chord-notation", guide_rule="Special chord notation")
def special_chord_notation(tab: Tab):
    """(C↓) for a single strum, (X) for a muted chuck, (N/C) for no chord."""
    for line in tab.body_lines:
        for m in PAREN_RE.finditer(line.text):
            body = m.group(1).strip()
            if NC_LOOKALIKE_RE.match(body) or body == "x":
                yield (
                    line.number,
                    quote(line.text, m.start(), m.end()),
                    f"({body}) should be written (N/C) for no chord or (X) for a chuck",
                )


@rule("T002", "chord-glued-to-word-end", guide_rule="No glued chords")
def chord_glued_to_word_end(tab: Tab):
    """A chord at the end of a word has a space before it: ``in the (F) song``.

    Mid-word chords (``appe(G)ar``) and chords glued to the start of a word
    (``(G)birthday``) are correct and must not fire. A run of glued chords
    (``word(F)(G) next``) is judged by what follows the whole run.
    """
    for line in tab.body_lines:
        text = line.text
        spans = chord_spans(text)
        i = 0
        while i < len(spans):
            start = spans[i][0]
            j = i
            while j + 1 < len(spans) and spans[j + 1][0] == spans[j][1]:
                j += 1
            run_end = spans[j][1]
            # A backing-vocal interjection can sit inside the word:
            # "to(Db)(aah)night" continues "tonight".
            after = run_end
            while (m := PAREN_RE.match(text, after)) and not is_chord(m.group(1)):
                after = m.end()
            if is_wordchar(text, start - 1) and not is_wordchar(text, after):
                yield (
                    line.number,
                    quote(text, start, run_end),
                    "chord glued to the end of a word: add a space before it",
                )
            i = j + 1


@rule("T018", "malformed-chord", guide_rule="Chord style")
def malformed_chord(tab: Tab):
    """A chord is spelled like one: ``(Am)``, not ``(am)``, ``(Hm)`` or ``( C )``.

    Otherwise it isn't recognised as a chord, and no other chord rule sees it.
    """
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        for m in PAREN_RE.finditer(text):
            bold = visible(styles, text, m.start(1), m.end(1), "bold")
            fixed = repaired_chord(m.group(1), bold)
            if fixed:
                yield (
                    line.number,
                    quote(text, m.start(), m.end()),
                    f"({m.group(1)}) is not written as a chord: write ({fixed})",
                )


@rule("T019", "no-slash-chords")
def no_slash_chords(tab: Tab):
    """No slash chords: ``(D)``, not ``(D/F#)``.

    Not in the guide yet; no tab in the song sheet folders uses one.
    """
    for line in tab.body_lines:
        text = line.text
        for start, end, body in chord_spans(text):
            for name in chord_names(body):
                if "/" in name:
                    chord = name.split("/")[0]
                    yield (
                        line.number,
                        quote(text, start, end),
                        f"slash chord ({name}): drop the bass note and write ({chord})",
                    )


# The major quality written any way but "Maj": Cmaj7, CM7, Cmaj9.
_OTHER_MAJOR_RE = re.compile(r"(?<=[A-G#b♯♭])(?:maj|M)(?=\d)")


@rule("T020", "major-seventh-spelling")
def major_seventh_spelling(tab: Tab):
    """Major sevenths are written Maj7: ``(CMaj7)``, not ``(Cmaj7)`` or ``(CM7)``.

    Not in the guide yet; Maj7 is what most tabs use.
    """
    for line in tab.body_lines:
        text = line.text
        for start, end, body in chord_spans(text):
            for name in chord_names(body):
                fixed = _OTHER_MAJOR_RE.sub("Maj", name)
                if fixed != name:
                    yield (
                        line.number,
                        quote(text, start, end),
                        f"write major sevenths as Maj7: ({fixed}), not ({name})",
                    )
