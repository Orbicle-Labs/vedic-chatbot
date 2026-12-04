"""#265, the lead's answer of 4 Dec: a deity or seer list comes back one row per stored form,
each with its own count, the form the question named first. The reply says how many stored names
match and never that they are one deity or seer, and shows at most NAME_ROWS_SHOWN rows. A
metre family reads as before, and so does one merged row, which is what session A's reader
gives today. Invented names only."""

from __future__ import annotations

from dataclasses import dataclass

from vedic.answer.lists import (
    NAME_ROWS_SHOWN,
    Listing,
    ListRow,
    list_finder,
    list_text,
    shown_list,
)
from vedic.search.lists import ListKind, parse_list_request


def rows(names: list[str]) -> tuple[ListRow, ...]:
    return tuple(
        ListRow(name=name, mantra_ids=tuple(f"rig/1/{n}/{m}" for m in (1, 2)))
        for n, name in enumerate(names, 1)
    )


DEITY = Listing(kind="deity", rows=rows(["Testadeva", "Testadevah", "Testadevam"]))


def test_a_deity_s_stored_names_are_counted_apart_and_never_called_one_deity() -> None:
    text = list_text(DEITY, language="en", script="Latn")
    assert text.startswith(
        "The library has 6 mantras under 3 stored deity names that match Testadeva."
    )
    assert "Each name is listed below with its count and its first mantras." in text
    assert "same" not in text
    shown = shown_list(DEITY, script="Latn")
    assert [(row.name, row.count) for row in shown.rows] == [
        ("Testadeva", 2),
        ("Testadevah", 2),
        ("Testadevam", 2),
    ]
    assert shown.total == 6


def test_the_same_in_hindi_in_both_scripts_and_for_a_named_veda() -> None:
    assert "देवता के 3 संगृहीत नामों में" in list_text(DEITY, language="hi", script="Deva")
    assert "devata ke 3 sangrihit naamon mein" in list_text(DEITY, language="hi", script="Latn")
    in_veda = Listing(kind="deity", rows=DEITY.rows, vedas=("rig",))
    assert "6 mantras of the Rigveda under 3 stored deity names" in list_text(
        in_veda, language="en", script="Latn"
    )


def test_a_seer_with_many_stored_names_shows_the_first_ones_and_says_so() -> None:
    names = [f"Testarshi{n}" for n in range(1, 10)]  # nine stored forms
    listing = Listing(kind="seer", rows=rows(names))
    shown = shown_list(listing, script="Latn")
    assert len(shown.rows) == NAME_ROWS_SHOWN == 6
    assert shown.rows[0].name == "Testarshi1"  # the form the question named comes first
    assert shown.total == 18  # every row is counted, the hidden ones too
    assert listing.ids()[-1] == "rig/1/9/2"  # exact-v0 still reads every row
    text = list_text(listing, language="en", script="Latn")
    assert "under 9 stored seer names that match Testarshi1" in text
    assert "The first 6 names are listed below, each with its count and its first mantras." in text
    assert "पहले 6 नाम" in list_text(listing, language="hi", script="Deva")


def test_full_names_found_by_their_first_word_are_said_to_match_the_words_typed() -> None:
    # Session A's reader of 9a7ed11: a seer's full name found by its first word is a row of
    # its own, and comes first when no stored name is the word itself. The second full name
    # does not match the first one, so the reply names what both match: the words typed.
    full_names = Listing(
        kind="seer", rows=rows(["Testarshi Kalpita", "Testarshi Banavata"]), matched="Testarshi"
    )
    text = list_text(full_names, language="en", script="Latn")
    assert text.startswith(
        "The library has 4 mantras under 2 stored seer names that match Testarshi."
    )
    assert "match Testarshi Kalpita" not in text
    assert "जो Testarshi से मेल खाते हैं" in list_text(full_names, language="hi", script="Deva")
    assert "jo Testarshi se mel khaate hain" in list_text(full_names, language="hi", script="Latn")
    # The rows are still shown by their stored names.
    assert [row.name for row in shown_list(full_names, script="Latn").rows] == [
        "Testarshi Kalpita",
        "Testarshi Banavata",
    ]


def test_the_words_typed_never_replace_a_stored_name_where_one_row_or_a_metre_is_shown() -> None:
    one = Listing(kind="seer", rows=rows(["Testarshi Kalpita"]), matched="Testarshi")
    assert list_text(one, language="en", script="Latn").startswith(
        "The library has 2 mantras whose seer is Testarshi Kalpita."
    )
    metre = Listing(kind="metre", rows=rows(["Testachhanda", "Virat Testachhanda"]), matched="x")
    assert "metre names that contain Testachhanda." in list_text(
        metre, language="en", script="Latn"
    )
    unknown = Listing(kind="deity", rows=DEITY.rows, matched="  ")
    assert "stored deity names that match Testadeva." in list_text(
        unknown, language="en", script="Latn"
    )


def test_the_finder_keeps_the_words_the_reader_says_were_typed() -> None:
    @dataclass(frozen=True)
    class Row:
        name: str
        typed: str
        mantra_ids: tuple[str, ...]

    def lookup(kind: ListKind, text: str) -> list[Row]:
        if kind != "seer" or "Testarshi" not in text:
            return []
        return [
            Row("Testarshi Kalpita", "Testarshi", ("rig/1/1/1", "rig/1/1/2")),
            Row("Testarshi Banavata", "Testarshi", ("rig/1/2/1",)),
        ]

    listing = list_finder(parse_list_request, lookup)("Which mantras have Testarshi as their seer?")
    assert listing is not None
    assert listing.matched == "Testarshi"
    assert "under 2 stored seer names that match Testarshi." in list_text(
        listing, language="en", script="Latn"
    )


def test_a_metre_family_and_one_merged_row_read_as_before() -> None:
    metre = Listing(kind="metre", rows=rows([f"Testachhanda{n}" for n in range(1, 9)]))
    text = list_text(metre, language="en", script="Latn")
    assert text.startswith("The library has 16 mantras under 8 metre names that contain")
    assert len(shown_list(metre, script="Latn").rows) == 8  # a family shows every name
    one = Listing(kind="deity", rows=rows(["Testadeva"]))
    assert list_text(one, language="en", script="Latn").startswith(
        "The library has 2 mantras whose deity is Testadeva."
    )
