"""Script detection and Roman Sanskrit. Invented words and questions only."""

from __future__ import annotations

import pytest

from vedic.answer.script import NO_SCRIPT, detect_script, roman_sanskrit, roman_scheme


@pytest.mark.parametrize(
    ("text", "script"),
    [
        ("अग्नि को दूत क्यों कहा गया", "Deva"),
        ("Why is the fire called a messenger?", "Latn"),
        ("agni ko doot kyon kaha gaya", "Latn"),
        ("ગુજરાતી પ્રશ્ન", "Gujr"),
        ("Rigveda अग्नि को दूत क्यों कहा गया", "Deva"),  # most letters decide
        ("123 ? !", NO_SCRIPT),
    ],
)
def test_the_script_is_the_one_most_letters_are_written_in(text: str, script: str) -> None:
    assert detect_script(text) == script


@pytest.mark.parametrize(
    ("word", "scheme"),
    [
        ("jñāna", "iast"),
        ("śānti", "iast"),
        ("kRSNa", "hk"),
        ("zAnti", "hk"),
        ("R^iShi", "itrans"),
        ("praj~nA", "itrans"),
        ("kRShNa", "itrans"),
    ],
)
def test_a_word_with_a_sure_mark_gets_its_scheme(word: str, scheme: str) -> None:
    assert roman_scheme(word) == scheme


@pytest.mark.parametrize(
    "word",
    ["dharma", "Rigveda", "Shiva", "cliché", "café", "YouTube", "iOS", "RV", "AV", "I", "1.1.1"],
)
def test_plain_english_and_roman_hindi_words_are_not_taken_for_sanskrit(word: str) -> None:
    assert roman_scheme(word) is None


def test_each_scheme_is_turned_into_devanagari() -> None:
    found = roman_sanskrit("compare jñāna with kRSNa and R^iShi")
    assert [(term.typed, term.scheme, term.devanagari) for term in found] == [
        ("jñāna", "iast", "ज्ञान"),
        ("kRSNa", "hk", "कृष्ण"),
        ("R^iShi", "itrans", "ऋषि"),
    ]


def test_a_vedic_l_before_a_vowel_is_the_consonant_and_accents_are_dropped() -> None:
    found = roman_sanskrit("what is pāḷe and kūḷhé")  # invented words
    assert [term.devanagari for term in found] == ["पाळे", "कूळ्हे"]
    assert roman_sanskrit("kḷpta")[0].devanagari == "कॢप्त"  # no vowel after it: the vowel ḷ


def test_an_accent_is_dropped_from_a_vowel_and_never_from_a_consonant() -> None:
    # In NFD, ś is s with the same acute that marks a Vedic accent.
    (term,) = roman_sanskrit("ṛ́ṣi śā́nti śiva")
    assert term.devanagari == "ऋषि शान्ति शिव"


def test_neighbouring_words_form_one_term_and_an_accent_counts_only_beside_a_mark() -> None:
    (term,) = roman_sanskrit("What do the words nadím pāḷe mean?")  # invented words
    assert term.typed == "nadím pāḷe"
    assert term.devanagari == "नदिम् पाळे"
    assert roman_sanskrit("Is cliché a fair word here?") == []


def test_punctuation_ends_a_term_and_the_span_points_into_the_text() -> None:
    text = "jñāna, śānti."
    found = roman_sanskrit(text)
    assert [term.devanagari for term in found] == ["ज्ञान", "शान्ति"]
    assert [text[term.start : term.end] for term in found] == ["jñāna", "śānti"]
