"""4.5: the D-66 quarantine in what AI writes from the library. A study card or a set for one of
the 776 left-out Atharvaveda mantras is written without its deity, seer and metre cells, under a
key of its own, and an item written before with those cells is never used again. The cells stay
stored as they are. Invented text and invented mantras only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.core.ids import content_hash
from vedic.knowledge import cards, cards_run, sets
from vedic.knowledge.cards import CardOutput, CardPassage, CardPoint, MantraForCard
from vedic.knowledge.for_search import FIRST_TOPICS, cards_for_search, sets_for_search
from vedic.knowledge.sets import PassageForSets, SetItem, SetsOutput
from vedic.knowledge.terms import TermChecker
from vedic.library.shifted import is_left_out

# Invented cells, as the export might hold them.
DEITY, SEER, METRE = "कलशः", "सुकविः", "वेणुका"
LEFT_OUT = ("atharva/14/1/1", "atharva/16/4/0/2", "atharva/18/4/89", "atharva/19/71/1")
CONTROLS = ("atharva/13/1/1", "atharva/19/1/1", "atharva/19/71/2", "rig/14/1/1", "rig/1/1/1")


@pytest.mark.parametrize("mantra_id", LEFT_OUT)
def test_the_left_out_mantras_are_the_block_and_19_71_1_by_their_ids(mantra_id: str) -> None:
    assert is_left_out(mantra_id)


@pytest.mark.parametrize("mantra_id", CONTROLS)
def test_no_other_mantra_is_left_out(mantra_id: str) -> None:
    assert not is_left_out(mantra_id)


def a_mantra(mantra_id: str) -> MantraForCard:
    return MantraForCard(
        mantra_id=mantra_id,
        mantra_text="कखगा चछजा",
        pada="कखगा । चछजा ॥",
        deity=DEITY,
        seer=SEER,
        metre=METRE,
        passages=(CardPassage("a" * 20, "River Notes Hindi", "hi", "नदी का जल जीवन देता है।"),),
    )


def a_passage(mantra_id: str) -> PassageForSets:
    return PassageForSets(
        passage_id="b" * 20,
        mantra_id=mantra_id,
        work_id="RiverNotesEnglish",
        work_title="River Notes English",
        lang="en",
        text="The river runs past the old mill.",
        mantra_text="invented mantra words",
        pada="invented pada words",
        deity=DEITY,
        seer=SEER,
        metre=METRE,
    )


CELLS = ("Devata:", "Rishi:", "Chhanda:", DEITY, SEER, METRE)


@pytest.mark.parametrize("mantra_id", LEFT_OUT)
def test_a_left_out_mantra_is_sent_to_the_writer_without_its_three_cells(mantra_id: str) -> None:
    card = cards.user_message(a_mantra(mantra_id))
    for text in (card, sets.user_message(a_passage(mantra_id))):
        assert not any(cell in text for cell in CELLS)
        assert "Mantra: " in text and "Pada form: " in text
    assert "नदी का जल जीवन देता है।" in card  # the passages still go
    # The cells are not taken from the stored item: they stay as the export has them.
    assert a_mantra(mantra_id).deity == DEITY and a_passage(mantra_id).metre == METRE


@pytest.mark.parametrize("mantra_id", CONTROLS)
def test_any_other_mantra_is_sent_with_its_cells_as_before(mantra_id: str) -> None:
    for text in (cards.user_message(a_mantra(mantra_id)), sets.user_message(a_passage(mantra_id))):
        assert f"Devata: {DEITY}" in text and f"Rishi: {SEER}" in text
        assert f"Chhanda: {METRE}" in text


def test_a_set_question_cannot_take_its_terms_from_a_left_out_mantras_cells() -> None:
    assert DEITY not in sets.grounding_text(a_passage(LEFT_OUT[0]))
    assert DEITY in sets.grounding_text(a_passage(CONTROLS[0]))


def old_card_key(mantra: MantraForCard) -> str:
    """The card key as it was before 4.5."""
    passages = "|".join(p.passage_id for p in mantra.passages)
    return content_hash(mantra.mantra_id, passages, "sha", "model", "topics")


def old_set_key(passage: PassageForSets, experiment: str | None = None) -> str:
    """The set key as it was before 4.5."""
    parts = [passage.text, passage.passage_id, "sha", "model"]
    if experiment is not None:
        parts.append(f"experiment:{experiment}")
    return content_hash(*parts)


@pytest.mark.parametrize("mantra_id", LEFT_OUT)
def test_a_left_out_mantra_gets_new_keys_so_an_item_made_with_its_cells_is_not_done(
    mantra_id: str,
) -> None:
    mantra, passage = a_mantra(mantra_id), a_passage(mantra_id)
    assert cards.item_key(mantra, "sha", "model", "topics") != old_card_key(mantra)
    assert sets.item_key(passage, "sha", "model") != old_set_key(passage)
    assert sets.item_key(passage, "sha", "model", "exp-a") != old_set_key(passage, "exp-a")


@pytest.mark.parametrize("mantra_id", CONTROLS)
def test_any_other_mantra_keeps_its_keys_and_is_never_paid_for_twice(mantra_id: str) -> None:
    mantra, passage = a_mantra(mantra_id), a_passage(mantra_id)
    assert cards.item_key(mantra, "sha", "model", "topics") == old_card_key(mantra)
    assert sets.item_key(passage, "sha", "model") == old_set_key(passage)
    assert sets.item_key(passage, "sha", "model", "exp-a") == old_set_key(passage, "exp-a")


def test_the_mark_of_the_quarantine_is_a_real_word() -> None:
    # The mark must say what it is: not blank, and long enough to name its decision. What
    # gives a left-out mantra its key from before 4.5 back is no mark at all, as for a mantra
    # no longer left out (shifted.py); an empty mark would still change the key, because
    # content_hash joins its parts with a separator. The keys tests above cover no mark.
    from vedic.library.shifted import LEFT_OUT_KEY

    assert LEFT_OUT_KEY.strip() == LEFT_OUT_KEY and len(LEFT_OUT_KEY) >= 8


# The rule of the 776 and its mark change together (A3.2). Each mark that LEFT_OUT_KEY has had,
# oldest first, with the probes that its rule leaves out. When the society's answer or the lead
# changes the rule, give LEFT_OUT_KEY a new mark in shifted.py and add a row here; never edit a
# row. A mantra that leaves the 776 needs a mark of its own too, never none (shifted.py).
PROBES = (
    *(f"atharva/{kand}/1/1" for kand in range(1, 21)),
    *LEFT_OUT,
    *CONTROLS,
    "sama/14/1",
    "yajur/18/1",
)
MARKS = {
    "details-left-out:D-66": frozenset(
        {*(f"atharva/{kand}/1/1" for kand in range(14, 19)), *LEFT_OUT}
    ),
}


def rule_has_its_mark() -> bool:
    from vedic.library.shifted import LEFT_OUT_KEY

    left_out = frozenset(probe for probe in PROBES if is_left_out(probe))
    return list(MARKS)[-1] == LEFT_OUT_KEY and MARKS[LEFT_OUT_KEY] == left_out


def test_the_rule_of_the_776_has_not_changed_under_its_mark() -> None:
    assert rule_has_its_mark(), "the 776 changed: give LEFT_OUT_KEY a new mark and a new row"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ALSO_LEFT_OUT", frozenset()),  # the society says 19/71/1 is as headed
        ("BLOCK_KANDS", range(14, 18)),  # a narrowed block
        ("BLOCK_KANDS", range(14, 20)),  # a widened block
    ],
)
def test_a_changed_rule_under_the_same_mark_is_caught(
    monkeypatch: pytest.MonkeyPatch, name: str, value: object
) -> None:
    from vedic.library import shifted

    monkeypatch.setattr(shifted, name, value)
    assert not rule_has_its_mark()


def test_a_card_and_a_set_say_whether_they_were_written_under_the_quarantine() -> None:
    output = CardOutput(
        gist_hi="जल",
        gist_en="Water",
        points=[CardPoint(point_hi="जल", point_en="Water", passage=1, quote="नदी का जल")],
        key_terms=["जल"],
        topics=["t001"],
    )
    for mantra_id, left_out in ((LEFT_OUT[0], True), (CONTROLS[0], False)):
        row = cards.card_row(
            a_mantra(mantra_id), "k", output, frozenset({"t001"}), topics_version="v1"
        )
        assert row["details_left_out"] is left_out
        made, _ = sets.build_sets(
            a_passage(mantra_id),
            "k",
            SetsOutput(
                points=["The river runs past the old mill."],
                sets=[SetItem(point=1, question_hi="नदी?", question_en="Where is the river?")],
            ),
            TermChecker(name_words=[], sanskrit_words=[], common_hindi_words=[]),
        )
        assert [s["details_left_out"] for s in made] == [left_out]


# Reuse: what search reads of the items already made.

PL, PC = "l" * 20, "c" * 20
PASSAGES = {PL: LEFT_OUT[0], PC: CONTROLS[0]}


def write_lines(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def a_card(card_id: str, mantra_id: str, passage_id: str, **extra: Any) -> dict[str, Any]:
    point = {"point_hi": "जल", "point_en": "Water", "quote": "नदी", "quote_span": [0, 3]}
    return {
        "card_id": card_id,
        "mantra_id": mantra_id,
        "gist_hi": "जल",
        "gist_en": "Water",
        "points": [{**point, "passage_id": passage_id, "quote_ok": True}],
        "key_terms": ["जल"],
        "topics": ["t001"],
        "topics_unknown": [],
        "points_ok": True,
        "topics_ok": True,
        **extra,
    }


def test_a_card_made_with_a_left_out_mantras_cells_is_never_used_by_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cards_run, "load_topics", lambda version: [("t001", "Water", "जल")])
    write_lines(
        tmp_path / "cards.jsonl",
        [
            a_card("old-left", LEFT_OUT[0], PL),  # made before 4.5, with the cells
            a_card("old-control", CONTROLS[0], PC),  # made before 4.5: still good
        ],
    )
    done = [
        {"key": "old-left", "mantra_id": LEFT_OUT[0]},
        {"key": "old-control", "mantra_id": CONTROLS[0]},
    ]
    write_lines(tmp_path / "done.jsonl", done)
    found = [c.mantra_id for c in cards_for_search("mini", root=tmp_path, passages=PASSAGES)]
    assert found == [CONTROLS[0]]
    # Written again under the quarantine, the card is used.
    with (tmp_path / "cards.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(a_card("new-left", LEFT_OUT[0], PL, details_left_out=True)) + "\n")
    write_lines(tmp_path / "done.jsonl", [*done, {"key": "new-left", "mantra_id": LEFT_OUT[0]}])
    found = [c.card_id for c in cards_for_search("mini", root=tmp_path, passages=PASSAGES)]
    assert sorted(found) == ["new-left", "old-control"]
    assert FIRST_TOPICS  # the cards here name their list, so the pilot's list is not read


def a_set(set_id: str, key: str, passage_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "set_id": set_id,
        "key": key,
        "passage_id": passage_id,
        "mantra_id": PASSAGES[passage_id],
        "point": 1,
        "answer": "नदी बहती है",
        "question_hi": "नदी क्या करती है?",
        "question_en": "What does the river do?",
        "quote_ok": True,
        "quote_span": [0, 3],
        "terms_ok": True,
        "terms_missing": [],
        "search_ok": None,
        **extra,
    }


def test_a_set_made_with_a_left_out_mantras_cells_is_never_used_by_search(tmp_path: Path) -> None:
    write_lines(
        tmp_path / "sets.jsonl",
        [
            a_set("s-old-left", "k-left", PL),
            a_set("s-control", "k-control", PC),
            a_set("s-new-left", "k-left-2", PL, details_left_out=True),
        ],
    )
    done = [
        {"key": "k-left", "passage_id": PL},
        {"key": "k-control", "passage_id": PC},
    ]
    write_lines(tmp_path / "done.jsonl", done)
    found = [s.set_id for s in sets_for_search("mini", root=tmp_path, passages=PASSAGES)]
    assert found == ["s-control"]
    write_lines(tmp_path / "done.jsonl", [*done, {"key": "k-left-2", "passage_id": PL}])
    found = [s.set_id for s in sets_for_search("mini", root=tmp_path, passages=PASSAGES)]
    assert found == ["s-control", "s-new-left"]
