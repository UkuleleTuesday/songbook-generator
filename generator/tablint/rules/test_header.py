"""Header rules (title and legend), against the guide's ✅/❌ examples."""

from ..model import from_markdown
from ..testing import messages, tab
from . import lint
from .header import legend_order, name_the_parts, tempo_and_count, title


def test_legend_correct():
    assert lint(tab(legend="**120bpm**    **4/4**")) == []
    assert (
        lint(tab(legend="No bass    Jack    *Vera*    **120bpm**    **4/4**    gallop"))
        == []
    )


def test_legend_wrong_order():
    t = tab(legend="**4/4**    gallop    **120bpm**    Jack")
    assert messages(legend_order(t)) == [
        "legend order: bpm comes before the time signature"
    ]


def test_legend_not_bold():
    assert messages(tempo_and_count(tab(legend="120bpm    4/4"))) == [
        "bpm should be bold",
        "time signature should be bold",
    ]


def test_legend_placeholder():
    assert "bpm placeholder not filled in" in messages(
        tempo_and_count(tab(legend="**XXXbpm**    **4/4**"))
    )


def test_name_the_parts():
    assert name_the_parts(tab(legend="Jack    *Vera*    **120bpm**    **4/4**")) == []
    assert name_the_parts(tab(legend="male    *female*    **120bpm**    **4/4**"))


def test_missing_legend():
    t = from_markdown("**Song - Artist**\n\nla la la")
    assert messages(tempo_and_count(t)) == [
        "no legend line with the bpm and time signature"
    ]


def test_title_matches_filename():
    t = tab(title="**vampire - Olivia Rodrigo**", filename="vampire - Olivia Rodrigo")
    assert title(t) == []


def test_title_differs_from_filename():
    t = tab(title="**Vampire - Olivia Rodrigo**", filename="vampire - Olivia Rodrigo")
    assert title(t)


def test_title_needs_dash():
    assert title(tab(title="**Song by Artist**"))


def test_title_ignores_curly_apostrophes():
    t = tab(
        title="**A Hard Day’s Night - The Beatles**",
        filename="A Hard Day's Night - The Beatles",
    )
    assert title(t) == []
