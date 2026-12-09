"""The call log counted after a load test (D-d, 9 Dec): a provider's limits against the
hardware. Invented records only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.llm import ledger
from vedic.llm.ledger import CallRecord
from vedic.ops import calls as counting
from vedic.ops.cli import app


def record(
    call: str, attempt: int, status: str, *, at: str = "2026-12-09T15:00:00+00:00", **more: Any
) -> CallRecord:
    return CallRecord.model_validate(
        {
            "ts": at,
            "day": at[:10],
            "call_id": call,
            "attempt": attempt,
            "provider": "anthropic",
            "model": "invented-model",
            "role": more.pop("role", "write_normal"),
            "status": status,
            **more,
        }
    )


RECORDS = [
    record("c1", 1, "rate_limit", error="RateLimitError 429", tag="rid-1"),
    record("c1", 2, "ok", cost_usd=0.02, duration_ms=3000, tag="rid-1"),
    record("c2", 1, "overloaded", error="OverloadedError 529", tag="rid-2"),
    record("c2", 2, "overloaded", error="OverloadedError 529", tag="rid-2"),
    record("c2", 3, "overloaded", error="OverloadedError 529", tag="rid-2"),
    record("c3", 1, "ok", cost_usd=0.01, duration_ms=1000, role="understand", tag="rid-2"),
    record("c4", 1, "ok", cost_usd=0.5, at="2026-12-09T09:00:00+00:00", tag="other"),
]


def test_a_count_tells_retries_and_failed_calls_from_the_attempts() -> None:
    body = counting.count(RECORDS[:6])
    assert body["attempts"] == 6 and body["calls"] == 3
    assert body["statuses"] == {"ok": 2, "overloaded": 3, "rate_limit": 1}
    assert body["asked_again"] == 2  # c1 and c2 needed more than one attempt
    assert body["failed_calls"] == {"overloaded": 1}  # c2's last attempt still failed
    assert body["errors"] == {"OverloadedError 529": 3, "RateLimitError 429": 1}
    assert body["by_role"]["anthropic/write_normal"] == {"ok": 1, "overloaded": 3, "rate_limit": 1}
    assert body["seconds_ok"]["anthropic/understand"] == {"p50": 1.0, "p95": 1.0, "n": 1}
    assert body["questions"] == 2 and body["question_usd"]["max"] == 0.02


def test_a_window_and_a_file_of_request_ids_choose_the_attempts() -> None:
    since = counting.when("2026-12-09T14:00")  # no zone: UTC, as the call log
    assert len(counting.chosen(RECORDS, since=since)) == 6
    assert len(counting.chosen(RECORDS, until=since)) == 1
    assert [r.call_id for r in counting.chosen(RECORDS, tags={"rid-1"})] == ["c1", "c1"]


def test_the_command_counts_the_log_by_the_request_ids_of_a_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "calls.jsonl"
    log.write_text("".join(r.model_dump_json() + "\n" for r in RECORDS), encoding="utf-8")
    monkeypatch.setattr(ledger, "ledger_path", lambda: log)
    ids = tmp_path / "request_ids.txt"
    ids.write_text("rid-1\nrid-2\nrid-9\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["calls", "--tags", str(ids), "--json"])
    assert result.exit_code == 0, result.output
    body = json.loads(result.output)
    assert body["attempts"] == 6 and body["questions"] == 2
    result = CliRunner().invoke(app, ["calls", "--tags", str(ids)])
    assert "Request IDs given: 3; with calls: 2" in result.output
    assert "failed calls {'overloaded': 1}" in result.output
    result = CliRunner().invoke(app, ["calls", "--since", "not a time"])
    assert result.exit_code == 2 and "Refused" in result.output
