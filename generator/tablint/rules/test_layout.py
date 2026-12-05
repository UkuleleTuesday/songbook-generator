"""Layout and formatting rules, on Docs API input."""

import pytest

from ..model import from_docs_json
from ..testing import docs_tab, messages, run, tab, template_like
from . import lint
from .layout import fixed_sizes, no_tables, underline, untouched_formatting


def test_docs_json_matches_template():
    t = from_docs_json(template_like(), "Song - Artist")
    assert lint(t) == []
    assert [ln.text for ln in t.body_lines] == ["(G)la la", "la"]


@pytest.mark.parametrize("size", [11, 10])
def test_body_may_shrink_to_10(size):
    assert fixed_sizes(from_docs_json(template_like(body_size=size))) == []


def test_body_too_small():
    assert fixed_sizes(from_docs_json(template_like(body_size=9)))


def test_wrong_font():
    assert messages(
        untouched_formatting(from_docs_json(template_like(font="Arial")))
    ) == ["font Arial used: tabs use Verdana throughout"]


def test_changed_margins():
    margins = {
        "marginTop": 10,
        "marginBottom": 20.41,
        "marginLeft": 36.85,
        "marginRight": 36.85,
    }
    assert messages(
        untouched_formatting(from_docs_json(template_like(margins=margins)))
    ) == ["marginTop is 10.0pt, template is 21.3pt"]


def test_formatting_skipped_on_markdown():
    assert untouched_formatting(tab("**(C)** la")) == []
    assert fixed_sizes(tab("**(C)** la")) == []


def test_docs_json_tables_are_detected():
    doc = template_like()
    doc["body"]["content"].append({"table": {}})
    assert no_tables(from_docs_json(doc))


def test_docs_json_tabs_shape_and_chord_diagrams():
    doc = template_like()
    diagrams = {
        "paragraph": {
            "elements": [{"inlineObjectElement": {}}] * 3 + [run("\n", size=10)]
        }
    }
    doc["body"]["content"].insert(1, diagrams)
    t = from_docs_json({"tabs": [{"documentTab": doc}]}, "Song - Artist")
    assert t.images == 3
    assert t.legend_line.text == "120bpm    4/4"
    assert lint(t) == []


def test_underlined_lyrics_are_correct():
    t = docs_tab(
        run("(F)", bold=True),
        run("Rhia", underline=True),
        run("(Am)", bold=True),
        run("nnon rings like a bell", underline=True),
        run(" through the night"),
    )
    assert underline(t) == []


def test_underlined_chord_is_incorrect():
    t = docs_tab(run("Stay "), run("(G)", bold=True, underline=True))
    assert messages(underline(t)) == ["chord (G) is underlined: only lyrics are"]


def test_underlined_comma_is_incorrect():
    t = docs_tab(run("stay stay stay,", underline=True), run(" la"))
    assert messages(underline(t)) == ["',' is underlined: only lyrics are"]


def test_underline_checked_on_docs_only():
    assert underline(tab("**(G)** la")) == []
