"""Deterministic lint rules for UkuleleTuesday tabs.

Each rule checks one *mechanical* rule of the tabbing guide (template v5), as
a plain function registered with ``@rule`` in the module for its guide section.
Judgement calls (whether a chord change lands on a syllable, how long
instrumental chords last, title casing "as released") are deliberately not
attempted.

Ported from the tabby experiment (UkuleleTuesday/tabby#7, #8), where the rules
were checked against live tabs and the review-comment corpus.
"""

from __future__ import annotations

from collections.abc import Collection

from ..model import Finding, Tab
from . import chords, header, instructions, layout, lyrics  # noqa: F401  (registers)
from .base import RULES, Rule, rule

RULES.sort(key=lambda r: r.code)

__all__ = ["RULES", "Rule", "lint", "rule", "select_rules"]


def select_rules(
    select: Collection[str] = (), ignore: Collection[str] = ()
) -> list[Rule]:
    """The rules to run: those matching ``select`` (all if empty) minus ``ignore``.

    Rules are matched by code (T003) or name (instruction-style).
    """
    known = {r.code for r in RULES} | {r.name for r in RULES}
    unknown = sorted((set(select) - known) | (set(ignore) - known))
    if unknown:
        raise ValueError(f"unknown rule(s): {', '.join(unknown)}")
    return [
        r
        for r in RULES
        if (not select or r.code in select or r.name in select)
        and r.code not in ignore
        and r.name not in ignore
    ]


def lint(
    tab: Tab, select: Collection[str] = (), ignore: Collection[str] = ()
) -> list[Finding]:
    findings = [f for r in select_rules(select, ignore) for f in r(tab)]
    return sorted(findings, key=lambda f: (f.line, f.code))
