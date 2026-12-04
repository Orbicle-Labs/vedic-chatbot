"""D-72 (#237): the 30 known font glyphs become standard characters at the build; a plain column
takes them without their accent marks. Invented syllables and code points only."""

from __future__ import annotations

import unicodedata

import pytest

from vedic.library.glyphs import ACCENT_MARKS, GLYPHS, UNREAD, standard_glyphs

KAMPA_ONE, KAMPA_THREE = "", ""
SVARITA, ANUDATTA_GLYPH = "", ""


def _private_use(text: str) -> list[str]:
    return [ch for ch in text if 0xE000 <= ord(ch) <= 0xF8FF]


def test_the_map_holds_the_30_code_points_the_lead_said_yes_to() -> None:
    assert len(GLYPHS) == 30
    assert all(_private_use(glyph) == [glyph] for glyph in GLYPHS)
    assert not any(_private_use(seq) for seq in GLYPHS.values())
    assert not UNREAD & GLYPHS.keys()


@pytest.mark.parametrize(("glyph", "standard"), sorted(GLYPHS.items()))
def test_each_glyph_becomes_its_standard_characters(glyph: str, standard: str) -> None:
    assert standard_glyphs(f"क{glyph}ख") == f"क{standard}ख"


def test_the_unread_glyphs_stay_as_they_are() -> None:
    text = "क" + "".join(sorted(UNREAD)) + "ख"
    assert standard_glyphs(text) == text
    assert standard_glyphs(text, plain=True) == text


def test_a_kampa_keeps_its_strokes_in_the_accented_text_and_only_its_digit_in_the_plain() -> None:
    assert standard_glyphs(f"क{KAMPA_ONE}") == "क१॒॑"
    assert standard_glyphs(f"क{KAMPA_THREE}") == "क३॒॑"
    assert standard_glyphs(f"क{KAMPA_ONE}", plain=True) == "क१"
    assert standard_glyphs(f"क{KAMPA_THREE}", plain=True) == "क३"


def test_a_plain_column_takes_no_accent_mark_from_the_map() -> None:
    text = "क" + "".join(GLYPHS) + "ख"
    plain = standard_glyphs(text, plain=True)
    assert not any(ch in ACCENT_MARKS for ch in plain)
    assert not _private_use(plain)
    assert standard_glyphs(f"क{SVARITA}ख", plain=True) == "कख"


def test_a_plain_column_keeps_the_signs_that_are_no_accent() -> None:
    # The avagraha, the vocalic R and the anusvara signs are letters and nasals, not accents.
    for glyph in ("", "", "", "", ""):
        assert standard_glyphs(glyph, plain=True) == GLYPHS[glyph]


def test_a_kampa_followed_by_its_anudatta_writes_the_anudatta_once() -> None:
    assert standard_glyphs(f"क{KAMPA_ONE}{ANUDATTA_GLYPH}ख") == "क१॒॑ख"
    assert standard_glyphs(f"क{KAMPA_ONE}{ANUDATTA_GLYPH}ख", plain=True) == "क१ख"


def test_the_yajurveda_anusvara_sign_is_not_the_candrabindu_virama() -> None:
    # #237 point 3: U+F15C stands after long vowels, U+A8F3 after short ones; they stay apart.
    assert standard_glyphs("") == "ᳬं"
    assert "ꣳ" not in standard_glyphs("")


def test_every_replacement_is_nfc_after_a_letter() -> None:
    for glyph in GLYPHS:
        for plain in (False, True):
            text = standard_glyphs(f"का{glyph}", plain=plain)
            assert unicodedata.normalize("NFC", text) == text, f"U+{ord(glyph):04X}"
