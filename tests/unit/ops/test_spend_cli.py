from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.cli import app as cli
from vedic.llm import ledger
from vedic.llm.ledger import CallRecord


def _record(day: str, provider: str, cost: float) -> CallRecord:
    return CallRecord(
        ts=f"{day}T09:00:00.000+00:00",
        day=day,
        call_id=f"{provider}-{cost}",
        attempt=1,
        provider=provider,  # type: ignore[arg-type]
        model="m",
        status="ok",
        cost_usd=cost,
    )


def test_batch_usage_reports_how_much_of_the_prompt_came_from_the_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vedic.llm import batch
    from vedic.llm.batch import ItemUsage

    async def usage(batch_id: str) -> list[ItemUsage]:
        return [
            ItemUsage(
                key="k1",
                status="succeeded",
                input_tokens=100,
                output_tokens=50,
                cache_write_tokens=900,
                stop_reason="end_turn",
            ),
            ItemUsage(
                key="k2",
                status="succeeded",
                input_tokens=100,
                output_tokens=70,
                cache_read_tokens=900,
                stop_reason="end_turn",
            ),
            ItemUsage(key="k3", status="errored"),
        ]

    monkeypatch.setattr(batch, "batch_usage", usage)
    result = CliRunner().invoke(cli, ["ops", "batch-usage", "--batch", "msgbatch_invented"])
    assert result.exit_code == 0, result.output
    assert "3 items, 2 succeeded" in result.output
    assert "Cache: 1 of 2 replies read from it" in result.output
    assert "read 900, written 900, uncached 200 (45% read)" in result.output


def test_spend_shows_one_days_total_by_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    ledger.append(_record("2026-11-29", "anthropic", 0.001), path)
    ledger.append(_record("2026-11-29", "google", 0.0002), path)
    ledger.append(_record("2026-11-28", "anthropic", 9.0), path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{broken\n")

    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-11-29"])

    assert result.exit_code == 0, result.output
    assert "Attempts: 2" in result.output
    assert "$0.001000" in result.output
    assert "$0.000200" in result.output
    assert "Total $0.001200" in result.output
    assert "Skipped 1 broken line" in result.output


def test_a_failed_attempt_with_no_usage_is_named_apart_from_a_missing_price(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    failed = _record("2026-11-29", "anthropic", 0.0).model_copy(
        update={"status": "error", "cost_complete": False, "call_id": "failed"}
    )
    ledger.append(failed, path)
    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-11-29"])
    assert "Cost unknown for 1 failed attempt(s)" in result.output
    assert "price is missing" not in result.output
    unpriced = _record("2026-11-29", "anthropic", 0.0).model_copy(
        update={"cost_complete": False, "call_id": "unpriced", "model": "a-new-model"}
    )
    ledger.append(unpriced, path)
    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-11-29"])
    assert "a price is missing in config/models.yaml for a-new-model" in result.output
