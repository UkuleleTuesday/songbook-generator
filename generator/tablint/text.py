"""Tab vocabulary (chords, brackets, bpm, ...) and helpers shared by the rules."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:
    from .model import Line, Run, Tab


# A chord name: root, optional accidental, optional quality/extensions, optional
# bass note, optional single-strum arrow. Deliberately permissive about the
# extension soup (m7b5, 7sus4, add9, maj7, 6, aug, dim, +, °) — the point is to
# tell chords apart from words in brackets, not to validate harmony.
_ROOT = r"[A-G][#b♯♭]?"
_QUALITY = r"(?:maj|Maj|min|dim|aug|sus|add|m|M|\+|°|ø|Δ|-)?"
_EXT = r"(?:\d{1,2})?(?:(?:sus|add|maj|Maj|b|#|♭|♯|\+|-|no)\d{1,2}|sus)*"
CHORD_NAME = rf"{_ROOT}{_QUALITY}{_EXT}(?:/{_ROOT})?"
# One chord, or a strum pattern of chords in one bracket as approved tabs write
# it: (C↓), (Ab↓↓↓↓), (Dm↓↓C↓).
# X↓↓↓ (muted strums) is read as a chord so chord rules check it; T022 flags it.
CHORD_BODY_RE = re.compile(rf"^(?:(?:{CHORD_NAME}↓*)+|X↓*|N/C)$")
CHORD_NAME_RE = re.compile(CHORD_NAME)
PAREN_RE = re.compile(r"\(([^()\n]{1,12})\)")
BRACKET_RE = re.compile(r"\[([^\[\]\n]*)\]")
BPM_RE = re.compile(r"(\b\d{2,3}|X{2,3})\s?bpm\b", re.IGNORECASE)
TIME_SIG_RE = re.compile(r"(?<![\d/])\d{1,2}/\d{1,2}(?![\d/])")
NC_LOOKALIKE_RE = re.compile(r"^(?:n\.?\s?c\.?|N\.C\.?|NC|n/c|N\.C|nc)$")
SECTION_LABEL_RE = re.compile(
    r"^(?:verse|chorus|pre-?\s?chorus|bridge|refrain|middle\s?(?:8|eight))"
    r"(?:\s*\d+)?$",
    re.IGNORECASE,
)
REPEAT_RE = re.compile(
    r"(?:^|\s)(?:[x×]\s?\d+|\d+\s?[x×]|repeat)(?:\s|$)", re.IGNORECASE
)
TEMPO_WORDS_RE = re.compile(
    r"\b(?:slower|faster|speed(?:s|ing)? up|slow(?:s|ing)? down|tempo)\b", re.IGNORECASE
)
GENDER_WORDS_RE = re.compile(
    r"\b(?:male|female|males|females|man|men|woman|women|boys?|girls?|guys|ladies|lads|gents)\b",
    re.IGNORECASE,
)
LYRIC_PUNCT = set('?!;"“”¿¡')
APOSTROPHES = "'’"


def is_chord(body: str) -> bool:
    return bool(CHORD_BODY_RE.match(body.strip()))


def chord_names(body: str) -> list[str]:
    """The chord names in one ``(...)`` body: ``Dm↓↓C↓`` is Dm and C."""
    if re.fullmatch(r"\s*(?:X↓*|N/C)\s*", body):
        return []
    return [
        name
        for part in body.strip().split("↓")
        for name in CHORD_NAME_RE.findall(part)
        if name
    ]


_SPACES_RE = re.compile(r"\s+")
# A root or bass letter, lower-case or the German H (B natural).
_ROOT_LETTER_RE = re.compile(r"(^|/)([a-hH])")


def _fix_root_letters(s: str) -> str:
    return _ROOT_LETTER_RE.sub(
        lambda m: m.group(1) + ("B" if m.group(2) in "hH" else m.group(2).upper()), s
    )


def repaired_chord(body: str, bold: bool) -> str | None:
    """The chord a near-miss bracket body was meant to be, or None.

    ``( C )`` and ``(C maj7)`` lose their spaces. A bold body, which is meant
    as a chord, also gets upper-case root and bass letters, with the German H
    read as B: ``(am)``, ``(Hm)``, ``(D/f#)``. Bold is required for those
    because ``(hm)`` or ``(a)`` in plain text are backing vocals.
    """
    stripped = body.strip()
    if is_chord(body):
        return stripped if stripped != body else None
    fixed = _SPACES_RE.sub("", stripped)
    if bold:
        fixed = _fix_root_letters(fixed)
    return fixed if fixed != stripped and is_chord(fixed) else None


def chord_spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, body) of each ``(chord)`` token, end exclusive."""
    return [
        (m.start(), m.end(), m.group(1))
        for m in PAREN_RE.finditer(text)
        if is_chord(m.group(1))
    ]


def is_wordchar(s: str, i: int) -> bool:
    """True if position i continues a word (a letter, or an apostrophe inside one)."""
    if i < 0 or i >= len(s):
        return False
    if s[i].isalpha():
        return True
    if s[i] in APOSTROPHES:
        return (i + 1 < len(s) and s[i + 1].isalpha()) or (i > 0 and s[i - 1].isalpha())
    return False


def quote(text: str, start: int, end: int, pad: int = 14) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    return ("…" if a else "") + text[a:b] + ("…" if b < len(text) else "")


def visible(styles: list[Run], text: str, start: int, end: int, attr: str) -> bool:
    """attr is set on every non-space character of text[start:end]."""
    idx = [i for i in range(start, end) if not text[i].isspace()]
    return bool(idx) and all(getattr(styles[i], attr) for i in idx)


def is_label_or_repeat(body: str) -> bool:
    """[Verse 1], [chorus], [x2], [repeat]: reported by their own rules."""
    return bool(SECTION_LABEL_RE.match(body) or REPEAT_RE.search(f" {body} "))


def instructions(tab: Tab) -> Iterator[tuple[Line, re.Match, str, str]]:
    """(line, match, body, quote) for each ``[instruction]`` in the tab's body.

    Square brackets holding a chord are skipped: that's a chord-style problem.
    """
    for line in tab.body_lines:
        for m in BRACKET_RE.finditer(line.text):
            body = m.group(1).strip()
            if body and not is_chord(body):
                yield line, m, body, quote(line.text, m.start(), m.end())


def lyric_mask(text: str) -> list[bool]:
    """True for characters that are lyrics (not inside a chord or [instruction])."""
    mask = [True] * len(text)
    for start, end, _ in chord_spans(text):
        mask[start:end] = [False] * (end - start)
    for m in BRACKET_RE.finditer(text):
        mask[m.start() : m.end()] = [False] * (m.end() - m.start())
    return mask
