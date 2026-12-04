"""D-72 on the question side: a text pasted from the society's site, where some Vedic signs are
font glyphs, is read as the standard characters the library is now built with (A's
`vedic.library.glyphs`). Invented words only; the glyphs come from A's map."""

from __future__ import annotations

from vedic.library.glyphs import GLYPHS
from vedic.search.exact import MantraText, MantraTextIndex
from vedic.search.tokens import tokens


def glyph_for(standard: str) -> str:
    """The private-use code point that A's map turns into `standard`."""
    return next(glyph for glyph, seq in GLYPHS.items() if seq == standard)


VOCALIC_R = glyph_for("ऋ")  # a letter, so it counts in every key
AVAGRAHA = glyph_for("ऽ")


def test_a_pasted_glyph_is_read_as_the_letter_it_stands_for() -> None:
    assert tokens(f"कख{VOCALIC_R}ग चछज") == tokens("कखऋग चछज")
    assert tokens(f"कख{AVAGRAHA}ग") == tokens("कखऽग")


def test_a_glyph_no_longer_splits_a_word_into_two_tokens() -> None:
    assert len(tokens(f"कख{VOCALIC_R}ग")) == 1


def test_standard_text_keeps_its_tokens() -> None:
    text = "कखऋग चछज टठड"
    assert tokens(text) == ["कखऋग", "चछज", "टठड"]


def test_a_mantra_pasted_from_the_site_with_a_glyph_matches_the_stored_letter_exactly() -> None:
    index = MantraTextIndex([MantraText("rig/1/1/1", "कखऋग चछज टठड", "")])
    found = index.match_text(f"कख{VOCALIC_R}ग चछज टठड")
    assert found and (found[0].mantra_id, found[0].tier) == ("rig/1/1/1", "exact")


def test_a_quote_with_a_glyph_is_found_as_a_quote() -> None:
    index = MantraTextIndex(
        [MantraText("rig/1/1/1", "कखऋग चछजझ टठडढ पफबभ यरलव", ""),
         MantraText("rig/1/1/2", "शषसह कखगघ चछजझ", "")]
    )  # fmt: skip
    found = index.match_text(f"कख{VOCALIC_R}ग चछजझ टठडढ")
    assert found and (found[0].mantra_id, found[0].tier) == ("rig/1/1/1", "quote")
