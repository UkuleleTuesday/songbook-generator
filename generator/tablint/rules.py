"""Deterministic lint rules for UkuleleTuesday tabs.

These check the *mechanical* rules of the tabbing guide (template v5): chord
style, instruction style, lyric punctuation, the legend, title, tables, fonts
and sizes, underline. Judgement calls (whether a chord change lands on a
syllable, how long instrumental chords last, title casing "as released") are
deliberately not attempted.

Every rule works on one small model: a tab is a list of visual lines, each a
list of styled runs (text + bold/italic/underline/size/font). Two loaders build
that model:

* ``from_docs_json``: a Google Docs API ``documents.get`` response. This is
  the input for real tabs: it carries every run's style.
* ``from_markdown``: shorthand for test fixtures (``**bold**``, ``*italic*``).
  It drops underline, font and size, so the rules that need them skip it.

Ported from the tabby experiment (UkuleleTuesday/tabby#7, #8), where the rules
were checked against live tabs and the review-comment corpus.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    size: float | None = None
    font: str | None = None


@dataclass
class Line:
    """One visual line. Soft line breaks start a new Line in the same paragraph."""

    runs: list[Run]
    number: int = 0  # 1-based position among non-empty lines
    paragraph: int = 0
    has_image: bool = False

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)

    def style_at(self) -> list[Run]:
        """One Run per character, so a span's styling can be checked by index."""
        return [r for r in self.runs for _ in r.text]


@dataclass
class Tab:
    lines: list[Line]
    filename: str | None = None
    has_table: bool = False
    margins: dict[str, float] = field(default_factory=dict)
    source: str = "docs"  # "docs" | "markdown"
    images: int = 0  # inline images, i.e. chord diagrams

    @property
    def title_line(self) -> Line | None:
        return self.lines[0] if self.lines else None

    @property
    def legend_index(self) -> int | None:
        # The legend is the first line, within the first few after the title,
        # that carries a bpm or a time signature.
        for i, line in enumerate(self.lines[1:5], start=1):
            if BPM_RE.search(line.text) or TIME_SIG_RE.search(line.text):
                return i
        return None

    @property
    def legend_line(self) -> Line | None:
        i = self.legend_index
        return None if i is None else self.lines[i]

    @property
    def body_lines(self) -> list[Line]:
        start = self.legend_index
        start = 1 if start is None else start + 1
        return [ln for ln in self.lines[start:] if ln.text.strip()]


@dataclass(frozen=True)
class Finding:
    rule: str
    line: int
    quote: str
    message: str

    @property
    def code(self) -> str:
        return RULE_CODES[self.rule]


# --------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------


def _number(lines: list[Line]) -> list[Line]:
    out = [ln for ln in lines if ln.text.strip() or ln.has_image]
    for i, ln in enumerate(out, start=1):
        ln.number = i
    return [ln for ln in out if ln.text.strip()]


def _style(text_style: dict) -> dict:
    size = (text_style.get("fontSize") or {}).get("magnitude")
    font = (text_style.get("weightedFontFamily") or {}).get("fontFamily")
    return {
        "bold": bool(text_style.get("bold")),
        "italic": bool(text_style.get("italic")),
        "underline": bool(text_style.get("underline")),
        "size": size,
        "font": font,
    }


def from_docs_json(document: dict, filename: str | None = None) -> Tab:
    """Build a Tab from a Docs API ``documents.get`` response.

    Handles both the legacy single-body shape and the ``tabs`` shape
    (``includeTabsContent=True``); only the first tab is read.

    A run's ``textStyle`` only holds what differs from its paragraph's named
    style, so each run is resolved over ``NORMAL_TEXT`` and then the
    paragraph's own named style (e.g. ``TITLE``).
    """
    if "tabs" in document and "body" not in document:
        source = document["tabs"][0]["documentTab"]
    else:
        source = document
    body = source.get("body", {})
    doc_style = source.get("documentStyle", {})
    named = {
        s.get("namedStyleType"): s.get("textStyle", {})
        for s in source.get("namedStyles", {}).get("styles", [])
    }

    lines: list[Line] = []
    has_table = False
    images = 0
    for p_index, block in enumerate(body.get("content", [])):
        if "table" in block:
            has_table = True
            continue
        paragraph = block.get("paragraph")
        if not paragraph:
            continue
        style_type = paragraph.get("paragraphStyle", {}).get(
            "namedStyleType", "NORMAL_TEXT"
        )
        base = {**named.get("NORMAL_TEXT", {}), **named.get(style_type, {})}
        current = Line(runs=[], paragraph=p_index)
        for element in paragraph.get("elements", []):
            if "inlineObjectElement" in element:
                current.has_image = True
                images += 1
                continue
            run = element.get("textRun")
            if not run:
                continue
            style = _style({**base, **run.get("textStyle", {})})
            # \v is a soft line break (shift+enter); \n ends the paragraph.
            pieces = re.split(r"([\v\n])", run.get("content", ""))
            for piece in pieces:
                if piece in ("\v", "\n"):
                    lines.append(current)
                    current = Line(runs=[], paragraph=p_index)
                elif piece:
                    current.runs.append(Run(piece, **style))
        if current.runs or current.has_image:
            lines.append(current)

    margins = {
        k: v.get("magnitude", 0.0)
        for k, v in doc_style.items()
        if k in ("marginTop", "marginBottom", "marginLeft", "marginRight")
    }
    return Tab(_number(lines), filename, has_table, margins, "docs", images)


_MD_ESCAPE = re.compile(r"\\(.)")


def _parse_md_inline(
    text: str, bold: bool, italic: bool
) -> tuple[list[Run], bool, bool]:
    """Split Drive-flavoured Markdown into runs, carrying bold/italic state.

    Drive closes and reopens emphasis around soft breaks (``**(B7)****  \\n**``),
    so the state is carried across lines of the same paragraph.
    """
    runs: list[Run] = []
    buf: list[str] = []

    def flush():
        if buf:
            runs.append(Run("".join(buf), bold=bold, italic=italic))
            buf.clear()

    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            buf.append(text[i + 1])
            i += 2
            continue
        if ch == "*":
            j = i
            while j < len(text) and text[j] == "*":
                j += 1
            n = j - i
            flush()
            if n % 2:
                italic = not italic
            if (n // 2) % 2:
                bold = not bold
            i = j
            continue
        buf.append(ch)
        i += 1
    flush()
    return runs, bold, italic


def from_markdown(markdown: str, filename: str | None = None) -> Tab:
    """Build a Tab from Drive-flavoured Markdown: shorthand for test fixtures.

    Not an input path for real tabs: the Markdown export loses underline, font
    and size, and its ``***`` is ambiguous. Real tabs are read from the Docs API
    JSON (``from_docs_json``).
    """
    lines: list[Line] = []
    has_table = False
    paragraph = 0
    bold = italic = False
    for raw in markdown.split("\n"):
        if not raw.strip():
            paragraph += 1
            bold = italic = False
            lines.append(Line(runs=[], paragraph=paragraph))
            continue
        if raw.lstrip().startswith("|") and raw.rstrip().endswith("|"):
            has_table = True
            continue
        soft = raw.endswith("  ")
        runs, bold, italic = _parse_md_inline(raw[:-2] if soft else raw, bold, italic)
        lines.append(Line(runs=runs, paragraph=paragraph))
        if not soft:
            paragraph += 1
            bold = italic = False
    return Tab(_number(lines), filename, has_table, source="markdown")


# --------------------------------------------------------------------------
# Vocabulary
# --------------------------------------------------------------------------

# A chord name: root, optional accidental, optional quality/extensions, optional
# bass note, optional single-strum arrow. Deliberately permissive about the
# extension soup (m7b5, 7sus4, add9, maj7, 6, aug, dim, +, °) — the point is to
# tell chords apart from words in brackets, not to validate harmony.
_ROOT = r"[A-G][#b♯♭]?"
_QUALITY = r"(?:maj|Maj|min|dim|aug|sus|add|m|M|\+|°|ø|-)?"
_EXT = r"(?:\d{1,2})?(?:(?:sus|add|maj|Maj|b|#|♭|♯|\+|-|no)\d{1,2})*"
CHORD_NAME = rf"{_ROOT}{_QUALITY}{_EXT}(?:/{_ROOT})?"
# One chord, or a strum pattern of chords in one bracket as approved tabs write
# it: (C↓), (Ab↓↓↓↓), (Dm↓↓C↓).
CHORD_BODY_RE = re.compile(rf"^(?:(?:{CHORD_NAME}↓*)+|X|N/C)$")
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


def chord_spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, body) of each ``(chord)`` token, end exclusive."""
    return [
        (m.start(), m.end(), m.group(1))
        for m in PAREN_RE.finditer(text)
        if is_chord(m.group(1))
    ]


def _is_wordchar(s: str, i: int) -> bool:
    """True if position i continues a word (a letter, or an apostrophe inside one)."""
    if i < 0 or i >= len(s):
        return False
    if s[i].isalpha():
        return True
    if s[i] in APOSTROPHES:
        return (i + 1 < len(s) and s[i + 1].isalpha()) or (i > 0 and s[i - 1].isalpha())
    return False


def _quote(text: str, start: int, end: int, pad: int = 14) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    return ("…" if a else "") + text[a:b] + ("…" if b < len(text) else "")


def _visible(styles: list[Run], text: str, start: int, end: int, attr: str) -> bool:
    """attr is set on every non-space character of text[start:end]."""
    idx = [i for i in range(start, end) if not text[i].isspace()]
    return bool(idx) and all(getattr(styles[i], attr) for i in idx)


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------


def rule_chord_style(tab: Tab) -> list[Finding]:
    """Chords are bold, in round brackets; special notation is (C↓) (X) (N/C)."""
    out = []
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        for start, end, body in chord_spans(text):
            if not _visible(styles, text, start, end, "bold"):
                out.append(
                    Finding(
                        "chord-style",
                        line.number,
                        _quote(text, start, end),
                        f"chord ({body}) is not bold",
                    )
                )
        for m in PAREN_RE.finditer(text):
            body = m.group(1).strip()
            if NC_LOOKALIKE_RE.match(body) or body == "x":
                out.append(
                    Finding(
                        "chord-style",
                        line.number,
                        _quote(text, m.start(), m.end()),
                        f"({body}) should be written (N/C) for no chord or (X) for a chuck",
                    )
                )
        for m in BRACKET_RE.finditer(text):
            if is_chord(m.group(1)):
                out.append(
                    Finding(
                        "chord-style",
                        line.number,
                        _quote(text, m.start(), m.end()),
                        f"chord [{m.group(1)}] should be in round brackets: ({m.group(1)})",
                    )
                )
    return out


def rule_chord_glued_to_word_end(tab: Tab) -> list[Finding]:
    """A chord is never glued to the end of a word: ``in the(F) song``.

    Mid-word chords (``appe(G)ar``) and chords glued to the start of a word
    (``(G)birthday``) are correct and must not fire. A run of glued chords
    (``word(F)(G) next``) is judged by what follows the whole run.
    """
    out = []
    for line in tab.body_lines:
        text = line.text
        spans = chord_spans(text)
        i = 0
        while i < len(spans):
            start, end, _ = spans[i]
            j = i
            while j + 1 < len(spans) and spans[j + 1][0] == spans[j][1]:
                j += 1
            run_end = spans[j][1]
            # A backing-vocal interjection can sit inside the word:
            # "to(Db)(aah)night" continues "tonight".
            after = run_end
            while (m := PAREN_RE.match(text, after)) and not is_chord(m.group(1)):
                after = m.end()
            if _is_wordchar(text, start - 1) and not _is_wordchar(text, after):
                out.append(
                    Finding(
                        "chord-glued-to-word-end",
                        line.number,
                        _quote(text, start, run_end),
                        "chord glued to the end of a word: add a space before it",
                    )
                )
            i = j + 1
    return out


def rule_instructions(tab: Tab) -> list[Finding]:
    """[instructions] are italic and lower-case; no section labels or repeats."""
    out = []
    legend = tab.legend_line
    names = set(re.findall(r"[A-Za-zÀ-ÿ]+", legend.text)) if legend else set()
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        for m in BRACKET_RE.finditer(text):
            body = m.group(1).strip()
            if not body or is_chord(body):
                continue
            q = _quote(text, m.start(), m.end())
            if SECTION_LABEL_RE.match(body):
                out.append(
                    Finding(
                        "instruction",
                        line.number,
                        q,
                        f"[{body}] is a section label: separate sections with a blank line instead",
                    )
                )
                continue
            if REPEAT_RE.search(f" {body} "):
                out.append(
                    Finding(
                        "instruction",
                        line.number,
                        q,
                        f"[{body}] is a repeat marker: write the section out",
                    )
                )
                continue
            if not _visible(styles, text, m.start(), m.end(), "italic"):
                out.append(
                    Finding("instruction", line.number, q, f"[{body}] should be italic")
                )
            words = re.findall(r"[^\W\d_]+", body)
            upper = [
                w
                for w in words
                if w != w.lower() and w not in names and not is_chord(w)
            ]
            if upper:
                out.append(
                    Finding(
                        "instruction", line.number, q, f"[{body}] should be lower-case"
                    )
                )
            if TEMPO_WORDS_RE.search(body) and not BPM_RE.search(body):
                out.append(
                    Finding(
                        "instruction",
                        line.number,
                        q,
                        f"[{body}] describes a tempo change: give the new bpm, e.g. [100bpm]",
                    )
                )
            if GENDER_WORDS_RE.search(body):
                out.append(
                    Finding(
                        "instruction",
                        line.number,
                        q,
                        f"[{body}] names a part by gender: use people's names",
                    )
                )
        # Repeat markers outside brackets, at the end of a line: "you x2", "(x2)".
        tail = re.search(
            r"(?:\(\s*)?(?<![\w(])[x×]\s?\d+\s*\)?\s*$", text, re.IGNORECASE
        )
        if tail and not BRACKET_RE.search(text[tail.start() :]):
            out.append(
                Finding(
                    "instruction",
                    line.number,
                    _quote(text, tail.start(), tail.end()),
                    "repeat marker: write the section out",
                )
            )
        # (SOLO)-style instructions in round brackets: all-caps, not a chord.
        for m in PAREN_RE.finditer(text):
            body = m.group(1).strip()
            if (
                len(body) >= 3
                and body.isalpha()
                and body.isupper()
                and not is_chord(body)
            ):
                out.append(
                    Finding(
                        "instruction",
                        line.number,
                        _quote(text, m.start(), m.end()),
                        f"({body}) looks like an instruction: use italic lower-case [{body.lower()}]",
                    )
                )
    return out


def _lyric_mask(text: str) -> list[bool]:
    """True for characters that are lyrics (not inside a chord or [instruction])."""
    mask = [True] * len(text)
    for start, end, _ in chord_spans(text):
        mask[start:end] = [False] * (end - start)
    for m in BRACKET_RE.finditer(text):
        mask[m.start() : m.end()] = [False] * (m.end() - m.start())
    return mask


def rule_lyric_punctuation(tab: Tab) -> list[Finding]:
    """No ``? ! ; "`` in lyrics; no comma where a chord already separates phrases."""
    out = []
    for line in tab.body_lines:
        text = line.text
        mask = _lyric_mask(text)
        for i, ch in enumerate(text):
            if mask[i] and ch in LYRIC_PUNCT:
                out.append(
                    Finding(
                        "lyric-punctuation",
                        line.number,
                        _quote(text, i, i + 1),
                        f"no '{ch}' in lyrics",
                    )
                )
        for start, _, _ in chord_spans(text):
            k = start - 1
            while k >= 0 and text[k] == " ":
                k -= 1
            if k >= 0 and text[k] == "," and mask[k]:
                out.append(
                    Finding(
                        "lyric-punctuation",
                        line.number,
                        _quote(text, k, start + 1),
                        "comma before a chord: the chord already separates the phrases",
                    )
                )
    return out


def rule_legend(tab: Tab) -> list[Finding]:
    """Legend has bold bpm and time signature, in order, and no gendered names."""
    legend = tab.legend_line
    if legend is None:
        return [
            Finding("legend", 0, "", "no legend line with the bpm and time signature")
        ]
    out = []
    text, styles = legend.text, legend.style_at()
    bpm = BPM_RE.search(text)
    sig = TIME_SIG_RE.search(text)
    if bpm is None:
        out.append(Finding("legend", legend.number, text.strip(), "legend has no bpm"))
    elif bpm.group(1).upper().startswith("XX"):
        out.append(
            Finding(
                "legend", legend.number, bpm.group(0), "bpm placeholder not filled in"
            )
        )
    elif not _visible(styles, text, bpm.start(), bpm.end(), "bold"):
        out.append(Finding("legend", legend.number, bpm.group(0), "bpm should be bold"))
    if sig is None:
        out.append(
            Finding(
                "legend", legend.number, text.strip(), "legend has no time signature"
            )
        )
    elif not _visible(styles, text, sig.start(), sig.end(), "bold"):
        out.append(
            Finding(
                "legend", legend.number, sig.group(0), "time signature should be bold"
            )
        )
    if bpm and sig and sig.start() < bpm.start():
        out.append(
            Finding(
                "legend",
                legend.number,
                text.strip(),
                "legend order: bpm comes before the time signature",
            )
        )
    for m in GENDER_WORDS_RE.finditer(text):
        out.append(
            Finding(
                "legend",
                legend.number,
                m.group(0),
                "vocal parts are named after people, never by gender",
            )
        )
    return out


def _typographic(s: str) -> str:
    """Docs auto-curls quotes in the title line; filenames keep straight ones."""
    return s.translate(str.maketrans("‘’“”", "''\"\""))


def rule_title(tab: Tab) -> list[Finding]:
    """First line is ``Title - Artist`` and matches the filename."""
    line = tab.title_line
    if line is None:
        return [Finding("title", 0, "", "empty document")]
    title = re.sub(r"\s+", " ", line.text).strip()
    out = []
    if " - " not in title:
        out.append(
            Finding(
                "title", line.number, title, "title line should be 'Title - Artist'"
            )
        )
    if tab.filename is not None:
        filename = re.sub(r"\s+", " ", tab.filename).strip()
        if _typographic(title) != _typographic(filename):
            out.append(
                Finding(
                    "title",
                    line.number,
                    title,
                    f"title line doesn't match the filename '{filename}'",
                )
            )
    return out


def rule_no_tables(tab: Tab) -> list[Finding]:
    if tab.has_table:
        return [
            Finding(
                "no-tables",
                0,
                "",
                "tables (boxes around sections) aren't used: write sections out",
            )
        ]
    return []


# Template v5 values (from the "_UT Tab Template v5_" Doc).
TEMPLATE_FONT = "Verdana"
TEMPLATE_MARGINS = {
    "marginTop": 21.26,
    "marginBottom": 20.41,
    "marginLeft": 36.85,
    "marginRight": 36.85,
}
BODY_SIZES = {10.0, 11.0, 12.0}


def rule_formatting(tab: Tab) -> list[Finding]:
    """Template font, fixed header sizes, body >= 10pt, untouched margins.

    Needs font/size information, so it only runs on Docs API input.
    """
    if tab.source != "docs":
        return []
    out = []
    fonts = {r.font for ln in tab.lines for r in ln.runs if r.text.strip() and r.font}
    for font in sorted(fonts - {TEMPLATE_FONT}):
        out.append(
            Finding(
                "formatting",
                0,
                font,
                f"font {font} used: tabs use {TEMPLATE_FONT} throughout",
            )
        )
    title = tab.title_line
    if title:
        sizes = {r.size for r in title.runs if r.text.strip()}
        if sizes - {14.0}:
            out.append(
                Finding(
                    "formatting",
                    title.number,
                    title.text.strip(),
                    "title should be 14pt",
                )
            )
    legend = tab.legend_line
    if legend:
        sizes = {r.size for r in legend.runs if r.text.strip()}
        if sizes - {12.0}:
            out.append(
                Finding(
                    "formatting",
                    legend.number,
                    legend.text.strip(),
                    "legend should be 12pt",
                )
            )
    for line in tab.body_lines:
        bad = {
            r.size for r in line.runs if r.text.strip() and r.size is not None
        } - BODY_SIZES
        if bad:
            sizes = ", ".join(f"{s:g}pt" for s in sorted(bad))
            out.append(
                Finding(
                    "formatting",
                    line.number,
                    line.text.strip()[:40],
                    f"body text at {sizes}: use 12, 11 or 10",
                )
            )
    for key, want in TEMPLATE_MARGINS.items():
        got = tab.margins.get(key)
        if got is not None and abs(got - want) > 0.5:
            out.append(
                Finding(
                    "formatting",
                    0,
                    key,
                    f"{key} is {got:.1f}pt, template is {want:.1f}pt",
                )
            )
    return out


PUNCT_NOT_UNDERLINED = set(",.;:!?")


def rule_underline(tab: Tab) -> list[Finding]:
    """Underline marks a part's lyrics: never chords or punctuation.

    Reviewers' most common mechanical comment is "remove underline" on a chord
    or a comma. Needs underline, so it only runs on Docs API input.
    """
    if tab.source != "docs":
        return []
    out = []
    for line in tab.body_lines:
        text, styles = line.text, line.style_at()
        in_chord = [False] * len(text)
        for start, end, body in chord_spans(text):
            in_chord[start:end] = [True] * (end - start)
            if any(styles[i].underline for i in range(start, end)):
                out.append(
                    Finding(
                        "underline",
                        line.number,
                        _quote(text, start, end),
                        f"chord ({body}) is underlined: only lyrics are",
                    )
                )
        for i, ch in enumerate(text):
            if ch in PUNCT_NOT_UNDERLINED and styles[i].underline and not in_chord[i]:
                out.append(
                    Finding(
                        "underline",
                        line.number,
                        _quote(text, i, i + 1),
                        f"'{ch}' is underlined: only lyrics are",
                    )
                )
    return out


RULES = {
    "chord-style": rule_chord_style,
    "chord-glued-to-word-end": rule_chord_glued_to_word_end,
    "instruction": rule_instructions,
    "lyric-punctuation": rule_lyric_punctuation,
    "legend": rule_legend,
    "title": rule_title,
    "no-tables": rule_no_tables,
    "formatting": rule_formatting,
    "underline": rule_underline,
}

# Short, stable code per rule, as linters use (ruff's E501, shellcheck's
# SC2086): for output, filtering and docs. Never renumber; retire codes instead.
RULE_CODES = {
    "chord-style": "T001",
    "chord-glued-to-word-end": "T002",
    "instruction": "T003",
    "lyric-punctuation": "T004",
    "legend": "T005",
    "title": "T006",
    "no-tables": "T007",
    "formatting": "T008",
    "underline": "T009",
}
assert RULE_CODES.keys() == RULES.keys(), "every rule needs a code"


def lint(tab: Tab) -> list[Finding]:
    findings: list[Finding] = []
    for rule in RULES.values():
        findings.extend(rule(tab))
    return sorted(findings, key=lambda f: (f.line, f.rule))
