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
    exact_points,
    item_key,
    listed_topics,
    shared_text,
    topic_id,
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
    key = item_key(MANTRA, "sha", "model", "topics-a")
    assert key == item_key(MANTRA, "sha", "model", "topics-a")
    assert key != item_key(MANTRA, "sha", "model", "topics-b")
    assert key != item_key(MANTRA, "sha", "other-model", "topics-a")
    fewer = MantraForCard(**{**MANTRA.__dict__, "passages": MANTRA.passages[:1]})
    assert key != item_key(fewer, "sha", "model", "topics-a")


def test_the_topic_list_is_the_shared_text_and_each_request_starts_with_its_mantra() -> None:
    assert shared_text(topic_lines(TOPICS)) == "TOPICS\nt001\tWater\tजल\nt002\tForest\tवन"
    text = user_message(MANTRA)
    assert text.startswith("MANTRA\n") and "TOPICS" not in text and "t001" not in text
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
    row = card_row(MANTRA, "key", output, frozenset({"t001", "t002"}), topics_version="tv")
    assert [p["passage_id"] for p in row["points"]] == ["a" * 20, "b" * 20, None]
    assert [p["quote_ok"] for p in row["points"]] == [True, False, False]
    assert row["topics"] == ["t001"] and row["topics_unknown"] == ["t999"]
    assert row["points_ok"] is False and row["topics_ok"] is False
    # search gets only the exact point; the two failing ones stay in the row for the record
    assert [p["passage_id"] for p in exact_points(row)] == ["a" * 20]
    assert len(row["points"]) == 3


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
    row = card_row(MANTRA, "key", output, frozenset({"t001"}), topics_version="tv")
    assert row["points_ok"] and row["topics_ok"]


def test_a_topic_id_without_its_leading_zeros_is_read_as_the_list_writes_it() -> None:
    assert [topic_id(t) for t in ("t66", "t6", "t066", "t392")] == ["t066", "t006", "t066", "t392"]
    # only the short form is mended; anything else stays as written, so it stays unknown
    assert [topic_id(t) for t in ("t0066", "T066", "t66a", "66", " t66")] == [
        "t0066",
        "T066",
        "t66a",
        "66",
        " t66",
    ]


def test_a_card_with_short_topic_ids_passes_and_counts_each_topic_once() -> None:
    output = CardOutput(
        gist_hi="जल",
        gist_en="Water",
        points=[
            CardPoint(
                point_hi="जल", point_en="Water", passage=2, quote="The river gives life to all."
            )
        ],
        key_terms=[],
        topics=["t1", "t001", "t2", "t12"],
    )
    row = card_row(MANTRA, "key", output, frozenset({"t001", "t002"}), topics_version="tv")
    assert row["topics"] == ["t001", "t002"] and row["topics_unknown"] == ["t012"]
    assert row["topics_ok"] is False  # t012 is not in this list, short or not


def test_a_card_stored_before_the_mend_gives_search_its_listed_topics() -> None:
    stored = {"topics": ["t001"], "topics_unknown": ["t2", "t999"], "topics_ok": False}
    assert listed_topics(stored, frozenset({"t001", "t002"})) == ["t001", "t002"]


PRICES = {
    "usd_in": 2.0,
    "usd_out": 10.0,
    "usd_cache_write": 2.5,
    "usd_cache_read": 0.1,
    "batch_discount": 0.5,
    "max_tokens": 8000,
}


def test_the_estimate_counts_the_fixed_part_for_every_mantra() -> None:
    one = estimate([MANTRA], fixed_chars=1000, **PRICES)
    two = estimate([MANTRA, MANTRA], fixed_chars=1000, **PRICES)
    assert two.input_tokens == 2 * one.input_tokens and two.usd > one.usd > 0
    assert one.usd_worst > one.usd_no_cache > one.usd
    assert estimate([], fixed_chars=1000, **PRICES).usd == 0


def test_the_fixed_part_costs_the_write_price_on_a_miss_and_the_read_price_on_a_hit() -> None:
    # 1,600 characters at 1/1.6 a token are 1,000 fixed tokens; the mantra's own part is equal.
    small = estimate([MANTRA], fixed_chars=0, cache_hit=0.0, **PRICES)
    miss = estimate([MANTRA], fixed_chars=1600, cache_hit=0.0, **PRICES)
    hit = estimate([MANTRA], fixed_chars=1600, cache_hit=1.0, **PRICES)
    assert round(miss.usd - small.usd, 9) == round(1000 * 2.5 * 0.5 / 1_000_000, 9)
    assert round(hit.usd - small.usd, 9) == round(1000 * 0.1 * 0.5 / 1_000_000, 9)
    assert miss.usd == miss.usd_no_cache


def test_the_schema_file_beside_the_prompt_matches_the_model_and_has_no_description() -> None:
    path = REPO_ROOT / "prompts" / "cards" / "schema.json"
    schema = CardOutput.model_json_schema()
    assert json.loads(path.read_text(encoding="utf-8")) == schema
    assert '"description"' not in json.dumps(schema)
    assert (REPO_ROOT / "prompts" / "cards" / "v1.md").is_file()
