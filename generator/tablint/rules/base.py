"""What a lint rule is, and the registry every rule adds itself to.

A rule is a plain function from a Tab to ``(line, quote, message)`` tuples,
registered with ``@rule``. The decorator keeps its stable code, its name and
the guide rule it enforces next to the function, and turns it into a callable
``Rule`` that returns Findings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from ..model import Finding, Tab

# (line, quote, message): line is 1-based among non-empty lines, 0 for the
# whole document.
Hit = tuple[int, str, str]


@dataclass(frozen=True)
class Rule:
    code: str  # stable: never renumber, retire codes instead (like ruff's E501)
    name: str  # slug for --select and --ignore, e.g. "chord-style"
    title: str  # what people see, e.g. "Chord style"
    guide_rule: str | None  # title of the rule in the tabbing guide, if any
    check: Callable[[Tab], Iterable[Hit]]
    severity: str = "error"  # or "warning": flagged, but not a blocker

    def __call__(self, tab: Tab) -> list[Finding]:
        return [
            Finding(self.code, self.name, line, quote, message, self.severity)
            for line, quote, message in self.check(tab)
        ]

    @property
    def summary(self) -> str:
        return (self.check.__doc__ or "").strip().splitlines()[0]


RULES: list[Rule] = []


SEVERITIES = ("error", "warning")


def rule(
    code: str,
    name: str,
    title: str,
    guide_rule: str | None = None,
    severity: str = "error",
):
    """Register the decorated function as a lint rule.

    *title* is what the report shows. Several rules can enforce one guide
    rule (T001 and T018 both enforce "Chord style"), so each has its own.
    """
    if severity not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}, not {severity!r}")

    def register(check: Callable[[Tab], Iterable[Hit]]) -> Rule:
        if any(r.code == code or r.name == name for r in RULES):
            raise ValueError(f"duplicate rule {code} {name}")
        registered = Rule(code, name, title, guide_rule, check, severity)
        RULES.append(registered)
        return registered

    return register
