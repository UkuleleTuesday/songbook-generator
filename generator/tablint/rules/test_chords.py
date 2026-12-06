"""Chord rules, against the guide's ✅/❌ examples."""

import pytest

from ..testing import tab
from . import lint
from .chords import (
    chord_glued_to_word_end,
    chord_spelling,
    chord_style,
    major_seventh_spelling,
    malformed_chord,
    muted_strum_run,
    no_slash_chords,
    special_chord_notation,
)


def test_chord_style_correct():
    assert chord_style(tab("**(C)**")) == []


@pytest.mark.parametrize("line", ["\\[C\\]", "(C) bold missing"])
def test_chord_style_incorrect(line):
    assert chord_style(tab(line))


@pytest.mark.parametrize("line", ["**(N.C.)**", "**(NC)**", "**(x)**"])
def test_special_chord_notation_incorrect(line):
    assert special_chord_notation(tab(line))


def test_special_chord_notation_correct():
    t = tab(
        "*\\[quiet\\]* **(C↓) (N/C) (F↓) (G↓)**",
        "*\\[riff\\]* **(C↓) (N/C) (F↓) (G↓)**",
        "**(C) (C) (G) (X)(X)(X)(X)(F)**",
    )
    assert lint(t) == []


def test_extended_chords_are_chords():
    t = tab(
        "**(CMaj7)**a **(Dsus4)**b **(A7sus4)**c **(Gaug)**d **(C#m7b5)**e **(Cadd9)**g"
    )
    assert lint(t) == []


def test_backing_vocals_in_round_brackets_are_not_chords():
    assert lint(tab("Jack sings this line *(ooh)*")) == []


def test_chord_attached_to_syllable_start_is_correct():
    assert chord_glued_to_word_end(tab("Happy **(G)**birthday to **(D7)**you")) == []


def test_chord_mid_word_is_correct():
    assert chord_glued_to_word_end(tab("they appe**(G)**ar in the **(F)** song")) == []


def test_chords_mid_word_with_apostrophe_are_correct():
    assert chord_glued_to_word_end(tab("s'as**(E7↓)**seoir don**(G)**'t")) == []


def test_floating_chords_with_lyrics_are_correct():
    t = tab(
        "**(G)** Come on come **(Am)**on, if you **(C)**feel a little **(D)**lighter"
    )
    assert lint(t) == []


def test_chord_glued_to_end_of_word_is_incorrect():
    assert chord_glued_to_word_end(tab("in the**(F)** song"))


def test_chord_glued_at_end_of_line_is_incorrect():
    assert chord_glued_to_word_end(tab("in the song**(F)**"))


def test_glued_chord_chain_judged_by_what_follows():
    assert chord_glued_to_word_end(tab("in the**(F)(G)** song"))
    assert chord_glued_to_word_end(tab("in the **(F)(G)**song")) == []


def test_backing_vocal_inside_a_word_is_not_a_word_end():
    # From a live tab: "to(Db)(aah)night" is still "tonight".
    assert chord_glued_to_word_end(tab("a start to**(Db)***(aah)*night")) == []


def test_strum_patterns_and_maj_spelling_are_chords():
    t = tab("**(Dm↓↓C↓)** **(Ab↓↓↓↓)** la **(DMaj7)**la")
    assert lint(t) == []


def test_floating_instead_of_attached_is_not_lintable():
    # ❌ in the guide, but only the recording says the change lands on "birth".
    assert chord_glued_to_word_end(tab("Happy **(G)** birthday to **(D7)** you")) == []


@pytest.mark.parametrize(
    "line, fixed",
    [
        ("**(am)**", "Am"),
        ("**(f#m7)**", "F#m7"),
        ("**(Hm)**", "Bm"),
        ("**(Am/c)**", "Am/C"),
        ("**(C maj7)**", "Cmaj7"),
        ("**( G )**", "G"),
        ("(G / B) not bold either", "G/B"),
    ],
)
def test_malformed_chord_incorrect(line, fixed):
    assert [f.message.split("write ")[1] for f in malformed_chord(tab(line))] == [
        f"({fixed})"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "**(Am)** **(F#m7)** **(CMaj7)** **(N/C)** **(X)** **(C↓)**",
        "Jack sings *(hm)* and *(a)* and (oh yeah)",  # backing vocals
        "**(N.C.)** **(x)**",  # special notation's job
        "*\\[solo\\]* **(ooh)**",
    ],
)
def test_malformed_chord_correct(line):
    assert malformed_chord(tab(line)) == []


@pytest.mark.parametrize(
    "line, message",
    [
        ("**(D/F#)**", "slash chord (D/F#): drop the bass note and write (D)"),
        ("**(Am7/G↓↓)**", "slash chord (Am7/G): drop the bass note and write (Am7)"),
    ],
)
def test_no_slash_chords_incorrect(line, message):
    assert [f.message for f in no_slash_chords(tab(line))] == [message]


def test_no_slash_chords_correct():
    t = tab("**(D)** **(F#m)** **(N/C)** AC/DC and either/or in the lyrics")
    assert no_slash_chords(t) == []


@pytest.mark.parametrize(
    "line, fixed, written",
    [
        ("**(Cmaj7)**", "CMaj7", "Cmaj7"),
        ("**(AM7)**", "AMaj7", "AM7"),
        ("**(Bbmaj7)**", "BbMaj7", "Bbmaj7"),
        ("**(F#maj9)**", "F#Maj9", "F#maj9"),
        ("**(Dmaj7↓↓)**", "DMaj7", "Dmaj7"),
        ("**(CΔ7)**", "CMaj7", "CΔ7"),
        ("**(CΔ)**", "CMaj7", "CΔ"),
    ],
)
def test_major_seventh_spelling_incorrect(line, fixed, written):
    assert [f.message for f in major_seventh_spelling(tab(line))] == [
        f"write major sevenths as Maj7: ({fixed}), not ({written})"
    ]


def test_major_seventh_spelling_correct():
    t = tab("**(CMaj7)** **(BbMaj7)** **(Am7)** **(CMaj7no3)** **(Dm)** **(G7)**")
    assert major_seventh_spelling(t) == []


@pytest.mark.parametrize(
    "written, fixed",
    [
        ("B♭", "Bb"),
        ("F♯m", "F#m"),
        ("Cmin", "Cm"),
        ("Amin7", "Am7"),
        ("C-7", "Cm7"),
        ("B°", "Bdim"),
        ("C°7", "Cdim7"),
        ("Bø", "Bm7b5"),
        ("Bø7", "Bm7b5"),
        ("C+", "Caug"),
        ("Csus", "Csus4"),
        ("G7sus", "G7sus4"),
        ("Cadd2", "Cadd9"),
        ("CM", "C"),
        ("Fmaj", "F"),
        ("Cb", "B"),
        ("E#m", "Fm"),
        ("B♭maj7", "BbMaj7"),  # T020's part is in the suggestion too
    ],
)
def test_chord_spelling_incorrect(written, fixed):
    findings = chord_spelling(tab(f"**({written})**"))
    assert [f.message.split(":")[0] for f in findings] == [
        f"write ({fixed}), not ({written})"
    ]


def test_chord_spelling_correct():
    t = tab(
        "**(Bb)** **(F#m)** **(Am7)** **(Bdim)** **(Cdim7)** **(Bm7b5)** "
        "**(Caug)** **(Csus4)** **(Dsus2)** **(G7sus4)** **(Cadd9)** **(Eadd11)** "
        "**(C)** **(CMaj7)** **(A7no5)** **(N/C)** **(X)** **(C↓)**"
    )
    assert chord_spelling(t) == []


def test_chord_spelling_leaves_major_sevenths_to_their_own_rule():
    assert chord_spelling(tab("**(Cmaj7)** **(AM7)**")) == []


def test_muted_strum_run_is_a_warning():
    findings = lint(tab("**(X↓↓↓)** **(C)**"))

    assert [(f.code, f.severity, f.message) for f in findings] == [
        (
            "T022",
            "warning",
            "(X↓↓↓) isn't guide notation: write one (X) per chuck, (X)(X)(X)",
        )
    ]


def test_muted_strum_run_correct():
    assert muted_strum_run(tab("**(X)(X)(X)** **(C↓)** **(N/C)**")) == []


def test_muted_strum_run_is_checked_as_a_chord():
    # Read as a chord, so chord style applies: this one isn't bold.
    assert "T001" in [f.code for f in lint(tab("(X↓↓) here"))]


def test_chord_inside_a_hyphenated_word_is_correct():
    t = tab("aah ah o-a**(B↓)**-ah-a-ah if this is for the **(B)** song")
    assert chord_glued_to_word_end(t) == []


def test_chord_before_a_dangling_hyphen_is_still_glued():
    assert chord_glued_to_word_end(tab("o-a**(B↓)**- ah"))
