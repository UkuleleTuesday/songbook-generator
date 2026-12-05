"""Lyric rules, against the guide's ✅/❌ examples."""

import pytest

from ..testing import tab
from .lyrics import comma_before_chord, lyric_punctuation


def test_no_punctuation_correct():
    assert lyric_punctuation(tab("where are you going")) == []


@pytest.mark.parametrize(
    "line", ["where are you going?", "stop!", "wait; no", 'say "hi"', "say “hi”"]
)
def test_no_punctuation_incorrect(line):
    assert lyric_punctuation(tab(line))


def test_commas_for_phrasing_correct():
    assert comma_before_chord(tab("1st phrase **(C)** 2nd phrase")) == []
    assert comma_before_chord(tab("Dans la vie, il y a des cactus")) == []


def test_comma_before_chord_incorrect():
    assert comma_before_chord(tab("1st phrase, **(C)** 2nd phrase"))


def test_punctuation_in_title_is_not_lyrics():
    t = tab("help me", title="**Help! - The Beatles**")
    assert lyric_punctuation(t) == []
