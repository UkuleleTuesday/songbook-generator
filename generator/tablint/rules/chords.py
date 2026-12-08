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


@rule("T001", "chord-style", "Chord style", guide_rule="Chord style")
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


@rule(
    "T010",
    "special-chord-notation",
    "Special chord notation",
    guide_rule="Special chord notation",
)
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


@rule(
    "T002",
    "chord-glued-to-word-end",
    "Glued chord",
    guide_rule="No glued chords",
    severity="warning",
)
def chord_glued_to_word_end(tab: Tab):
    """A chord at the end of a word has a space before it: ``in the (F) song``.

    Mid-word chords (``appe(G)ar``, ``o-a(B↓)-ah``) and chords glued to the
    start of a word (``(G)birthday``) are correct and must not fire. A run of glued chords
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
            # A hyphen into more letters continues the word: o-a(B↓)-ah.
            continues = is_wordchar(text, after) or (
                text[after : after + 1] in ("-", "‐") and is_wordchar(text, after + 1)
            )
            if is_wordchar(text, start - 1) and not continues:
                yield (
                    line.number,
                    quote(text, start, run_end),
                    "chord glued to the end of a word: add a space before it",
                )
            i = j + 1


@rule("T018", "malformed-chord", "Malformed chord", guide_rule="Chord style")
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


@rule("T019", "no-slash-chords", "Slash chord")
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


# The major quality written any way but "Maj": Cmaj7, CM7, Cmaj9, CΔ7, CΔ.
_OTHER_MAJOR_RE = re.compile(r"(?<=[A-G#b♯♭])(?:maj|M|Δ)(?=\d)")


def _maj7(name: str) -> str:
    """*name* with its major seventh (or ninth...) written Maj."""
    return _OTHER_MAJOR_RE.sub("Maj", name).replace("Δ", "Maj7")


@rule("T020", "major-seventh-spelling", "Major seventh spelling")
def major_seventh_spelling(tab: Tab):
    """Major sevenths are written Maj7: ``(CMaj7)``, not ``(Cmaj7)``, ``(CM7)`` or ``(CΔ)``.

    Not in the guide yet; Maj7 is what most tabs use.
    """
    for line in tab.body_lines:
        text = line.text
        for start, end, body in chord_spans(text):
            for name in chord_names(body):
                fixed = _maj7(name)
                if fixed != name:
                    yield (
                        line.number,
                        quote(text, start, end),
                        f"write major sevenths as Maj7: ({fixed}), not ({name})",
                    )


# Notes written with an accidental that lands on a natural note.
_NATURAL_FOR = {"Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}
_NOTE_RE = re.compile(r"^([A-G][#b]?)(.*)$")
# A quality written right after the root, and its conventional spelling.
_QUALITIES = [
    ("min", "m", "m for minor"),
    ("-", "m", "m for minor"),
    ("°", "dim", "dim for diminished"),
    ("ø7", "m7b5", "m7b5 for half-diminished"),
    ("ø", "m7b5", "m7b5 for half-diminished"),
    ("+", "aug", "aug for augmented"),
]


def conventional_spelling(name: str) -> tuple[str, list[str]]:
    """*name* spelled the way the tabs spell chords, and what changed.

    Major sevenths are left to T020.
    """
    reasons: list[str] = []
    if "♭" in name or "♯" in name:
        name = name.replace("♭", "b").replace("♯", "#")
        reasons.append("b and # for flats and sharps")
    chord, slash, bass = name.partition("/")
    m = _NOTE_RE.match(chord)
    if not m:
        return name, reasons
    root, rest = m.groups()
    if root in _NATURAL_FOR or bass in _NATURAL_FOR:
        reasons.append("B, E, F or C rather than Cb, Fb, E# or B#")
        root = _NATURAL_FOR.get(root, root)
        bass = _NATURAL_FOR.get(bass, bass)
    for written, conventional, reason in _QUALITIES:
        if rest.startswith(written):
            rest = conventional + rest[len(written) :]
            reasons.append(reason)
            break
    if rest in ("M", "maj", "Maj"):
        rest = ""
        reasons.append("no M or Maj on a major chord")
    if re.search(r"sus(?!\d)", rest):
        rest = re.sub(r"sus(?!\d)", "sus4", rest)
        reasons.append("sus4, not sus")
    if "add2" in rest:
        rest = rest.replace("add2", "add9")
        reasons.append("add9, not add2")
    return root + rest + slash + bass, reasons


@rule("T021", "chord-spelling", "Chord spelling")
def chord_spelling(tab: Tab):
    """Chord names follow the tabs' conventions: ``(Bbm7)``, ``(Bdim)``, ``(Csus4)``.

    b and # (not ♭ ♯), m for minor (not min or -), dim and aug (not ° or
    +), m7b5 (not ø), sus4 (not a bare sus), add9 (not add2), no M or Maj on
    a plain major chord, and B, E, F, C rather than Cb, Fb, E#, B#. Not in
    the guide yet: every tab already follows these.
    """
    for line in tab.body_lines:
        text = line.text
        for start, end, body in chord_spans(text):
            for name in chord_names(body):
                fixed, reasons = conventional_spelling(name)
                if reasons:
                    yield (
                        line.number,
                        quote(text, start, end),
                        f"write ({_maj7(fixed)}), not ({name}): {'; '.join(reasons)}",
                    )


@rule("T022", "muted-strum-run", "Muted strum run", severity="warning")
def muted_strum_run(tab: Tab):
    """A run of muted strums is one (X) per chuck: ``(X)(X)(X)``, not ``(X↓↓↓)``.

    The guide has (X) for a muted chuck and (C↓) for a single strum, but not
    the two combined. A warning, not a blocker: the meaning is clear.
    """
    for line in tab.body_lines:
        text = line.text
        for start, end, body in chord_spans(text):
            strums = body.strip().count("↓")
            if body.strip().startswith("X") and strums:
                yield (
                    line.number,
                    quote(text, start, end),
                    f"({body.strip()}) isn't guide notation: write one (X) per "
                    f"chuck, {'(X)' * strums}",
                )
