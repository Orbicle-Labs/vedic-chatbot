"""The keyword tokenizer, on invented text in Latin and Devanagari."""

from __future__ import annotations

import unicodedata

from vedic.search.tokens import tokens

DANDA, DOUBLE_DANDA, ABBREVIATION_SIGN = "।", "॥", "॰"
VIRAMA, NUKTA = "्", "़"
ZWJ, ZWNJ = "‍", "‌"


def test_latin_splits_on_spaces_and_punctuation_and_is_lower_case() -> None:
    assert tokens("Rivers, Hills;\nand the\tSKY!") == ["rivers", "hills", "and", "the", "sky"]


def test_latin_accent_is_the_same_composed_or_decomposed() -> None:
    assert tokens("café au lait") == tokens("café au lait") == ["café", "au", "lait"]


def test_devanagari_splits_on_spaces_danda_and_double_danda() -> None:
    text = f"कमल नदी के पास है{DANDA}फूल खिले{DOUBLE_DANDA}"
    assert tokens(text) == ["कमल", "नदी", "के", "पास", "है", "फूल", "खिले"]


def test_matras_and_virama_stay_inside_the_word() -> None:
    word = f"विद{VIRAMA}या"
    assert tokens(f"{word} पढ़ाई") == [word, "पढ़ाई"]


def test_precomposed_and_decomposed_nukta_give_the_same_token() -> None:
    precomposed = "पढ़ो"  # the single code point for DDHA with nukta
    decomposed = f"पढ{NUKTA}ो"  # DDHA, then the nukta sign
    expected = [unicodedata.normalize("NFC", decomposed)]
    assert tokens(precomposed) == tokens(decomposed) == expected


def test_vedic_accent_marks_stay_inside_the_word() -> None:
    word = "क॑ख॒ग᳒"  # udatta, anudatta, and a sign from the Vedic extensions
    assert tokens(f"{word} घ") == [word, "घ"]


def test_a_word_with_a_joiner_is_one_token_without_the_joiner() -> None:
    joined = f"क{VIRAMA}ष"
    assert tokens(f"क{VIRAMA}{ZWJ}ष") == [joined]
    assert tokens(f"क{VIRAMA}{ZWNJ}ष") == [joined]


def test_devanagari_digits_stay_in_a_token_and_the_abbreviation_sign_splits() -> None:
    assert tokens(f"अध्याय १२ ग{ABBREVIATION_SIGN}घ") == ["अध्याय", "१२", "ग", "घ"]


def test_latin_and_devanagari_in_one_line() -> None:
    assert tokens("Lotus कमल, River-नदी") == ["lotus", "कमल", "river", "नदी"]


def test_text_without_word_characters_gives_no_tokens() -> None:
    assert tokens("") == []
    assert tokens(f" {DANDA}{DOUBLE_DANDA} ,.;!? ") == []
