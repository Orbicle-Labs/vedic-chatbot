"""The recut of an old sample sheet (#105): each old row beside the new cut of the same place.
Invented syllables only."""

from __future__ import annotations

from pathlib import Path

from vedic.knowledge.dictionary import Profile
from vedic.knowledge.meanings_run import RECUT_HEADER, has_marks, old_places, recut

PAREN = Profile("invented-paren", "InventedWork", "पदार्थ", "paren")
DASH = Profile("invented-dash", "InventedWork", "पदार्थ", "dash", full_stop=True)


def whole(text: str) -> list[tuple[int, int]]:
    return [(0, len(text))]


def test_a_row_the_new_rules_cut_the_same_way_is_the_same() -> None:
    text = "(कलम्) तट (पुनः) फिर"
    assert recut(text, whole(text), None, PAREN, "पुनः", "फिर") == ("पुनः", "फिर", "same")


def test_a_meaning_cut_at_its_danda_is_changed() -> None:
    text = "(कलम्) तट। यह कथन (पुनः) फिर"
    assert recut(text, whole(text), None, PAREN, "कलम्", "तट। यह कथन") == (
        "कलम्",
        "तट।",
        "changed",
    )


def test_a_word_that_joined_a_group_is_changed_to_the_whole_group() -> None:
    text = "જે आ, गमत - આવે છે"
    assert recut(text, whole(text), None, DASH, "गमत", "આવે છે") == (
        "आ, गमत",
        "આવે છે",
        "changed",
    )


def test_a_word_that_is_no_word_any_more_is_gone() -> None:
    # A comma bracket that holds no pada form of the mantra is an explanation inside a meaning.
    text = "(कलम्) तट (चछडा, टठा) को"
    assert recut(text, whole(text), None, PAREN, "चछडा, टठा", "को") == ("", "", "gone")
    assert recut(text, whole(text), "टठा ।", PAREN, "चछडा, टठा", "को") == (
        "चछडा, टठा",
        "को",
        "same",
    )


def test_a_pair_the_text_no_longer_holds_is_not_found() -> None:
    text = "(कलम्) तट (पुनः) फिर"
    assert recut(text, whole(text), None, PAREN, "पुनः", "आगे") == ("", "", "not found")
    assert recut("", [], None, PAREN, "पुनः", "फिर") == ("", "", "not found")


def test_the_place_is_found_in_its_own_cell_of_the_record() -> None:
    first, second = "(कलम्) तट", "(कलम्) नदी (पुनः) फिर"
    text = f"शीर्षक {first} बीच {second}"
    cells = [(text.index(first), text.index(first) + len(first)), (text.index(second), len(text))]
    assert recut(text, cells, None, PAREN, "कलम्", "नदी") == ("कलम्", "नदी", "same")
    assert recut(text, cells, None, PAREN, "कलम्", "तट") == ("कलम्", "तट", "same")


def test_the_old_word_must_stand_before_its_meaning_with_no_letter_between() -> None:
    text = "कलम् क तट (कलम्) तट"
    assert old_places(text, "कलम्", "तट", 0, len(text)) == [text.index("(कलम्)") + 1]
    assert old_places(text, "कलम्", "नदी", 0, len(text)) == []
    assert old_places(text, "", "तट", 0, len(text)) == []


def test_a_pair_that_also_stands_in_a_meaning_s_prose_is_read_where_an_entry_holds_it() -> None:
    # #105: reading only the first place gave `gone` to 164 entries of subodh-rig-hi's own cut.
    text = "(पुनः) फिर कलम् तट कहा (कलम्) तट"
    assert recut(text, whole(text), None, PAREN, "कलम्", "तट") == ("कलम्", "तट", "same")


def test_of_two_places_an_entry_holds_the_one_nearest_the_old_position_is_taken() -> None:
    # The same pair twice as entries; the second has changed under the new rules.
    text = "(कलम्) तट (पुनः) फिर (कलम्) तट। यह कथन"
    assert recut(text, whole(text), None, PAREN, "कलम्", "तट", 1)[2] == "same"
    old = "तट। यह कथन"
    assert recut(text, whole(text), None, PAREN, "कलम्", old, 3) == ("कलम्", "तट।", "changed")


def test_the_recut_sheet_keeps_the_old_columns_and_adds_the_new_cut() -> None:
    old = ("mantra_id", "record_id", "position", "word", "meaning", "pada_word", "right")
    assert set(old) < set(RECUT_HEADER)
    assert RECUT_HEADER[0] == "row"
    assert RECUT_HEADER[-1] == "right"
    assert {"new_word", "new_meaning", "state"} < set(RECUT_HEADER)


def test_a_sheet_with_a_mark_is_one_a_new_sample_keeps(tmp_path: Path) -> None:
    sheet = tmp_path / "invented-paren.csv"
    assert not has_marks(sheet)
    head = ["mantra_id,record_id,position,word,meaning,pada_word,right"]
    blank, marked = "m1,r1,1,कलम्,तट,yes,", "m1,r1,2,पुनः,फिर,no,no"
    sheet.write_bytes("\n".join([*head, blank, ""]).encode("utf-8-sig"))
    assert not has_marks(sheet)
    sheet.write_bytes("\n".join([*head, blank, marked, ""]).encode("utf-8-sig"))
    assert has_marks(sheet)
