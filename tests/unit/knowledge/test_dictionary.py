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
    # The lead tab accepted their sheets as cut; the standard rules below leave them as they are.
    assert {p.name for p in PROFILES if p.rules == "subodh"} == {"subodh-rig-hi", "subodh-rig-mds"}


# The standard rules of #105 (the lead tab's marks of 4 Dec), on invented syllables.
PADA = frozenset({"आ", "गमत", "न", "वनधरः"})


def cut(text: str, fmt: str, *, keys: frozenset[str] = PADA, full_stop: bool = False) -> list:
    entries = parse(text, fmt, pada_keys=keys, full_stop=full_stop)  # type: ignore[arg-type]
    for e in entries:
        assert text[e.word_start : e.word_end] == e.word
    return [(e.word, text[e.meaning_start : e.meaning_end]) for e in entries]


def test_a_comma_bracket_of_pada_forms_is_one_word() -> None:
    # dayanand-rig-hi: a prefix or a negation written apart from its verb.
    cell = "(कलम्) तट को (आ, गमत) आता है (न, आ, गमत) नहीं आता"
    assert cut(cell, "paren") == [
        ("कलम्", "तट को"),
        ("आ, गमत", "आता है"),
        ("न, आ, गमत", "नहीं आता"),
    ]
    assert entry_key("आ, गमत") == "आ गमत"
    assert is_pada_word("आ, गमत", PADA)


def test_a_comma_bracket_of_other_words_is_an_explanation_inside_the_meaning() -> None:
    # vedkumar-yajur-mr rows 36 and 218: the commentary's own words, not the mantra's.
    cell = "(कलम्) तट (चछडा, टठा) को (वनधरः) रक्षक"
    assert cut(cell, "paren") == [("कलम्", "तट (चछडा, टठा) को"), ("वनधरः", "रक्षक")]
    assert cut("(कलम्) तट (आ, गमत) को", "paren", keys=frozenset()) == [("कलम्", "तट (आ, गमत) को")]


def test_a_word_may_hold_a_joiner_and_with_an_equals_sign_a_hyphen() -> None:
    assert cut("(कलम्) तट (क‍ष) अर्थ", "paren") == [("कलम्", "तट"), ("क‍ष", "अर्थ")]
    assert cut("(कलम्) = तट (वन-धरः) = रक्षक", "paren_equals") == [
        ("कलम्", "तट"),
        ("वन-धरः", "रक्षक"),
    ]
    assert cut("(कलम्) तट (वन-धरः) रक्षक", "paren") == [("कलम्", "तट (वन-धरः) रक्षक")]


def test_a_meaning_ends_at_the_danda_of_its_sentence() -> None:
    # harisharan-rig: the commentator's prose after the danda is no meaning.
    cell = "(कलम्) = नदी का तट। यह कथन आगे चलता है (वनधरः) = रक्षक। २. (पुनः) = फिर।"
    assert cut(cell, "paren_equals") == [
        ("कलम्", "नदी का तट।"),
        ("वनधरः", "रक्षक।"),  # a section number after the danda is no meaning either
        ("पुनः", "फिर।"),
    ]


def test_a_vocative_ends_at_its_exclamation_mark_unless_only_its_gloss_follows() -> None:
    cell = "(कलम्) हे देव! तुम (वनधरः) हे रक्षक! [गोप्ता] (पुनः) फिर"
    assert cut(cell, "paren") == [("कलम्", "हे देव!"), ("वनधरः", "हे रक्षक! [गोप्ता]"), ("पुनः", "फिर")]
    # B on #308: a gloss and then more words; the gloss stays, the words after it go.
    assert cut("(वनधरः) हे रक्षक! [गोप्ता] [पालक] तुम (पुनः) फिर", "paren") == [
        ("वनधरः", "हे रक्षक! [गोप्ता] [पालक]"),
        ("पुनः", "फिर"),
    ]


def test_a_danda_ends_a_meaning_before_a_supplied_word_but_not_inside_brackets() -> None:
    # kshemkaran-atharva-hi rows 268 and 37.
    assert cut("(कलम्) तट है। [और] (पुनः) फिर", "paren") == [("कलम्", "तट है।"), ("पुनः", "फिर")]
    assert cut("(कलम्) तट [पद १। अर्थ] (पुनः) फिर", "paren") == [
        ("कलम्", "तट [पद १। अर्थ]"),
        ("पुनः", "फिर"),
    ]


def test_a_verse_mark_with_its_number_ends_a_meaning_before_a_note() -> None:
    # dayanand-rig-sa row 92; a verse mark at the end of the cell stays with the last meaning.
    assert cut("(कलम्) तट ॥३॥ [टिप्पणी] (पुनः) फिर ॥४॥", "paren") == [
        ("कलम्", "तट ॥३॥"),
        ("पुनः", "फिर ॥४॥"),
    ]


def test_a_full_stop_ends_a_sentence_only_where_the_profile_says_so() -> None:
    cell = "(कलम्) तट. पुढे टीप (पुनः) फिर"
    assert cut(cell, "paren", full_stop=True) == [("कलम्", "तट."), ("पुनः", "फिर")]
    assert cut(cell, "paren") == [("कलम्", "तट. पुढे टीप"), ("पुनः", "फिर")]
    names = {p.name for p in PROFILES if p.full_stop}
    assert names == {"dayalmuni-rig-gu", "dayalmuni-atharva-gu", "vedkumar-yajur-mr"}


def test_the_words_before_one_dash_are_one_word() -> None:
    # dayalmuni: a prefix and its verb, or a phrase, before one dash; a minus sign as the dash.
    cell = "જે आ, गमत - આવે છે. कलम् वनधरः — કાંઠો वनधरः − રક્ષક"
    assert cut(cell, "dash", full_stop=True) == [
        ("आ, गमत", "આવે છે."),
        ("कलम् वनधरः", "કાંઠો"),
        ("वनधरः", "રક્ષક"),
    ]


def test_a_word_a_plus_sign_and_a_word_before_one_dash_are_one_word() -> None:
    # #105, dayalmuni-rig-gu row 181: a negation joined to its verb by a plus sign. The word
    # before the plus was the end of the meaning before.
    cell = "कलम् - કાંઠો न+गमत - નથી આવતો वनधरः + गमत − રક્ષક"
    assert cut(cell, "dash", full_stop=True) == [
        ("कलम्", "કાંઠો"),
        ("न+गमत", "નથી આવતો"),
        ("वनधरः + गमत", "રક્ષક"),
    ]
    assert entry_key("न+गमत") == "न गमत"
    assert is_pada_word("न+गमत", PADA)


def test_a_word_of_the_mantra_a_dash_and_the_next_word_before_one_dash_are_one_word() -> None:
    # #105, dayalmuni-atharva-gu rows 87, 128, 148 and 244: word, dash, word, dash, meaning.
    cell = "कलम् - કાંઠો आ-गमत - આવે છે न-वनधरः−રક્ષક નહીં"
    assert cut(cell, "dash", full_stop=True) == [
        ("कलम्", "કાંઠો"),
        ("आ-गमत", "આવે છે"),
        ("न-वनधरः", "રક્ષક નહીં"),
    ]
    assert entry_key("आ-गमत") == "आ गमत"
    assert is_pada_word("आ-गमत", PADA)
    # After a word that is no pada form, or with a space at the dash, the next word stands alone.
    assert cut("कलम्-गमत - આવે", "dash") == [("गमत", "આવે")]
    assert cut("आ- गमत - આવે", "dash") == [("गमत", "આવે")]


def test_a_note_in_brackets_stays_inside_its_meaning_where_the_profile_says_so() -> None:
    # #105, vedkumar-yajur-mr: the commentator's explanations in round brackets.
    cell = "(कलम्) तट (चछडा टठा) असा (पुनः) फिर (आ गमत) येतो"
    entries = parse(cell, "paren", pada_keys=PADA, bracket_notes=True)
    assert [(e.word, cell[e.meaning_start : e.meaning_end]) for e in entries] == [
        ("कलम्", "तट (चछडा टठा) असा"),
        ("पुनः", "फिर"),  # one word: no note
        ("आ गमत", "येतो"),  # a pada word: no note
    ]
    assert cut(cell, "paren")[1] == ("चछडा टठा", "असा")  # every other profile: a word
    assert {p.name for p in PROFILES if p.bracket_notes} == {"vedkumar-yajur-mr"}


def notes(text: str, keys: frozenset[str] = PADA) -> list[tuple[str, str]]:
    entries = parse(text, "paren", pada_keys=keys, bracket_notes=True)
    return [(e.word, text[e.meaning_start : e.meaning_end]) for e in entries]


def test_a_bracket_of_words_with_one_pada_form_is_no_note() -> None:
    # #105, vedkumar-yajur-mr rows 26 and 249: a prefix and its verb, one of them a pada form.
    assert notes("(गमत) तट (आ चछा) असा") == [("गमत", "तट"), ("आ चछा", "असा")]


def test_a_one_word_note_with_a_marathi_ending_stays_inside_its_meaning() -> None:
    # #105, vedkumar-yajur-mr rows 2, 37 and 191: a case ending or a postposition.
    cell = "(गमत) तट (चछडासाठी) असा (वनधरः) फिर"
    assert notes(cell) == [("गमत", "तट (चछडासाठी) असा"), ("वनधरः", "फिर")]
    assert cut(cell, "paren")[1] == ("चछडासाठी", "असा")  # every other profile: a word
    # Not -ne after a long vowel, and never a pada form.
    assert notes("(गमत) तट (चछडाने) असा") == [("गमत", "तट"), ("चछडाने", "असा")]
    assert notes("(गमत) तट (टठासाठी) असा", PADA | {"टठासाठी"})[1] == ("टठासाठी", "असा")


def test_a_one_word_note_with_no_meaning_of_its_own_stays_inside_its_meaning() -> None:
    # #105, vedkumar-yajur-mr rows 38, 68, 82, 95, 188, 255 and 264: the next bracket at once.
    assert notes("(गमत) तट (चछडा) (वनधरः) फिर") == [("गमत", "तट (चछडा)"), ("वनधरः", "फिर")]
    assert notes("(गमत) तट (चछडा)") == [("गमत", "तट (चछडा)")]
    # A word that ends in a visarga or a virama, as a Sanskrit word does, is no note.
    assert notes("(गमत) तट (चछडः) (वनधरः) फिर") == [("गमत", "तट"), ("वनधरः", "फिर")]
    assert notes("(गमत) तट (चछड्) (वनधरः) फिर") == [("गमत", "तट"), ("वनधरः", "फिर")]


def test_an_entry_whose_meaning_holds_no_letter_is_left_out() -> None:
    # #105, dayanand-rig-sa rows 63, 141 and 235: the cell's last bracket, then a verse mark only.
    assert cut("(कलम्) तट (पुनः) ॥३॥", "paren") == [("कलम्", "तट")]
    assert cut("(कलम्) तट (पुनः) । २", "paren") == [("कलम्", "तट")]


def test_the_subodh_rules_keep_their_cut() -> None:
    # The standard sentence end does not reach Subodh's accepted profiles.
    assert subodh("(कखा) गघा। चछा (टठा) डढा") == [("कखा", "गघा। चछा"), ("टठा", "डढा")]
