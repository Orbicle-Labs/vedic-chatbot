"""Quote finding and the term check. Invented text, and single common words only."""

from __future__ import annotations

from vedic.knowledge.terms import TermChecker, loose, stem
from vedic.knowledge.textkeys import find_quote, norm, tokens


def test_norm_unifies_quotes_dashes_dandas_and_spaces() -> None:
    assert norm("  “a”—b c | d॥ ") == '"a"-b c । d।।'


def test_tokens_split_at_punctuation_and_keep_vowel_signs_attached() -> None:
    assert tokens("नदी, पर्वत। River-bank!") == ["नदी", "पर्वत", "river", "bank"]


def test_a_quote_is_found_word_for_word_despite_spacing_and_punctuation() -> None:
    passage = "The river runs past the old mill. It turns toward the hills."
    assert find_quote(passage, "the  old mill") is not None
    assert find_quote(passage, "It turns toward the hills") is not None
    start, end = find_quote(passage, "old mill") or (0, 0)
    assert norm(passage)[start:end] == "old mill"


def test_a_reworded_or_joined_quote_is_not_found() -> None:
    passage = "The river runs past the old mill. It turns toward the hills."
    assert find_quote(passage, "the ancient mill") is None
    assert find_quote(passage, "old mill toward the hills") is None
    assert find_quote(passage, "") is None


def test_loose_keys_meet_across_scripts_and_endings() -> None:
    assert stem(loose("Varuna")) == stem(loose("वरुणः"))
    assert stem(loose("वरुणम्")) == stem(loose("वरुण"))


def _checker() -> TermChecker:
    return TermChecker(
        name_words=["वरुण", "सविता"],
        sanskrit_words=["ऋतस्य", "पथा"],
        common_hindi_words=["नदी", "पानी"],
    )


def test_a_name_not_in_the_passage_is_missing() -> None:
    grounding = TermChecker.grounding_keys("नदी का पानी बहता है।")
    assert _checker().missing("वरुण नदी के विषय में क्या कहते हैं?", grounding) == ["वरुण"]


def test_a_name_in_another_form_in_the_passage_is_grounded() -> None:
    grounding = TermChecker.grounding_keys("वरुणः नदी का रक्षक है।")
    assert _checker().missing("वरुण किसकी रक्षा करते हैं?", grounding) == []


def test_capitalised_english_names_are_checked_and_ordinary_words_are_not() -> None:
    grounding = TermChecker.grounding_keys("The river flows to the sea.")
    assert _checker().missing("What does Savitar say about the river?", grounding) == ["savitar"]
    assert _checker().missing("Where does the river flow?", grounding) == []
