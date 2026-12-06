"""Loaders: Drive-flavoured Markdown (test fixtures) and Docs API JSON."""

from .model import from_docs_json, from_markdown
from .rules.layout import untouched_formatting
from .testing import messages, template_like


def test_soft_breaks_and_reopened_bold():
    t = from_markdown(
        "**T - A**\n\n**120bpm** **4/4**\n\n**(A7)** aïe **(E7) (B7)****  \n****(E7↓)**"
    )
    body = t.body_lines
    assert [ln.text for ln in body] == ["(A7) aïe (E7) (B7)", "(E7↓)"]
    assert all(r.bold for r in body[1].runs)


def test_markdown_tables_are_detected():
    t = from_markdown("**T - A**\n\n**120bpm** **4/4**\n\n| **(C)** la |\n| --- |")
    assert t.has_table


def test_runs_inherit_named_styles():
    # Real tabs: NORMAL_TEXT is Arial 11, and a run carries only what differs.
    doc = template_like()
    doc["namedStyles"] = {
        "styles": [
            {
                "namedStyleType": "NORMAL_TEXT",
                "textStyle": {
                    "fontSize": {"magnitude": 11, "unit": "PT"},
                    "weightedFontFamily": {"fontFamily": "Arial"},
                },
            }
        ]
    }
    doc["body"]["content"].append(
        {"paragraph": {"elements": [{"textRun": {"content": "la la\n"}}]}}
    )
    t = from_docs_json(doc)
    assert (t.body_lines[-1].runs[0].font, t.body_lines[-1].runs[0].size) == (
        "Arial",
        11,
    )
    assert messages(untouched_formatting(t)) == [
        "font Arial used: tabs use Verdana throughout"
    ]
