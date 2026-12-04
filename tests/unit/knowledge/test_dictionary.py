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
# Task X5.1, by session X for session A (#103): the seven columns A named there.
X51_PROFILES = (
    "subodh-rig-hi",
    "dayanand-rig-sa",
    "harisharan-sama",
    "kshemkaran-atharva-hi",
    "vedkumar-yajur-mr",
    "subodh-rig-mds",
    "dayalmuni-atharva-gu",
)


def test_the_five_largest_works_have_a_profile_each() -> None:
    assert tuple(p.name for p in PROFILES[:5]) == FIRST_FIVE


def test_the_profiles_of_x51_follow_the_first_five() -> None:
    assert tuple(p.name for p in PROFILES[5:]) == X51_PROFILES


def test_every_profile_has_its_own_name_and_its_own_column() -> None:
    assert len({p.name for p in PROFILES}) == len(PROFILES)
    assert len({(p.work_id, p.column) for p in PROFILES}) == len(PROFILES)


def subodh(text: str) -> list[tuple[str, str]]:
    entries = parse(text, "paren", "subodh")
    for e in entries:
        assert text[e.word_start : e.word_end] == e.word  # the cell's own text
    return [(e.word, text[e.meaning_start : e.meaning_end]) for e in entries]


def test_subodh_a_word_in_curly_brackets_or_joined_by_a_plus_is_a_word() -> None:
    # #105, the faults of hi 50 and 274, mds 3 and 13: the pair before swallowed these words.
    cell = "(कखा) गघा, {चछा} जझा (टठा+डढा) तथा {(पफा-बभा)} मया"
    assert subodh(cell) == [
        ("कखा", "गघा,"),
        ("चछा", "जझा"),
        ("टठा+डढा", "तथा"),
        ("(पफा-बभा)", "मया"),
    ]
    assert pairs(cell, "paren") == [("कखा", "गघा, {चछा} जझा (टठा+डढा) तथा {(पफा-बभा)} मया")]


def test_subodh_a_bracket_of_three_words_or_more_is_a_note_inside_the_meaning() -> None:
    # #105: hi 272 stopped at such a round bracket; mds 272's curly note was right and stays.
    cell = "(कखा) गघा (चछा जझा टठा) डढा {तथा दधा नमा} (पफा) बभा"
    assert subodh(cell) == [("कखा", "गघा (चछा जझा टठा) डढा {तथा दधा नमा}"), ("पफा", "बभा")]


def test_subodh_a_closing_comma_or_danda_ends_the_meaning_before_a_supplied_word() -> None:
    # #105, mds 162 and 203: the supplied word belongs to the next pair's sentence.
    cell = "(कखा) गघा चछा, [जझा] (टठा) डढा [तथा]। [दधा] (पफा) बभा, मया [यरा] (लवा) शसा"
    assert subodh(cell) == [
        ("कखा", "गघा चछा,"),
        ("टठा", "डढा [तथा]।"),
        ("पफा", "बभा, मया [यरा]"),  # no separator right before the bracket: it stays
        ("लवा", "शसा"),
    ]


def test_only_the_two_subodh_profiles_take_the_subodh_rules() -> None:
    # The other profiles' sheets were built with the standard cut and stay valid.
    assert {p.name for p in PROFILES if p.rules == "subodh"} == {"subodh-rig-hi", "subodh-rig-mds"}
