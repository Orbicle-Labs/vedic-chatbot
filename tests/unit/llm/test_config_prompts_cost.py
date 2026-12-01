from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vedic.llm.config import ClaudeModel, EmbeddingModel, model_book, parse_book
from vedic.llm.cost import claude_cost, claude_worst_case, embedding_cost
from vedic.llm.errors import GatewayError, UnknownRole
from vedic.llm.prompts import load_prompt

HAIKU = ClaudeModel(key="haiku", id="model-h", usd_in=0.10, usd_out=0.50)
SONNET = ClaudeModel(key="sonnet", id="model-s", usd_in=2.0, usd_out=10.0, usd_cache_read=0.10)


def test_every_role_in_the_real_config_names_a_known_claude_model() -> None:
    book = model_book()
    assert book.roles
    for role in book.roles.values():
        assert book.claude_model(role).id
    assert book.embedding.id
    assert book.daily_cap_usd > 0


def test_batch_discount_is_not_read_as_a_model() -> None:
    assert "batch_discount" not in model_book().claude


def test_an_unknown_role_is_refused() -> None:
    with pytest.raises(UnknownRole):
        model_book().role("no_such_role")


def test_a_role_that_names_an_unknown_model_fails_loudly() -> None:
    models = {
        "anthropic": {"haiku": {"id": "m", "usd_in": 1, "usd_out": 1}},
        "google": {"embedding": {"id": "e", "usd_in": 1, "max_input_tokens": 10, "full_dim": 8}},
        "roles": {"write": {"model": "nonesuch"}},
    }
    with pytest.raises(GatewayError, match="unknown model"):
        parse_book(models, {"spend": {"daily_cap_usd": 1}})


_MODELS = {
    "anthropic": {"haiku": {"id": "m", "usd_in": 1, "usd_out": 1}},
    "google": {"embedding": {"id": "e", "usd_in": 1, "max_input_tokens": 10, "full_dim": 8}},
    "roles": {"write": {"model": "haiku"}},
}


def test_a_role_without_thinking_sends_its_models_off_switch(tmp_path: Path) -> None:
    from vedic.llm.gateway import claude_call

    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "v1.md").write_text("An invented prompt.", encoding="utf-8")
    import os

    os.environ["VEDIC_PROMPTS_DIR"] = str(tmp_path)
    try:
        writer = claude_call("write_normal", ("p", 1), "q", None).request
        checker = claude_call("support_check", ("p", 1), "q", None).request
        reader = claude_call("understand", ("p", 1), "q", None).request
    finally:
        del os.environ["VEDIC_PROMPTS_DIR"]
    assert writer["thinking"] == {"type": "between_tools"}  # Sonnet 5.5 refuses "disabled"
    assert writer["output_config"]["effort"] == "low"
    assert checker["thinking"] == {"type": "disabled"}  # Haiku's off switch
    # #213: understand thinks again, with room for it; its off switch moved routes to theme
    assert "thinking" not in reader and reader["max_tokens"] == 1200


@pytest.mark.parametrize(
    ("role", "message"),
    [
        ({"model": "opus", "no_thinking": True}, "cannot turn thinking off"),
        ({"model": "haiku", "no_thinking": True, "effort": "max"}, "high or below"),
    ],
)
def test_thinking_off_is_refused_where_the_api_refuses_it(
    role: dict[str, Any], message: str
) -> None:
    models = {
        "anthropic": {
            "haiku": {"id": "h", "usd_in": 1, "usd_out": 1, "thinking_off": {"type": "disabled"}},
            "opus": {"id": "o", "usd_in": 1, "usd_out": 1},
        },
        "google": _MODELS["google"],
        "roles": {"r": role},
    }
    with pytest.raises(GatewayError, match=message):
        parse_book(models, {"spend": {"daily_cap_usd": 1}})


def test_gemini_paid_tier_is_off_unless_app_yaml_says_true() -> None:
    assert parse_book(_MODELS, {"spend": {"daily_cap_usd": 1}}).gemini_paid_tier is False
    on = {"spend": {"daily_cap_usd": 1}, "providers": {"gemini_paid_tier": True}}
    assert parse_book(_MODELS, on).gemini_paid_tier is True
    loose = {"spend": {"daily_cap_usd": 1}, "providers": {"gemini_paid_tier": "yes"}}
    with pytest.raises(GatewayError, match="true or false"):
        parse_book(_MODELS, loose)


def test_a_prompt_loads_from_its_versioned_file_as_nfc(tmp_path: Path) -> None:
    (tmp_path / "greet").mkdir()
    (tmp_path / "greet" / "v2.md").write_text("café prompt", encoding="utf-8")
    prompt = load_prompt(("greet", 2), tmp_path)
    assert prompt.text == "café prompt"
    assert prompt.ref.label == "greet/v2"


def test_the_prompt_hash_changes_with_the_text(tmp_path: Path) -> None:
    (tmp_path / "greet").mkdir()
    (tmp_path / "greet" / "v1.md").write_text("one", encoding="utf-8")
    (tmp_path / "greet" / "v2.md").write_text("two", encoding="utf-8")
    assert load_prompt(("greet", 1), tmp_path).sha != load_prompt(("greet", 2), tmp_path).sha


@pytest.mark.parametrize("ref", [("greet", 9), ("../greet", 1), ("greet", 0), ("Greet", 1)])
def test_a_missing_or_malformed_prompt_is_refused(tmp_path: Path, ref: tuple[str, int]) -> None:
    (tmp_path / "greet").mkdir()
    (tmp_path / "greet" / "v1.md").write_text("one", encoding="utf-8")
    with pytest.raises(GatewayError):
        load_prompt(ref, tmp_path)


def test_claude_cost_is_input_and_output_at_config_prices() -> None:
    usd, complete = claude_cost(HAIKU, input_tokens=1000, output_tokens=200)
    assert usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)
    assert complete


def test_cache_reads_are_priced_when_config_has_a_price() -> None:
    usd, complete = claude_cost(SONNET, input_tokens=0, output_tokens=0, cache_read_tokens=1000)
    assert usd == pytest.approx(1000 * 0.10 / 1_000_000)
    assert complete


def test_a_token_type_without_a_price_marks_the_cost_incomplete() -> None:
    assert not claude_cost(HAIKU, input_tokens=1, output_tokens=1, cache_read_tokens=5)[1]
    assert not claude_cost(SONNET, input_tokens=1, output_tokens=1, cache_write_tokens=5)[1]


def test_the_real_config_prices_every_token_type_of_every_claude_model() -> None:
    for model in model_book().claude.values():
        assert model.usd_cache_read is not None and model.usd_cache_write is not None
    assert model_book().batch_discount == 0.5
    for role in model_book().roles.values():
        assert role.effort is not None, f"role {role.name} leaves effort to an API default"


def test_cache_writes_are_priced_and_a_long_haiku_prompt_pays_the_long_prices() -> None:
    haiku = model_book().claude["haiku"]
    usd, complete = claude_cost(haiku, input_tokens=0, output_tokens=0, cache_write_tokens=1000)
    assert complete and usd == pytest.approx(1000 * 0.125 / 1_000_000)
    short, _ = claude_cost(haiku, input_tokens=100_000, output_tokens=10)
    long, _ = claude_cost(haiku, input_tokens=100_001, output_tokens=10)
    assert short == pytest.approx((100_000 * 0.10 + 10 * 0.50) / 1_000_000)
    assert long == pytest.approx((100_001 * 0.50 + 10 * 2.50) / 1_000_000)
    # cache reads count toward the long threshold too
    over, _ = claude_cost(haiku, input_tokens=60_000, output_tokens=0, cache_read_tokens=50_000)
    assert over == pytest.approx((60_000 * 0.50 + 50_000 * 0.05) / 1_000_000)


def test_the_batch_discount_halves_every_token_type_cache_included() -> None:
    # The pricing page: the cache multipliers stack with the Batch API discount (#121).
    sonnet = model_book().claude["sonnet"]
    usd, _ = claude_cost(
        sonnet,
        input_tokens=1000,
        output_tokens=100,
        cache_read_tokens=1000,
        cache_write_tokens=500,
        discount=0.5,
    )
    full = 1000 * 2.0 + 100 * 10.0 + 1000 * 0.10 + 500 * 2.50
    assert usd == pytest.approx(full * 0.5 / 1_000_000)


def test_the_worst_case_is_never_below_the_real_cost() -> None:
    real, _ = claude_cost(HAIKU, input_tokens=300, output_tokens=150)
    assert claude_worst_case(HAIKU, prompt_chars=900, max_tokens=150) >= real


def test_embedding_cost_is_tokens_at_the_input_price() -> None:
    model = EmbeddingModel(id="e", usd_in=0.20, max_input_tokens=8192, full_dim=3072)
    assert embedding_cost(model, input_tokens=5000) == pytest.approx(5000 * 0.20 / 1_000_000)
