"""`vedic ops load-calls`: the numbers page's cost comes from it (X's and Brain's point on #183).
No database here: the loaders stand in."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.cli import app as cli
from vedic.llm import ledger
from vedic.ops import audit


def test_load_calls_loads_the_call_log_and_the_jobs_and_says_how_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[str] = []

    def calls() -> int:
        called.append("calls")
        return 12

    def jobs() -> int:
        called.append("jobs")
        return 2

    monkeypatch.setattr(audit, "load_calls", calls)
    monkeypatch.setattr(audit, "load_jobs", jobs)
    monkeypatch.setattr(ledger, "read", lambda path=None: ([], 1))
    result = CliRunner().invoke(cli, ["ops", "load-calls"])
    assert result.exit_code == 0, result.output
    assert called == ["calls", "jobs"]
    assert "Loaded 12 new call records" in result.output and "ops.spend_daily" in result.output
    assert "Loaded 2 batch job files" in result.output
    assert "Skipped 1 broken line" in result.output


def test_the_night_loads_the_call_log_before_the_report_and_after_the_paid_step() -> None:
    script = Path(__file__).parents[3] / "infra" / "nightly.ps1"
    steps = [
        line.strip()
        for line in script.read_text(encoding="utf-8").splitlines()
        if line.startswith("uv run")
    ]
    nightly = steps.index("uv run vedic eval nightly --max-usd 2.5")
    assert "uv run vedic ops load-calls" in steps[:nightly]
    assert "uv run vedic ops load-calls" in steps[nightly:]
