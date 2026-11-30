"""The word-meaning parser (task A2.2), on invented cells."""

from __future__ import annotations

from vedic.knowledge.dictionary import PROFILES, entry_key, is_pada_word, parse


def pairs(text: str, fmt: str) -> list[tuple[str, str]]:
    entries = parse(text, fmt)  # type: ignore[arg-type]
    for e in entries:
        assert text[e.word_start : e.word_end] == e.word  # the cell's own text
    return [(e.word, text[e.meaning_start : e.meaning_end]) for e in entries]


def test_brackets_with_an_equals_sign() -> None:
    cell = "[१] हे (कलम्) = नदी के तट पर, (वनऽधरः) = वन का रक्षक [a guard] ।"
    assert pairs(cell, "paren_equals") == [
        ("कलम्", "नदी के तट पर,"),
        ("वनऽधरः", "वन का रक्षक [a guard] ।"),
    ]


def test_brackets_without_an_equals_sign() -> None:
    cell = "जो (कलम्) नदी का तट (पुन:) फिर से (टठडा पफबा) किसी दूर स्थान तक"
    assert pairs(cell, "paren") == [
        ("कलम्", "नदी का तट"),
        ("पुन:", "फिर से"),
        ("टठडा पफबा", "किसी दूर स्थान तक"),
    ]


def test_a_bracket_that_holds_no_devanagari_word_is_part_of_the_meaning() -> None:
    cell = "(कलम्) = तट (bank of a river) (पुनः) = फिर"
    assert pairs(cell, "paren_equals") == [("कलम्", "तट (bank of a river)"), ("पुनः", "फिर")]


def test_a_word_with_a_dash_before_a_meaning_in_another_script() -> None:
    cell = "જે कलम्-નદીનો કાંઠો वनधरः — વનનો રક્ષક"
    assert pairs(cell, "dash") == [("कलम्", "નદીનો કાંઠો"), ("वनधरः", "વનનો રક્ષક")]


def test_text_before_the_first_word_and_an_empty_meaning_are_left_out() -> None:
    assert pairs("एक परिचय (कलम्) = ", "paren_equals") == []
    assert pairs("कोई शब्द नहीं", "paren") == []


def test_the_key_of_an_entry_drops_accents_and_the_avagraha() -> None:
    assert entry_key("व॒नऽध॑रः") == "वनधरः"
    assert entry_key("पुन:  ") == "पुनः"  # a colon after Devanagari is the visarga
    assert entry_key("टठडा  पफबा") == "टठडा पफबा"


def test_a_word_is_a_pada_word_when_every_part_is_a_pada_form() -> None:
    keys = frozenset({"टठडा", "पफबा", "वनधरः"})
    assert is_pada_word("वनऽधरः", keys)
    assert is_pada_word("टठडा पफबा", keys)
    assert not is_pada_word("टठडा यरला", keys)
    assert not is_pada_word("", keys)


FIRST_FIVE = (
    "harisharan-rig",
    "harisharan-atharva",
    "dayalmuni-rig-gu",
    "harisharan-yajur",
    "dayanand-rig-hi",
)
# Task X5.1, by session X for session A (#103): six of the seven columns A named there. Subodh's
# second column waits, because kb.word_meanings holds one profile per record (#103).
X51_PROFILES = (
    "subodh-rig-hi",
    "dayanand-rig-sa",
    "harisharan-sama",
    "kshemkaran-atharva-hi",
    "vedkumar-yajur-mr",
    "dayalmuni-atharva-gu",
)


def test_the_five_largest_works_have_a_profile_each() -> None:
    assert tuple(p.name for p in PROFILES[:5]) == FIRST_FIVE


def test_the_profiles_of_x51_follow_the_first_five() -> None:
    assert tuple(p.name for p in PROFILES[5:]) == X51_PROFILES


def test_no_two_profiles_read_the_same_work() -> None:
    # kb.word_meanings keys a row by record and position, and every profile numbers its
    # positions from 1, so two profiles on one work's records would collide.
    assert len({p.work_id for p in PROFILES}) == len(PROFILES)


def test_every_profile_has_its_own_name_and_its_own_column() -> None:
    assert len({p.name for p in PROFILES}) == len(PROFILES)
    assert len({(p.work_id, p.column) for p in PROFILES}) == len(PROFILES)
