from .inventory import Inventory, markdown, root
from .text import chord_names
from .testing import tab


def test_chord_names_split_strum_patterns():
    assert chord_names("Dm↓↓C↓") == ["Dm", "C"]
    assert chord_names(" G7 ") == ["G7"]
    assert chord_names("N/C") == chord_names("X") == []


def test_root_normalises_signs():
    assert root("B♭m7") == root("Bbm7") == "Bb"
    assert root("F♯") == "F#"


def _inventory(**tabs):
    inv = Inventory()
    for name, lines in tabs.items():
        inv.add(tab(*lines), name)
    return inv


def test_counts_spellings_per_tab():
    inv = _inventory(
        one=["**(Bb)** a **(Bb)** b **(Am)**"],
        two=["**(B♭)** c **(Dm↓↓C↓)**"],
    )

    assert inv.tabs == 2
    assert inv.spellings["Bb"].count == 2
    assert inv.spellings["Bb"].tabs == {"one"}
    assert inv.spellings["B♭"].tabs == {"two"}
    assert inv.spellings["C"].count == 1


def test_notation_choices_line_up_spellings_of_the_same_thing():
    inv = _inventory(
        one=["**(Bb)** a **(Cmaj7)** b **(Am)**"],
        two=["**(B♭)** c **(CM7)** d **(Amin)**"],
    )
    notations = {q: counts for q, counts, _ in inv.notations()}

    assert notations["Flat sign"] == {"b": 1, "♭": 1}
    assert notations["Major seventh"] == {"maj7": 1, "M7": 1}
    assert notations["Minor"] == {"m": 1, "min": 1}


def test_enharmonic_roots():
    inv = _inventory(one=["**(A#)** a **(Bb)** b **(B♭m)**"])

    assert ("A#", "Bb", 1, 2, {"one"}, {"one"}) in inv.enharmonics()


def test_near_misses_and_other_bold_brackets():
    inv = _inventory(one=["**(am)** a **(riff)** b *(ooh)* **(C)**"])

    assert set(inv.malformed) == {"am"}
    assert set(inv.odd_bold) == {"riff"}


def test_markdown_report():
    inv = _inventory(one=["**(Bb)** a **(am)**"], two=["**(B♭)**"])

    md = markdown(inv, "all tabs")

    assert md.startswith("## Chord spellings: all tabs")
    assert "| Flat sign | `b` | 1 | 1 | one |" in md
    assert "| `(am)` | 1 | 1 | one |" in md
    assert "| `B♭` | 1 | 1 | two |" in md
