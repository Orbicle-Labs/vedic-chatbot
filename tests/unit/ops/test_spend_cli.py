from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.cli import app as cli
from vedic.llm import ledger
from vedic.llm.config import model_book
from vedic.llm.ledger import CallRecord

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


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


def test_spend_names_the_calls_that_carry_no_tag_apart_with_their_roles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2 Dec: 375 calls of a test run carried no tag, and the day's records said none was paid.
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    day = "2026-12-02"
    for n, (role, tag) in enumerate(
        [("understand", None), ("understand", None), (None, None), ("write_normal", "cli-q1")]
    ):
        record = _record(day, "google" if role is None else "anthropic", 0.001)
        named = record.model_copy(update={"call_id": f"c{n}", "role": role, "tag": tag})
        ledger.append(named, path)

    result = CliRunner().invoke(cli, ["ops", "spend", "--day", day])

    assert result.exit_code == 0, result.output
    assert "With no tag: 3 attempt(s), $0.003000" in result.output
    assert "understand 2, embedding 1" in result.output
    assert "a test, a script, or a command that does not tag its calls" in result.output


def test_spend_says_nothing_of_tags_when_every_call_carries_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    record = _record("2026-12-02", "anthropic", 0.001).model_copy(update={"tag": "cli-q1"})
    ledger.append(record, path)
    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-12-02"])
    assert result.exit_code == 0 and "With no tag" not in result.output, result.output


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
    monkeypatch.setattr(ledger, "now_utc", lambda: NOW)  # one instant, even across 00:00 UTC
    today = NOW.date().isoformat()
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
    monkeypatch.setattr(ledger, "now_utc", lambda: NOW)  # one instant, even across 00:00 UTC
    today = NOW.date().isoformat()
    assert "No open hold." in CliRunner().invoke(cli, ["ops", "holds"]).output
    kept = holds.take("timed-out:1", 0.25, cap=100.0, role="write_deep")
    assert isinstance(kept, holds.Hold)
    holds.keep(kept, "ReadTimeout")

    listed = CliRunner().invoke(cli, ["ops", "holds"])
    assert listed.exit_code == 0, listed.output
    assert "timed-out:1" in listed.output and "write_deep" in listed.output
    assert "kept (ReadTimeout)" in listed.output and "Held in all: $0.250000" in listed.output

    give_back = ["ops", "holds", "--release", "timed-out:1", "--by", "an invented reader"]
    nobody = CliRunner().invoke(cli, give_back)
    assert nobody.exit_code == 2 and "only by a person" in nobody.output
    assert holds.held_on(today) == 0.25  # nothing changed

    monkeypatch.setattr(ops_cli, "_can_type", lambda: True)
    wrong = CliRunner().invoke(cli, ["ops", "holds", "--release", "no-such:1", "--by", "reader"])
    assert wrong.exit_code == 2 and "no open hold no-such:1" in wrong.output
    # Session D's read of bc85af9: a hand on the money guard names who it was.
    for label in ([], ["--by", " "], ["--by", "x" * 41], ["--by", "a{b}"]):
        unnamed = CliRunner().invoke(
            cli, ["ops", "holds", "--release", "timed-out:1", *label], input="yes\n"
        )
        assert unnamed.exit_code == 2 and "needs --by" in unnamed.output
    for typed in ("\n", "no\n"):
        said = CliRunner().invoke(cli, give_back, input=typed)
        assert said.exit_code == 1 and "Nothing was changed." in said.output
    assert holds.held_on(today) == 0.25 and holds.releases_by_hand() == []
    yes = CliRunner().invoke(cli, give_back, input="yes\n")
    assert yes.exit_code == 0, yes.output
    assert "Given back: $0.250000, by an invented reader" in yes.output
    assert holds.held_on(today) == 0
    [kept_line] = holds.releases_by_hand()
    assert (kept_line["key"], kept_line["by"]) == ("timed-out:1", "an invented reader")
    after = CliRunner().invoke(cli, ["ops", "holds"])
    assert "No open hold." in after.output
    assert "given back by hand: timed-out:1  $0.250000  by an invented reader" in after.output


def test_spend_names_a_stream_counted_at_its_upper_bound_apart_from_an_unknown_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Since 2 Dec a stream that broke or was left early is logged at its prompt and what it
    wrote. It is in the total, so it must not be reported as counting for nothing."""
    path = tmp_path / "llm_calls.jsonl"
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(path))
    left = _record("2026-11-29", "anthropic", 0.004).model_copy(
        update={"status": "error", "cost_complete": False, "call_id": "left-early"}
    )
    ledger.append(left, path)
    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-11-29"])
    assert "Counted at an upper bound for 1 stream(s)" in result.output
    assert "$0.004000 of the total" in result.output
    assert "Cost unknown" not in result.output and "Total $0.004000" in result.output
    timed_out = _record("2026-11-29", "anthropic", 0.0).model_copy(
        update={"status": "timeout", "cost_complete": False, "call_id": "timed-out"}
    )
    ledger.append(timed_out, path)
    result = CliRunner().invoke(cli, ["ops", "spend", "--day", "2026-11-29"])
    assert "Counted at an upper bound for 1 stream(s)" in result.output
    assert "Cost unknown for 1 failed attempt(s)" in result.output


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
