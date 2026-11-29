"""The loose Roman key: a Devanagari word and the same word typed in Roman letters meet.
Invented and ordinary words only."""

from __future__ import annotations

import pytest

from vedic.search.roman import deva_to_latin, latin_roman_keys, roman_key, roman_keys


@pytest.mark.parametrize(
    ("devanagari", "typed"),
    [
        ("कमल", "kamal"),  # Hindi's dropped short a
        ("देवता", "devta"),
        ("मंत्र", "mantra"),  # the nasal sign is n
        ("नदी", "nadee"),  # ee and i
        ("ऋषि", "rishi"),  # vocalic r and sh
        ("यज्ञ", "yagya"),  # jn and gy
        ("यज्ञ", "yajna"),
        ("भवन", "bhawan"),  # aspiration, w and v
        ("शक्ति", "shakti"),
    ],
)
def test_a_devanagari_word_and_its_roman_spelling_share_a_key(devanagari: str, typed: str) -> None:
    assert roman_key(devanagari) == roman_key(typed)


def test_iast_letters_meet_plain_roman() -> None:
    assert roman_key("ṛṣi") == roman_key("rishi") == roman_key("ऋषि")
    assert roman_key("śakti") == roman_key("shakti")


def test_different_words_keep_different_keys() -> None:
    assert roman_key("कमल") != roman_key("कलम")
    assert roman_key("नदी") != roman_key("नर")


def test_the_virama_removes_the_short_a_and_accents_and_digits_go() -> None:
    assert deva_to_latin("क्") == "k"
    assert deva_to_latin("क्ष") == "ksa"  # the second consonant keeps its short a
    assert deva_to_latin("क॑ख") == "kaka"
    assert deva_to_latin("नदी१२") == "nadi"


def test_the_keys_of_a_text_and_of_its_latin_words_only() -> None:
    assert roman_keys("कमल kamal 12") == [roman_key("कमल"), roman_key("kamal")]  # digits: no key
    assert latin_roman_keys("कमल kamal 12") == [roman_key("kamal")]


def test_a_word_with_no_letters_left_has_no_key() -> None:
    assert roman_key("ऽ") == "" and roman_keys("ऽ ।") == []
