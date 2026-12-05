"""Inventory of chord spellings across tabs, to settle chord-naming rules.

Counts every chord name written in the tabs, then lines up the spellings
of the same chord (``Bb`` / ``B♭``, ``Cmaj7`` / ``CM7``, ``A#`` / ``Bb``)
so the most common convention can be made a rule.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .model import Tab
from .text import CHORD_NAME, PAREN_RE, chord_spans, repaired_chord, visible

_CHORD_RE = re.compile(CHORD_NAME)
_ROOT_RE = re.compile(r"^([A-G])([#b♯♭]?)(.*)$")

# Notation choices: (question, {spelling label: regex on the chord name}).
# Each chord counts once per question, under the first spelling it matches.
NOTATIONS: list[tuple[str, dict[str, str]]] = [
    ("Flat sign", {"b": r"^[A-G]b|/[A-G]b", "♭": r"♭"}),
    ("Sharp sign", {"#": r"#", "♯": r"♯"}),
    # Checked in order: "min" before "m".
    ("Minor", {"min": r"min", "-": r"^[A-G][#b♯♭]?-", "m": r"^[A-G][#b♯♭]?m(?!aj)"}),
    (
        "Major seventh",
        {"maj7": r"maj7", "Maj7": r"Maj7", "M7": r"M7", "Δ": r"Δ"},
    ),
    ("Diminished", {"dim": r"dim", "°": r"°", "o": r"^[A-G][#b♯♭]?o"}),
    ("Augmented", {"aug": r"aug", "+": r"\+"}),
    ("Half-diminished", {"m7b5": r"m7b5|m7♭5", "ø": r"ø"}),
    ("Suspended", {"sus4": r"sus4", "sus (no number)": r"sus(?!\d)", "sus2": r"sus2"}),
    ("Added note", {"add9": r"add9", "add2": r"add2"}),
]

# Enharmonic roots: the same pitch, spelled two ways.
ENHARMONICS = [("A#", "Bb"), ("C#", "Db"), ("D#", "Eb"), ("F#", "Gb"), ("G#", "Ab")]
_SIGN = str.maketrans({"♭": "b", "♯": "#"})


def chord_names(body: str) -> list[str]:
    """The chord names in one ``(...)`` body: ``Dm↓↓C↓`` is Dm and C."""
    if body.strip() in ("X", "N/C"):
        return []
    return [
        name
        for part in body.strip().split("↓")
        for name in _CHORD_RE.findall(part)
        if name
    ]


def root(name: str) -> str:
    """The root, with ♭ and ♯ written b and #."""
    m = _ROOT_RE.match(name.translate(_SIGN))
    return (m.group(1) + m.group(2)) if m else name


@dataclass
class Spelling:
    count: int = 0
    tabs: set[str] = field(default_factory=set)


@dataclass
class Inventory:
    tabs: int = 0
    spellings: dict[str, Spelling] = field(
        default_factory=lambda: defaultdict(Spelling)
    )
    # Bold brackets that aren't chords, and not a fixable near miss either.
    odd_bold: dict[str, Spelling] = field(default_factory=lambda: defaultdict(Spelling))
    malformed: dict[str, Spelling] = field(
        default_factory=lambda: defaultdict(Spelling)
    )

    def add(self, tab: Tab, name: str) -> None:
        self.tabs += 1
        for line in tab.body_lines:
            text, styles = line.text, line.style_at()
            for start, end, body in chord_spans(text):
                for chord in chord_names(body):
                    s = self.spellings[chord]
                    s.count += 1
                    s.tabs.add(name)
            chords = {(start, end) for start, end, _ in chord_spans(text)}
            for m in PAREN_RE.finditer(text):
                body = m.group(1)
                bold = visible(styles, text, m.start(1), m.end(1), "bold")
                if repaired_chord(body, bold):
                    bucket = self.malformed[body]
                elif (m.start(), m.end()) in chords or not bold:
                    continue
                else:
                    bucket = self.odd_bold[body.strip()]
                bucket.count += 1
                bucket.tabs.add(name)

    def notations(self) -> list[tuple[str, Counter, dict[str, set[str]]]]:
        """Per question: chords written each way, and the tabs that do."""
        out = []
        for question, ways in NOTATIONS:
            counts: Counter = Counter()
            tabs: dict[str, set[str]] = defaultdict(set)
            for chord, s in self.spellings.items():
                for label, pattern in ways.items():
                    if re.search(pattern, chord):
                        counts[label] += s.count
                        tabs[label] |= s.tabs
                        break
            if counts:
                out.append((question, counts, tabs))
        return out

    def enharmonics(self) -> list[tuple[str, str, int, int, set[str], set[str]]]:
        """Roots spelled both ways somewhere: (sharp, flat, counts, tabs)."""
        by_root: dict[str, Spelling] = defaultdict(Spelling)
        for chord, s in self.spellings.items():
            r = by_root[root(chord)]
            r.count += s.count
            r.tabs |= s.tabs
        return [
            (
                sharp,
                flat,
                by_root[sharp].count,
                by_root[flat].count,
                by_root[sharp].tabs,
                by_root[flat].tabs,
            )
            for sharp, flat in ENHARMONICS
            if by_root[sharp].count or by_root[flat].count
        ]


def _examples(tabs: set[str], n: int = 3) -> str:
    names = sorted(tabs)
    more = f" +{len(names) - n} more" if len(names) > n else ""
    return ", ".join(names[:n]) + more


def markdown(inv: Inventory, title: str) -> str:
    """The inventory as a Markdown report."""
    total = sum(s.count for s in inv.spellings.values())
    out = [
        f"## Chord spellings: {title}",
        "",
        f"{total} chords, {len(inv.spellings)} distinct spellings, in {inv.tabs} tabs.",
        "",
        "### Notation choices",
        "",
        (
            "Each row is one way of writing the same thing; the chord count is "
            "how often it's written that way."
        ),
        "",
        "| Question | Spelling | Chords | Tabs | Examples |",
        "|---|---|---:|---:|---|",
    ]
    for question, counts, tabs in inv.notations():
        for i, (label, n) in enumerate(counts.most_common()):
            out.append(
                f"| {question if i == 0 else ''} | `{label}` | {n} "
                f"| {len(tabs[label])} | {_examples(tabs[label])} |"
            )
    out += [
        "",
        "### Enharmonic roots",
        "",
        (
            "The same pitch spelled as a sharp or a flat. Either can be right: "
            "it depends on the key."
        ),
        "",
        "| Sharp | Chords | Tabs | Flat | Chords | Tabs |",
        "|---|---:|---:|---|---:|---:|",
    ]
    for sharp, flat, ns, nf, ts, tf in inv.enharmonics():
        out.append(f"| {sharp} | {ns} | {len(ts)} | {flat} | {nf} | {len(tf)} |")
    out += _bucket_table(
        "Near misses (T018)",
        "Brackets that are a chord with a typo: spaces, a lower-case root, an H.",
        inv.malformed,
    )
    out += _bucket_table(
        "Other bold brackets",
        "Bold, in round brackets, but not a chord: candidates for more rules.",
        inv.odd_bold,
    )
    out += [
        "",
        "### Every spelling",
        "",
        "| Chord | Count | Tabs | Examples |",
        "|---|---:|---:|---|",
    ]
    for chord, s in sorted(
        inv.spellings.items(), key=lambda kv: (root(kv[0]), -kv[1].count, kv[0])
    ):
        out.append(f"| `{chord}` | {s.count} | {len(s.tabs)} | {_examples(s.tabs)} |")
    return "\n".join(out) + "\n"


def _bucket_table(heading: str, blurb: str, bucket: dict[str, Spelling]) -> list[str]:
    out = ["", f"### {heading}", "", blurb, ""]
    if not bucket:
        return out + ["None."]
    out += ["| Written | Count | Tabs | Examples |", "|---|---:|---:|---|"]
    for body, s in sorted(bucket.items(), key=lambda kv: -kv[1].count):
        out.append(f"| `({body})` | {s.count} | {len(s.tabs)} | {_examples(s.tabs)} |")
    return out
