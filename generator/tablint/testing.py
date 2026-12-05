"""Fixtures for lint tests: tabs written in Drive-flavoured Markdown or Docs JSON.

Markdown examples (``**bold**``, ``*italic*``) are wrapped in a minimal tab: a
title line and a legend, so the example line is the tab's body.
"""

from .model import from_docs_json, from_markdown

TITLE = "**Song - Artist**"
LEGEND = "**120bpm**    **4/4**"


def tab(
    *body: str, legend: str = LEGEND, title: str = TITLE, filename: str | None = None
):
    return from_markdown("\n\n".join([title, legend, *body]), filename)


def messages(findings):
    return [f.message for f in findings]


def codes(findings):
    return {f.code for f in findings}


def run(text, size=12, font="Verdana", **style):
    return {
        "textRun": {
            "content": text,
            "textStyle": {
                "fontSize": {"magnitude": size, "unit": "PT"},
                "weightedFontFamily": {"fontFamily": font},
                **style,
            },
        }
    }


def doc(*paragraphs, margins=None):
    margins = margins or {
        "marginTop": 21.26,
        "marginBottom": 20.41,
        "marginLeft": 36.85,
        "marginRight": 36.85,
    }
    return {
        "body": {"content": [{"paragraph": {"elements": list(p)}} for p in paragraphs]},
        "documentStyle": {
            k: {"magnitude": v, "unit": "PT"} for k, v in margins.items()
        },
    }


def template_like(body_size=12, font="Verdana", margins=None):
    return doc(
        [run("Song - Artist\n", size=14, bold=True)],
        [run("120bpm", bold=True), run("    "), run("4/4", bold=True), run("\n")],
        [
            run("(G)", size=body_size, font=font, bold=True),
            run("la la\vla\n", size=body_size, font=font),
        ],
        margins=margins,
    )


def docs_tab(*runs):
    """A template-like Docs tab with one extra body line made of the given runs."""
    document = template_like()
    document["body"]["content"].append({"paragraph": {"elements": [*runs, run("\n")]}})
    return from_docs_json(document)
