"""Question-and-answer sets: keys, messages, checks and the estimate. Invented text only."""

from __future__ import annotations

import json
from pathlib import Path

from vedic.core.config import REPO_ROOT
from vedic.knowledge.sets import (
    PassageForSets,
    SetItem,
    SetsOutput,
    build_sets,
    estimate,
    item_key,
    pilot_order,
    user_message,
)
from vedic.knowledge.terms import TermChecker

PASSAGE = PassageForSets(
    passage_id="0" * 20,
    mantra_id="rig/1/1/1",
    work_id="RiverNotesEnglish",
    work_title="River Notes English",
    lang="en",
    text="The river runs past the old mill. It turns toward the hills.",
    mantra_text="invented mantra words",
    deity="Varuna",
)
CHECKER = TermChecker(name_words=["Varuna", "Savitar"], sanskrit_words=[], common_hindi_words=[])


def _output() -> SetsOutput:
    return SetsOutput(
        points=["The river runs past the old mill.", "It bends toward the hills."],
        sets=[
            SetItem(
                point=1, question_hi="नदी कहाँ बहती है?", question_en="Where does the river run?"
            ),
            SetItem(point=1, question_hi="दोहराया?", question_en="Again?"),
            SetItem(point=2, question_hi="नदी किधर मुड़ती है?", question_en="Does Savitar turn it?"),
            SetItem(point=7, question_hi="कोई?", question_en="None?"),
        ],
    )


def test_one_set_per_point_with_its_quote_and_term_checks() -> None:
    rows, stats = build_sets(PASSAGE, "k" * 20, _output(), CHECKER)
    assert [(r["point"], r["quote_ok"], r["terms_ok"]) for r in rows] == [
        (1, True, True),
        (2, False, False),  # a reworded quote, and a name that is not in the passage
    ]
    assert rows[1]["terms_missing"] == ["savitar"]
    assert all(r["search_ok"] is None for r in rows)
    assert stats["sets_extra_for_point"] == 1 and stats["sets_bad_point"] == 1
    assert stats["points_without_set"] == 0


def test_a_set_id_depends_on_the_batch_key_and_the_point() -> None:
    first, _ = build_sets(PASSAGE, "a" * 20, _output(), CHECKER)
    again, _ = build_sets(PASSAGE, "a" * 20, _output(), CHECKER)
    other, _ = build_sets(PASSAGE, "b" * 20, _output(), CHECKER)
    assert [r["set_id"] for r in first] == [r["set_id"] for r in again]
    assert first[0]["set_id"] != other[0]["set_id"]


def test_the_batch_key_changes_with_the_prompt_or_the_model() -> None:
    base = item_key(PASSAGE, "sha1", "model-a")
    assert base == item_key(PASSAGE, "sha1", "model-a")
    assert base != item_key(PASSAGE, "sha2", "model-a")
    assert base != item_key(PASSAGE, "sha1", "model-b")


def test_the_message_holds_the_context_first_and_the_passage_last() -> None:
    message = user_message(PASSAGE)
    assert message.startswith("CONTEXT\nMantra reference: 1/1/1\nVeda: rig\nWork: River Notes")
    assert "Devata: Varuna" in message and "Rishi" not in message
    assert message.endswith("PASSAGE\n" + PASSAGE.text)


def test_the_estimate_grows_with_the_passages_and_the_worst_case_is_higher() -> None:
    prices = {"usd_in": 0.10, "usd_out": 0.50, "batch_discount": 0.5, "max_tokens": 8000}
    one = estimate([PASSAGE], system_chars=2000, **prices)
    three = estimate([PASSAGE] * 3, system_chars=2000, **prices)
    assert (one.items, three.items) == (1, 3)
    assert three.usd > one.usd > 0
    assert three.usd_worst > three.usd
    assert estimate([], system_chars=2000, **prices).usd == 0


def test_the_pilot_order_is_fixed_and_keeps_every_passage() -> None:
    ids = [f"{n:020x}" for n in range(50)]
    order = pilot_order(ids)
    assert order == pilot_order(reversed(ids))
    assert sorted(order) == sorted(ids) and order != ids


def test_the_schema_file_beside_the_prompt_matches_the_model() -> None:
    path: Path = REPO_ROOT / "prompts" / "sets" / "schema.json"
    assert json.loads(path.read_text(encoding="utf-8")) == SetsOutput.model_json_schema()
    assert not path.read_bytes().startswith(b"\xef\xbb\xbf")  # no byte order mark
    assert (REPO_ROOT / "prompts" / "sets" / "v1.md").is_file()


def test_the_schema_sent_to_the_model_has_no_description() -> None:
    # A description would be text the model reads beside the prompt; the prompt says it all (#37).
    assert '"description"' not in json.dumps(SetsOutput.model_json_schema())
