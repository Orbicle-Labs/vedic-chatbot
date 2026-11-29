"""Text rules. Invented text only."""

from __future__ import annotations

import unicodedata

from vedic.core.text import (
    clean_cell,
    clean_text,
    same_text_key,
    search_key,
    sentence_spans,
    sentences,
    strip_accents,
    words,
)


def test_clean_text_is_nfc_and_drops_hidden_characters() -> None:
    raw = "पढ़ना​  अच्छा है﻿\r\n\r\n\r\n\r\nसच\x02"
    cleaned = clean_text(raw)
    assert unicodedata.is_normalized("NFC", cleaned)
    assert cleaned == "पढ़ना अच्छा है\n\nसच"


def test_one_form_for_nukta_letters() -> None:
    assert clean_text("ढ़") == clean_text("ढ़")


def test_placeholder_cells_become_empty() -> None:
    for value in (None, "", "  N/A ", "missing", '"Missing"', "-", "x"):
        assert clean_cell(value) == ""


def test_cells_lose_markup_and_whole_floats_lose_their_point() -> None:
    assert clean_cell("first line<br/>second <b>bold</b>") == "first line\nsecond bold"
    assert clean_cell(12.0) == "12"


def test_search_key_removes_joiners_but_stored_text_keeps_them() -> None:
    word = "क्‍ष"
    assert "‍" in clean_text(word)
    assert "‍" not in search_key(word)
    assert search_key("  Agni   DEVA ") == "agni deva"


def test_sentences_split_on_danda_question_mark_and_full_stop() -> None:
    text = "पहला वाक्य है। दूसरा वाक्य॥१॥ Is this third? Yes. 3. a list item"
    assert sentences(text) == [
        "पहला वाक्य है।",
        "दूसरा वाक्य॥१॥",
        "Is this third?",
        "Yes.",
        "3. a list item",
    ]


def test_sentence_spans_point_into_the_text() -> None:
    text = "  one. two  "
    assert [text[a:b] for a, b in sentence_spans(text)] == ["one.", "two"]


def test_words_keep_vowel_signs_and_split_on_danda() -> None:
    assert words("नमस्ते मित्रं।सुप्रभातम्") == ["नमस्ते", "मित्रं", "सुप्रभातम्"]
    assert words("Agni, the Priest!") == ["agni", "the", "priest"]


def test_accents_are_removed_for_same_text_keys() -> None:
    accented = "अ॑ग्नि"
    assert strip_accents(accented) == "अग्नि"
    assert same_text_key("अ॑ग्नि। 1") == same_text_key("अग्नि")
