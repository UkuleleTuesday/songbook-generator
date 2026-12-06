"""Instruction rules, against the guide's ✅/❌ examples."""

import pytest

from ..testing import codes, messages, tab
from . import lint
from .instructions import instruction_style, tempo_change


@pytest.mark.parametrize(
    "line",
    [
        "*\\[solo\\]*",
        "*\\[piano, riff\\]*",
        "*\\[bass+piano only, riff\\]*",
        "*\\[riff + bass + toms\\]*",
        "*\\[all, quiet\\]*",
        "*\\[ukes only, fingerpicking\\]*",
        "*\\[harmonised riff, hi-hat\\]*",
        "*\\[100bpm 6/8\\]*",
        "*\\[skip 1 bar\\]*",
    ],
)
def test_instruction_correct(line):
    assert lint(tab(line)) == []


def test_instruction_may_name_people_from_the_legend():
    t = tab("*\\[Vera only\\]*", legend="Jack    *Vera*    **120bpm**    **4/4**")
    assert instruction_style(t) == []


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("(SOLO)", "T003"),
        ("**\\[Solo\\]**", "T003"),
        ("\\[solo\\]", "T003"),
        ("*\\[Verse 1\\]*", "T013"),
        ("*\\[chorus\\]*", "T013"),
        ("*\\[slower here\\]*", "T014"),
        ("*\\[girls\\]*", "T016"),
        ("Happy **(G)**birthday to **(D7)**you *\\[x2\\]*", "T012"),
        ("Happy **(G)**birthday to **(D7)**you x2", "T012"),
    ],
)
def test_instruction_incorrect(line, code):
    assert codes(lint(tab(line))) == {code}


def test_section_labels_and_repeats_are_not_also_style_issues():
    assert instruction_style(tab("\\[Chorus\\]", "\\[X2\\]")) == []


def test_described_tempo_change_suggests_a_bpm():
    assert messages(tempo_change(tab("[free tempo] la la"))) == [
        "[free tempo]: prefer annotating a bpm change, e.g. [100bpm]"
    ]
