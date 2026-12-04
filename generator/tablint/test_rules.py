"""Tab lint rules, tested against the ✅/❌ examples of the tabbing guide.

Each example is written in the Markdown Google Drive exports for a Doc
(``**bold**``, ``*italic*``), wrapped in a minimal tab: a title line and a
legend, so the example line is the tab's body.
"""

import pytest

from .rules import (
    from_docs_json,
    from_markdown,
    lint,
    rule_chord_glued_to_word_end,
    rule_chord_style,
    rule_formatting,
    rule_instructions,
    rule_legend,
    rule_lyric_punctuation,
    rule_title,
    rule_underline,
)

TITLE = "**Song - Artist**"
LEGEND = "**120bpm**    **4/4**"


def tab(
    *body: str, legend: str = LEGEND, title: str = TITLE, filename: str | None = None
):
    return from_markdown("\n\n".join([title, legend, *body]), filename)


def messages(findings):
    return [f.message for f in findings]


# --- Chord style -----------------------------------------------------------


def test_chord_style_correct():
    assert rule_chord_style(tab("**(C)**")) == []


@pytest.mark.parametrize(
    "line", ["\\[C\\]", "(C) bold missing", "**(N.C.)**", "**(NC)**", "**(x)**"]
)
def test_chord_style_incorrect(line):
    assert rule_chord_style(tab(line))


def test_special_chord_notation_correct():
    t = tab(
        "*\\[quiet\\]* **(C↓) (N/C) (F↓) (G↓)**",
        "*\\[riff\\]* **(C↓) (N/C) (F↓) (G↓)**",
        "**(C) (C) (G) (X)(X)(X)(X)(F)**",
    )
    assert lint(t) == []


def test_extended_chords_are_chords():
    t = tab(
        "**(Cmaj7)**a **(Dsus4)**b **(A7sus4)**c **(Gaug)**d **(C#m7b5)**e **(D/F#)**f **(Cadd9)**g"
    )
    assert lint(t) == []


def test_backing_vocals_in_round_brackets_are_not_chords():
    assert lint(tab("Jack sings this line *(ooh)*")) == []


# --- Chord placement -------------------------------------------------------


def test_chord_attached_to_syllable_start_is_correct():
    assert (
        rule_chord_glued_to_word_end(tab("Happy **(G)**birthday to **(D7)**you")) == []
    )


def test_chord_mid_word_is_correct():
    assert (
        rule_chord_glued_to_word_end(tab("they appe**(G)**ar in the **(F)** song"))
        == []
    )


def test_chords_mid_word_with_apostrophe_are_correct():
    assert rule_chord_glued_to_word_end(tab("s'as**(E7↓)**seoir don**(G)**'t")) == []


def test_floating_chords_with_lyrics_are_correct():
    t = tab(
        "**(G)** Come on come **(Am)**on, if you **(C)**feel a little **(D)**lighter"
    )
    assert lint(t) == []


def test_chord_glued_to_end_of_word_is_incorrect():
    assert rule_chord_glued_to_word_end(tab("in the**(F)** song"))


def test_chord_glued_at_end_of_line_is_incorrect():
    assert rule_chord_glued_to_word_end(tab("in the song**(F)**"))


def test_glued_chord_chain_judged_by_what_follows():
    assert rule_chord_glued_to_word_end(tab("in the**(F)(G)** song"))
    assert rule_chord_glued_to_word_end(tab("in the **(F)(G)**song")) == []


def test_backing_vocal_inside_a_word_is_not_a_word_end():
    # From a live tab: "to(Db)(aah)night" is still "tonight".
    assert rule_chord_glued_to_word_end(tab("a start to**(Db)***(aah)*night")) == []


def test_strum_patterns_and_maj_spelling_are_chords():
    t = tab("**(Dm↓↓C↓)** **(Ab↓↓↓↓)** la **(DMaj7)**la")
    assert lint(t) == []


def test_title_ignores_curly_apostrophes():
    t = tab(
        title="**A Hard Day’s Night - The Beatles**",
        filename="A Hard Day's Night - The Beatles",
    )
    assert rule_title(t) == []


def test_floating_instead_of_attached_is_not_lintable():
    # ❌ in the guide, but only the recording says the change lands on "birth".
    assert (
        rule_chord_glued_to_word_end(tab("Happy **(G)** birthday to **(D7)** you"))
        == []
    )


# --- Instructions ----------------------------------------------------------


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
    assert rule_instructions(tab(line)) == []


def test_instruction_may_name_people_from_the_legend():
    t = tab("*\\[Vera only\\]*", legend="Jack    *Vera*    **120bpm**    **4/4**")
    assert rule_instructions(t) == []


@pytest.mark.parametrize(
    "line",
    [
        "(SOLO)",
        "**\\[Solo\\]**",
        "\\[solo\\]",
        "*\\[Verse 1\\]*",
        "*\\[chorus\\]*",
        "*\\[slower here\\]*",
        "*\\[girls\\]*",
        "Happy **(G)**birthday to **(D7)**you *\\[x2\\]*",
        "Happy **(G)**birthday to **(D7)**you x2",
    ],
)
def test_instruction_incorrect(line):
    assert rule_instructions(tab(line))


# --- Lyrics ----------------------------------------------------------------


def test_no_punctuation_correct():
    assert rule_lyric_punctuation(tab("where are you going")) == []


@pytest.mark.parametrize(
    "line", ["where are you going?", "stop!", "wait; no", 'say "hi"', "say “hi”"]
)
def test_no_punctuation_incorrect(line):
    assert rule_lyric_punctuation(tab(line))


def test_commas_for_phrasing_correct():
    assert rule_lyric_punctuation(tab("1st phrase **(C)** 2nd phrase")) == []
    assert rule_lyric_punctuation(tab("Dans la vie, il y a des cactus")) == []


def test_comma_before_chord_incorrect():
    assert rule_lyric_punctuation(tab("1st phrase, **(C)** 2nd phrase"))


def test_punctuation_in_title_is_not_lyrics():
    t = tab("help me", title="**Help! - The Beatles**")
    assert rule_lyric_punctuation(t) == []


# --- Legend ----------------------------------------------------------------


def test_legend_correct():
    assert rule_legend(tab(legend="**120bpm**    **4/4**")) == []
    assert (
        rule_legend(
            tab(legend="No bass    Jack    *Vera*    **120bpm**    **4/4**    gallop")
        )
        == []
    )


def test_legend_wrong_order():
    t = tab(legend="**4/4**    gallop    **120bpm**    Jack")
    assert "legend order: bpm comes before the time signature" in messages(
        rule_legend(t)
    )


def test_legend_not_bold():
    assert messages(rule_legend(tab(legend="120bpm    4/4"))) == [
        "bpm should be bold",
        "time signature should be bold",
    ]


def test_legend_placeholder():
    assert "bpm placeholder not filled in" in messages(
        rule_legend(tab(legend="**XXXbpm**    **4/4**"))
    )


def test_name_the_parts():
    assert rule_legend(tab(legend="Jack    *Vera*    **120bpm**    **4/4**")) == []
    assert rule_legend(tab(legend="male    *female*    **120bpm**    **4/4**"))


def test_missing_legend():
    t = from_markdown("**Song - Artist**\n\nla la la")
    assert messages(rule_legend(t)) == [
        "no legend line with the bpm and time signature"
    ]


# --- Title -----------------------------------------------------------------


def test_title_matches_filename():
    t = tab(title="**vampire - Olivia Rodrigo**", filename="vampire - Olivia Rodrigo")
    assert rule_title(t) == []


def test_title_differs_from_filename():
    t = tab(title="**Vampire - Olivia Rodrigo**", filename="vampire - Olivia Rodrigo")
    assert rule_title(t)


def test_title_needs_dash():
    assert rule_title(tab(title="**Song by Artist**"))


# --- Markdown loader -------------------------------------------------------


def test_soft_breaks_and_reopened_bold():
    t = from_markdown(
        "**T - A**\n\n**120bpm** **4/4**\n\n**(A7)** aïe **(E7) (B7)****  \n****(E7↓)**"
    )
    body = t.body_lines
    assert [ln.text for ln in body] == ["(A7) aïe (E7) (B7)", "(E7↓)"]
    assert all(r.bold for r in body[1].runs)


def test_markdown_tables_are_detected():
    t = from_markdown("**T - A**\n\n**120bpm** **4/4**\n\n| **(C)** la |\n| --- |")
    assert any(f.rule == "no-tables" for f in lint(t))


# --- Docs API loader and formatting ----------------------------------------


def _run(text, size=12, font="Verdana", **style):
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


def _doc(*paragraphs, margins=None):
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


def _template_like(body_size=12, font="Verdana", margins=None):
    return _doc(
        [_run("Song - Artist\n", size=14, bold=True)],
        [_run("120bpm", bold=True), _run("    "), _run("4/4", bold=True), _run("\n")],
        [
            _run("(G)", size=body_size, font=font, bold=True),
            _run("la la\vla\n", size=body_size, font=font),
        ],
        margins=margins,
    )


def test_docs_json_matches_template():
    t = from_docs_json(_template_like(), "Song - Artist")
    assert lint(t) == []
    assert [ln.text for ln in t.body_lines] == ["(G)la la", "la"]


@pytest.mark.parametrize("size", [11, 10])
def test_body_may_shrink_to_10(size):
    assert rule_formatting(from_docs_json(_template_like(body_size=size))) == []


def test_body_too_small():
    assert rule_formatting(from_docs_json(_template_like(body_size=9)))


def test_wrong_font():
    assert messages(rule_formatting(from_docs_json(_template_like(font="Arial")))) == [
        "font Arial used: tabs use Verdana throughout"
    ]


def test_changed_margins():
    margins = {
        "marginTop": 10,
        "marginBottom": 20.41,
        "marginLeft": 36.85,
        "marginRight": 36.85,
    }
    assert messages(
        rule_formatting(from_docs_json(_template_like(margins=margins)))
    ) == ["marginTop is 10.0pt, template is 21.3pt"]


def test_formatting_skipped_on_markdown():
    assert rule_formatting(tab("**(C)** la")) == []


def test_docs_json_tables_are_detected():
    doc = _template_like()
    doc["body"]["content"].append({"table": {}})
    assert any(f.rule == "no-tables" for f in lint(from_docs_json(doc)))


def test_runs_inherit_named_styles():
    # Real tabs: NORMAL_TEXT is Arial 11, and a run carries only what differs.
    doc = _template_like()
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
    assert messages(rule_formatting(t)) == [
        "font Arial used: tabs use Verdana throughout"
    ]


def test_docs_json_tabs_shape_and_chord_diagrams():
    doc = _template_like()
    diagrams = {
        "paragraph": {
            "elements": [{"inlineObjectElement": {}}] * 3 + [_run("\n", size=10)]
        }
    }
    doc["body"]["content"].insert(1, diagrams)
    t = from_docs_json({"tabs": [{"documentTab": doc}]}, "Song - Artist")
    assert t.images == 3
    assert t.legend_line.text == "120bpm    4/4"
    assert lint(t) == []


# --- Underline (Docs only) -------------------------------------------------


def _underline_tab(*runs):
    doc = _template_like()
    doc["body"]["content"].append({"paragraph": {"elements": [*runs, _run("\n")]}})
    return from_docs_json(doc)


def test_underlined_lyrics_are_correct():
    t = _underline_tab(
        _run("(F)", bold=True),
        _run("Rhia", underline=True),
        _run("(Am)", bold=True),
        _run("nnon rings like a bell", underline=True),
        _run(" through the night"),
    )
    assert rule_underline(t) == []


def test_underlined_chord_is_incorrect():
    t = _underline_tab(_run("Stay "), _run("(G)", bold=True, underline=True))
    assert messages(rule_underline(t)) == ["chord (G) is underlined: only lyrics are"]


def test_underlined_comma_is_incorrect():
    t = _underline_tab(_run("stay stay stay,", underline=True), _run(" la"))
    assert messages(rule_underline(t)) == ["',' is underlined: only lyrics are"]


def test_underline_checked_on_docs_only():
    assert rule_underline(tab("**(G)** la")) == []
