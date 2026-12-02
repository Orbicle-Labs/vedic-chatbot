from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.cli import app as cli
from vedic.llm import ledger
from vedic.llm.config import model_book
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


def test_spend_shows_what_the_cap_holds_beyond_the_spend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap refuses a call when the spend, the holds and the batches together pass it. An
    operator who sees only the spend cannot tell why a call was refused under the cap."""
    import json

    from vedic.llm import holds

    path = tmp_path / "llm_calls.jsonl"
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    monkeypatch.setenv("VEDIC_LLM_JOBS", str(jobs))
    today = ledger.now_utc().date().isoformat()
    ledger.append(_record(today, "anthropic", 1.5), path)
    quiet = CliRunner().invoke(cli, ["ops", "spend"])
    assert quiet.exit_code == 0 and "Held for" not in quiet.output  # nothing held: as before

    kept = holds.take("timed-out:1", 0.25, cap=100.0)
    assert isinstance(kept, holds.Hold)
    holds.keep(kept, "ReadTimeout")
    job = {"job_id": "j1", "mode": "live", "status": "submitted", "worst_usd": 4.0, "keys": []}
    (jobs / "j1.json").write_text(json.dumps(job), encoding="utf-8")
    result = CliRunner().invoke(cli, ["ops", "spend"])
    assert result.exit_code == 0, result.output
    assert "Total $1.500000" in result.output
    assert "Held for 1 attempt(s) in flight or of unknown charge: $0.250000" in result.output
    assert "Held for batches not yet fetched: $4.000000." in result.output
    cap = model_book().daily_cap_usd
    assert f"The cap counts $5.750000; room left ${cap - 5.75:.6f}." in result.output


def test_only_a_person_who_types_yes_gives_a_hold_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead, 2 Dec: a command lists the day's holds and lets a person give one back. It
    loosens the money guard, so it asks for a typed yes and refuses where nobody can type."""
    from vedic.llm import holds
    from vedic.ops import cli as ops_cli

    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(tmp_path / "llm_calls.jsonl"))
    today = ledger.now_utc().date().isoformat()
    assert "No open hold." in CliRunner().invoke(cli, ["ops", "holds"]).output
    kept = holds.take("timed-out:1", 0.25, cap=100.0, role="write_deep")
    assert isinstance(kept, holds.Hold)
    holds.keep(kept, "ReadTimeout")

    listed = CliRunner().invoke(cli, ["ops", "holds"])
    assert listed.exit_code == 0, listed.output
    assert "timed-out:1" in listed.output and "write_deep" in listed.output
    assert "kept (ReadTimeout)" in listed.output and "Held in all: $0.250000" in listed.output

    nobody = CliRunner().invoke(cli, ["ops", "holds", "--release", "timed-out:1"])
    assert nobody.exit_code == 2 and "only by a person" in nobody.output
    assert holds.held_on(today) == 0.25  # nothing changed

    monkeypatch.setattr(ops_cli, "_can_type", lambda: True)
    wrong = CliRunner().invoke(cli, ["ops", "holds", "--release", "no-such:1"])
    assert wrong.exit_code == 2 and "no open hold no-such:1" in wrong.output
    for typed in ("\n", "no\n"):
        said = CliRunner().invoke(cli, ["ops", "holds", "--release", "timed-out:1"], input=typed)
        assert said.exit_code == 1 and "Nothing was changed." in said.output
    assert holds.held_on(today) == 0.25
    yes = CliRunner().invoke(cli, ["ops", "holds", "--release", "timed-out:1"], input="yes\n")
    assert yes.exit_code == 0, yes.output
    assert "Given back: $0.250000" in yes.output and holds.held_on(today) == 0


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
