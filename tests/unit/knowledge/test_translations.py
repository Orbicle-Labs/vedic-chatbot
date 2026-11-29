"""The translation sample (task A2.7): the request, the stored copies and the estimate.
Invented text only."""

from __future__ import annotations

import json

import pytest

from vedic.core.config import REPO_ROOT
from vedic.knowledge.translations import (
    PassageToTranslate,
    TranslationOutput,
    estimate,
    item_key,
    translation_row,
    user_message,
)

HINDI = PassageToTranslate("a" * 20, "hi", "नदी का जल सबको जीवन देता है।")
ENGLISH = PassageToTranslate("b" * 20, "en", "The river gives life to all <and> more.")
SANSKRIT = PassageToTranslate("c" * 20, "sa", "नदी जीवनं ददाति।")


def test_each_language_asks_for_the_others() -> None:
    assert user_message(HINDI).startswith("<targets>English</targets>")
    assert user_message(ENGLISH).startswith("<targets>Hindi</targets>")
    assert user_message(SANSKRIT).startswith("<targets>English, Hindi</targets>")


def test_the_passage_cannot_open_or_close_a_tag() -> None:
    text = user_message(ENGLISH)
    assert "&lt;and&gt;" in text and "<and>" not in text
    assert text.endswith("\n</passage>")


def test_only_the_languages_asked_for_are_kept_and_checked() -> None:
    out = TranslationOutput(english="The river gives life.", hindi="नदी")
    row = translation_row(HINDI, "k", out)
    assert (row["english"], row["hindi"], row["complete"]) == ("The river gives life.", "", True)
    missing = translation_row(SANSKRIT, "k", TranslationOutput(english="Life.", hindi=" "))
    assert missing["complete"] is False


def test_the_key_changes_with_the_prompt_and_model() -> None:
    key = item_key(HINDI, "sha", "model")
    assert key != item_key(HINDI, "sha2", "model") and key != item_key(HINDI, "sha", "other")


def test_a_sanskrit_passage_costs_more_than_one_language() -> None:
    prices = {"usd_in": 0.1, "usd_out": 0.5, "batch_discount": 0.5, "max_tokens": 4000}
    one = estimate([HINDI], system_chars=1000, **prices)  # type: ignore[arg-type]
    both = estimate([SANSKRIT], system_chars=1000, **prices)  # type: ignore[arg-type]
    assert both.output_tokens / len(SANSKRIT.text) > one.output_tokens / len(HINDI.text)
    assert estimate([], system_chars=1000, **prices).usd == 0  # type: ignore[arg-type]


def test_the_model_matches_session_cs_schema_file() -> None:
    path = REPO_ROOT / "prompts" / "translations" / "schema.json"
    if not path.is_file():
        pytest.skip("session C's prompts/translations is not on this branch yet (#111)")
    schema = json.loads(path.read_text(encoding="utf-8"))
    model = TranslationOutput.model_json_schema()
    assert set(schema["properties"]) == set(model["properties"])
    assert set(schema["required"]) == set(model["required"])
