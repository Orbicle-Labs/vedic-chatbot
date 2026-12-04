"""Cleaning one cell. Tests use invented text only. Never paste library text into a test."""

from __future__ import annotations

import unicodedata

import pytest

from vedic.library.clean import FILLERS, clean_cell, clean_commentary_cell, is_filler
from vedic.library.tables import CellRule


@pytest.mark.parametrize("filler", sorted(FILLERS))
def test_every_filler_word_becomes_empty(filler: str) -> None:
    assert clean_cell(filler) == ""
    assert clean_cell(f"  {filler.upper()}  ") == ""


@pytest.mark.parametrize("cell", ["Missing", '"Missing"', "N/A", " NULL ", "None", "NaN", "X"])
def test_filler_words_match_in_any_case_and_with_spaces(cell: str) -> None:
    assert is_filler(cell)
    assert clean_cell(cell) == ""


@pytest.mark.parametrize("cell", ["xenon", "Nanda", "not missing here", "N/A then text", "--"])
def test_text_that_only_contains_a_filler_word_is_kept(cell: str) -> None:
    assert clean_cell(cell) == cell


def test_a_cell_that_is_filler_once_tags_are_gone_becomes_empty() -> None:
    assert clean_cell("<br>missing<br/>") == ""
    assert clean_cell("<p> N/A </p>") == ""


def test_an_empty_cell_stays_empty() -> None:
    assert clean_cell("") == ""
    assert clean_cell("   \n  ") == ""


@pytest.mark.parametrize("tag", ["<br>", "<BR>", "<br/>", "<br />", "< br >"])
def test_br_tags_become_line_breaks(tag: str) -> None:
    assert clean_cell(f"पहला वाक्य।{tag}दूसरा वाक्य।") == "पहला वाक्य।\nदूसरा वाक्य।"


def test_html_tags_are_removed_and_their_text_kept() -> None:
    cell = '<p>The <b>bright</b> <font color="red">morning</font> star.</p>'
    assert clean_cell(cell) == "The bright morning star."


def test_angle_brackets_that_are_not_html_tags_are_kept() -> None:
    assert clean_cell("a < b and c > d") == "a < b and c > d"
    assert clean_cell("<सूर्य>") == "<सूर्य>"


def test_control_and_hidden_characters_are_removed() -> None:
    cell = "﻿सुबह​ की\x07 धूप­⁠"
    assert clean_cell(cell) == "सुबह की धूप"


def test_a_commentary_cell_takes_the_font_glyphs_as_standard_characters() -> None:
    # D-72: every cell but the plain mantra columns takes the map as written, then NFC.
    assert clean_commentary_cell("षि ") == unicodedata.normalize("NFC", "ऋषि ᳡")
    assert clean_cell("क", plain=True) == "क१"


def test_zero_width_joiners_stay_in_stored_text() -> None:
    assert clean_cell("क्‍ष") == "क्‍ष"
    assert clean_cell("क्‌ष") == "क्‌ष"


@pytest.mark.parametrize("space", [" ", " ", " ", " ", " ", "　"])
def test_wide_spaces_become_one_plain_space(space: str) -> None:
    assert clean_cell(f"river{space}{space}valley") == "river valley"


def test_en_quad_becomes_a_plain_space_and_not_its_nfc_twin() -> None:
    # NFC turns U+2000 into U+2002. The space rule must still catch it.
    assert clean_cell("hill top") == "hill top"


def test_line_breaks_are_unified_and_blank_lines_capped_at_one() -> None:
    assert clean_cell("one\r\ntwo\rthree\n\n\n\nfour") == "one\ntwo\nthree\n\nfour"


def test_spaces_at_line_ends_are_trimmed() -> None:
    assert clean_cell("  first line  \n   second line ") == "first line\nsecond line"


def test_output_is_nfc_for_decomposed_input() -> None:
    decomposed = "ढ़ और é"
    cleaned = clean_cell(decomposed)
    assert unicodedata.is_normalized("NFC", cleaned)
    assert cleaned == unicodedata.normalize("NFC", decomposed)


def test_output_is_nfc_when_a_hidden_character_sat_before_an_accent_mark() -> None:
    assert clean_cell("e​́") == "é"
    assert clean_cell("न​़") == "ऩ"
    assert clean_cell("e\x07́") == "é"


def test_a_commentary_cell_matching_its_columns_rule_is_dropped() -> None:
    rule = CellRule(drop_if_matches=r"^\s*seer\s*[-:]", reason="seer lines")
    assert clean_commentary_cell("seer: an invented name", rule) == ""
    assert clean_commentary_cell("<br> seer - another name", rule) == ""
    assert clean_commentary_cell("The seer speaks of rain.", rule) == "The seer speaks of rain."


def test_a_commentary_cell_without_a_rule_is_only_cleaned() -> None:
    assert clean_commentary_cell(" seer: kept <br>here ") == "seer: kept\nhere"
    assert clean_commentary_cell("missing") == ""
