"""The tab model the lint rules work on, and the loaders that build it.

A tab is a list of visual lines, each a list of styled runs (text plus
bold/italic/underline/size/font). Two loaders build it:

* ``from_docs_json``: a Google Docs API ``documents.get`` response. This is
  the input for real tabs: it carries every run's style.
* ``from_markdown``: shorthand for test fixtures (``**bold**``, ``*italic*``).
  It drops underline, font and size, so the rules that need them skip it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text import BPM_RE, TIME_SIG_RE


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
    code: str  # stable rule code, e.g. T001
    rule: str  # rule name, e.g. chord-style
    line: int  # 1-based among non-empty lines; 0 for the whole document
    quote: str
    message: str
    # "error" breaks a rule; "warning" is worth a look but not a blocker.
    severity: str = "error"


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
