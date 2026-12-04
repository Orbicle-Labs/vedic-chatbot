"""The mantra key. Tests use invented words with accent marks, never a real mantra."""

from __future__ import annotations

import unicodedata

import pytest

from vedic.library.mantras import is_vedic_accent, mantra_key

UDATTA, ANUDATTA = "॑", "॒"


def test_accent_marks_spaces_punctuation_and_digits_leave_the_key() -> None:
    accented = f"न{ANUDATTA}दी प{UDATTA}र्वत{ANUDATTA} । तट॥१२॥ 3"
    assert mantra_key(accented) == "नदीपर्वततट"


def test_the_accented_and_plain_text_of_one_mantra_share_a_key() -> None:
    assert mantra_key(f"व{UDATTA}न{ANUDATTA}म् उ{UDATTA}प") == mantra_key("वनम् उप")


@pytest.mark.parametrize("mark", ["᳐", "᳴", "꣠", "꣱"])
def test_vedic_extension_accents_leave_the_key(mark: str) -> None:
    assert mantra_key(f"वन{mark}म्") == "वनम्"


def test_vowel_signs_virama_nukta_and_avagraha_stay_in_the_key() -> None:
    word = "क़िताबोंऽर्क्"
    assert mantra_key(word) == unicodedata.normalize("NFC", word)


def test_decomposed_and_precomposed_letters_give_one_key() -> None:
    assert mantra_key("\u0929दी") == mantra_key("न\u093cदी")


def test_joiners_leave_the_key() -> None:
    assert mantra_key("क्‍ष") == "क्ष"


def test_only_combining_vedic_marks_count_as_accents() -> None:
    assert is_vedic_accent(UDATTA)
    assert is_vedic_accent("᳐")
    assert not is_vedic_accent("़")  # nukta
    assert not is_vedic_accent("ᳵ")  # a Vedic sign that is a letter, not a mark


def test_the_atharvaveda_independent_svarita_is_an_accent_though_a_spacing_mark() -> None:
    # D-72 writes U+1CE1 in the accented columns; the plain text holds none (B on 387194b).
    assert is_vedic_accent("᳡")
    assert mantra_key("क᳡ख॑") == mantra_key("कख") == "कख"
    assert not is_vedic_accent("᳷")  # another spacing mark of the block, a sign
