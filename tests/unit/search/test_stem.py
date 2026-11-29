"""The light Hindi stemmer (B2.5), on everyday Hindi words, not library text."""

from __future__ import annotations

import pytest

from vedic.search.stem import hindi_stem, stem_tokens


@pytest.mark.parametrize(
    ("word", "stem"),
    [
        ("किताबें", "किताब"),  # plural -ें
        ("लड़कियों", "लड़क"),  # -ियों, the longest ending wins over -ों
        ("खेलते", "खेल"),  # -ते
        ("खेलना", "खेल"),  # -ना
        ("दिखाएगी", "दिख"),  # -ाएगी
    ],
)
def test_the_longest_listed_ending_is_removed(word: str, stem: str) -> None:
    assert hindi_stem(word) == stem


def test_the_forms_of_one_word_share_a_stem() -> None:
    forms = ["खेलता", "खेलती", "खेलते", "खेलना", "खेलने"]
    assert {hindi_stem(form) for form in forms} == {"खेल"}


def test_at_least_two_letters_always_stay() -> None:
    assert hindi_stem("जा") == "जा"  # one letter and a sign: nothing to remove
    assert hindi_stem("जाएगा") == "जाएग"  # -ाएगा would leave one letter, so only -ा goes
    assert len(hindi_stem("नदी")) >= 2


def test_a_word_with_no_listed_ending_is_unchanged() -> None:
    assert hindi_stem("किताब") == "किताब"
    assert hindi_stem("पेड़") == "पेड़"


def test_latin_words_and_digits_pass_unchanged() -> None:
    assert hindi_stem("rivers") == "rivers"
    assert hindi_stem("12") == "12"


def test_stem_tokens_stems_only_the_devanagari_tokens_of_a_text() -> None:
    assert stem_tokens("किताबें और rivers 12") == ["किताब", "और", "rivers", "12"]
