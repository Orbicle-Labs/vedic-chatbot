"""Study cards (task A2.4): the request, the checks on a card and the estimate. Invented text."""

from __future__ import annotations

import json

from vedic.core.config import REPO_ROOT
from vedic.knowledge.cards import (
    CardOutput,
    CardPassage,
    CardPoint,
    MantraForCard,
    card_row,
    estimate,
    item_key,
    topic_lines,
    user_message,
)

MANTRA = MantraForCard(
    mantra_id="rig/1/1/1",
    mantra_text="कखगा चछजा टठडा",
    pada="कखगा । चछजा । टठडा ॥",
    deity="कलशः",
    seer="सुकविः",
    metre="वेणुका",
    passages=(
        CardPassage(
            "a" * 20, "River Notes Hindi", "hi", "नदी का जल सबको जीवन देता है। वन रक्षा करता है।"
        ),
        CardPassage(
            "b" * 20, "River Notes English", "en", "The river gives life to all. The forest guards."
        ),
    ),
)
TOPICS = [("t001", "Water", "जल"), ("t002", "Forest", "वन")]


def test_the_key_changes_with_the_passages_prompt_model_and_topic_list() -> None:
    key = item_key(MANTRA, "sha", "model", "v1")
    assert key == item_key(MANTRA, "sha", "model", "v1")
    assert key != item_key(MANTRA, "sha", "model", "v2")
    fewer = MantraForCard(**{**MANTRA.__dict__, "passages": MANTRA.passages[:1]})
    assert key != item_key(fewer, "sha", "model", "v1")


def test_the_request_gives_the_topics_first_then_the_numbered_passages() -> None:
    text = user_message(MANTRA, topic_lines(TOPICS))
    assert text.startswith("TOPICS\nt001\tWater\tजल\nt002\tForest\tवन")
    assert text.index("MANTRA") < text.index("[1] River Notes Hindi (hi)")
    assert "[2] River Notes English (en)\nThe river gives life to all." in text
    assert "Mantra reference: 1/1/1" in text and "Devata: कलशः" in text


def test_a_card_maps_passage_numbers_to_ids_and_checks_each_quote() -> None:
    output = CardOutput(
        gist_hi="जल और वन",
        gist_en="Water and forest",
        points=[
            CardPoint(
                point_hi="जल जीवन है",
                point_en="Water is life",
                passage=1,
                quote="नदी का जल सबको जीवन देता है।",
            ),
            CardPoint(point_hi="वन", point_en="Forest", passage=2, quote="The forest protects."),
            CardPoint(point_hi="?", point_en="?", passage=9, quote="anything"),
        ],
        key_terms=["जल"],
        topics=["t001", "t999", "t001"],
    )
    row = card_row(MANTRA, "key", output, frozenset({"t001", "t002"}))
    assert [p["passage_id"] for p in row["points"]] == ["a" * 20, "b" * 20, None]
    assert [p["quote_ok"] for p in row["points"]] == [True, False, False]
    assert row["topics"] == ["t001"] and row["topics_unknown"] == ["t999"]
    assert row["points_ok"] is False and row["topics_ok"] is False


def test_a_good_card_passes_both_checks() -> None:
    output = CardOutput(
        gist_hi="जल",
        gist_en="Water",
        points=[
            CardPoint(
                point_hi="जल", point_en="Water", passage=2, quote="The river gives life to all."
            )
        ],
        key_terms=[],
        topics=["t001"],
    )
    row = card_row(MANTRA, "key", output, frozenset({"t001"}))
    assert row["points_ok"] and row["topics_ok"]


def test_the_estimate_counts_the_fixed_part_for_every_mantra() -> None:
    prices = {"usd_in": 2.0, "usd_out": 10.0, "batch_discount": 0.5, "max_tokens": 8000}
    one = estimate([MANTRA], fixed_chars=1000, **prices)
    two = estimate([MANTRA, MANTRA], fixed_chars=1000, **prices)
    assert two.input_tokens == 2 * one.input_tokens and two.usd > one.usd > 0
    assert one.usd_worst > one.usd
    assert estimate([], fixed_chars=1000, **prices).usd == 0


def test_the_schema_file_beside_the_prompt_matches_the_model_and_has_no_description() -> None:
    path = REPO_ROOT / "prompts" / "cards" / "schema.json"
    schema = CardOutput.model_json_schema()
    assert json.loads(path.read_text(encoding="utf-8")) == schema
    assert '"description"' not in json.dumps(schema)
    assert (REPO_ROOT / "prompts" / "cards" / "v1.md").is_file()
