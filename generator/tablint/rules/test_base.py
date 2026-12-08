"""The rule registry: codes, names, selection."""

import re

import pytest

from ..testing import tab
from . import RULES, lint, select_rules
from .base import rule
from .chords import chord_style


def test_codes_and_names_are_unique_and_well_formed():
    assert len({r.code for r in RULES}) == len({r.name for r in RULES}) == len(RULES)
    assert all(re.fullmatch(r"T\d{3}", r.code) for r in RULES)
    assert all(re.fullmatch(r"[a-z]+(-[a-z]+)*", r.name) for r in RULES)
    assert [r.code for r in RULES] == sorted(r.code for r in RULES)


def test_every_rule_documents_itself():
    assert all(r.summary for r in RULES)


def test_a_rule_returns_findings_carrying_its_code_and_name():
    [finding] = chord_style(tab("(C) bold missing"))
    assert (finding.code, finding.rule) == ("T001", "chord-style")


@pytest.mark.parametrize("key", ["T001", "chord-style"])
def test_select_and_ignore_by_code_or_name(key):
    messy = tab("(C)why not?")
    assert {f.code for f in lint(messy)} == {"T001", "T004"}
    assert {f.code for f in lint(messy, select={key})} == {"T001"}
    assert {f.code for f in lint(messy, ignore={key})} == {"T004"}


def test_unknown_rules_are_refused():
    with pytest.raises(ValueError, match="T999, nope"):
        select_rules(select={"T999"}, ignore={"nope"})


def test_severity_is_error_or_warning():
    with pytest.raises(ValueError, match="severity"):
        rule("T999", "nope", "Nope", severity="fatal")


def test_findings_carry_their_rule_severity():
    assert {r.severity for r in RULES} <= {"error", "warning"}
    assert next(r for r in RULES if r.code == "T001").severity == "error"


def test_common_style_slips_are_warnings():
    severity = {r.code: r.severity for r in RULES}
    # Glued chords and described tempo changes are common and worth a look,
    # but don't block a tab.
    assert severity["T002"] == severity["T014"] == severity["T022"] == "warning"


def test_every_rule_has_its_own_title():
    titles = [r.title for r in RULES]
    assert all(titles) and len(set(titles)) == len(titles)
