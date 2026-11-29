"""The phase budget gate: what a paid command may do without a person."""

from __future__ import annotations

import json
from pathlib import Path

import budget
import pytest

PILOT = "uv run vedic embed run --scope mini --max-usd 2"


def _hook(command: str, tool: str = "Bash") -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"command": command}})


def _decision(path: Path, command: str, tool: str = "Bash") -> tuple[str, str]:
    code, printed = budget.gate(_hook(command, tool), path)
    assert code == 0  # the gate always answers in words, never by failing
    if not printed:
        return budget.PASS, ""
    out = json.loads(printed)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    return out["permissionDecision"], out["permissionDecisionReason"]


def _ceilings(path: Path) -> list[float]:
    stored = budget.read(path)
    assert stored is not None
    return [run.max_usd for run in stored.runs]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "vedic-local" / "work" / "ops" / "phase_budget.json"


def test_commands_that_cannot_spend_pass_untouched(path: Path) -> None:
    budget.open_budget(path, "1", 10.0)
    for command in (
        "uv run poe status",
        "uv run vedic lib build --scope mini",
        "uv run vedic answer 'an invented question'",
        "uv run vedic gen sets --help",
        "uv run vedic embed run --scope mini --max-usd 0",  # prints its estimate only
        "uv run vedic eval compare a b --max-usd=0",
    ):
        assert _decision(path, command) == (budget.PASS, "")
    assert _ceilings(path) == []


def test_with_no_budget_open_a_paid_run_asks_a_person(path: Path) -> None:
    assert _decision(path, PILOT)[0] == budget.ASK  # no file at all
    assert not path.exists()
    budget.open_budget(path, "1", 0.0)  # BUDGET: 0 in the phase prompt
    assert _decision(path, PILOT)[0] == budget.ASK
    budget.open_budget(path, "1", 25.0)
    budget.close_budget(path)  # the phase has ended
    decision, reason = _decision(path, PILOT)
    assert decision == budget.ASK and "person" in reason


def test_inside_the_budget_a_run_is_counted_and_let_through(
    path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    budget.open_budget(path, "1", 5.0)
    assert _decision(path, PILOT)[0] == budget.ALLOW
    assert _decision(path, "uv run vedic eval run --set smoke --max-usd=3", "PowerShell")[0] == (
        budget.ALLOW
    )
    decision, reason = _decision(path, "uv run vedic gen sets --pilot --max-usd 0.5")
    assert decision == budget.DENY and "Over the budget" in reason  # 5.00 is used up
    stored = budget.read(path)
    assert stored is not None
    assert [run.max_usd for run in stored.runs] == [2.0, 3.0]
    assert stored.let_through == 5.0 and stored.left == 0.0

    capsys.readouterr()
    assert budget.show(path) == 0
    shown = capsys.readouterr().out
    assert "Let through: 5.00 in 2 runs" in shown and "Left: 0.00" in shown


def test_a_paid_run_must_name_its_ceiling(path: Path) -> None:
    budget.open_budget(path, "1", 25.0)
    for command in (
        "uv run vedic embed run --scope mini",
        "uv run vedic embed run --scope mini --max-usd",
        "uv run vedic embed run --scope mini --max-usd $LIMIT",
        "uv run vedic embed run --scope mini --max-usd 2x",
    ):
        decision, reason = _decision(path, command)
        assert decision == budget.DENY and "--max-usd" in reason
    decision, reason = _decision(path, f"{PILOT} && uv run vedic gen sets --max-usd 1")
    assert decision == budget.DENY and "one paid command" in reason
    assert _ceilings(path) == []


def test_one_large_run_always_asks_a_person(path: Path) -> None:
    budget.open_budget(path, "1", 500.0)
    decision, reason = _decision(path, "uv run vedic gen sets --bulk --max-usd 95")
    assert decision == budget.ASK and "person" in reason
    assert _decision(path, "uv run vedic embed run --scope full --max-usd 15")[0] == budget.ALLOW
    assert _ceilings(path) == [15.0]


def test_the_same_phase_keeps_its_count_and_a_new_phase_starts_one(path: Path) -> None:
    budget.open_budget(path, "1", 10.0)
    assert _decision(path, "uv run vedic gen sets --pilot --max-usd 4")[0] == budget.ALLOW
    budget.open_budget(path, "1", 10.0)  # the prompt is pasted again the next morning
    budget.open_budget(path, "1", 20.0)  # and the lead raises the budget
    same = budget.read(path)
    assert same is not None and same.let_through == 4.0 and same.left == 16.0
    assert any("budget set to 20.00, it was 10.00" in line for line in same.history)

    budget.open_budget(path, "2", 10.0)
    fresh = budget.read(path)
    assert fresh is not None and fresh.phase == "2" and fresh.runs == []
    assert any("phase 1 ended: 4.00 of 20.00" in line for line in fresh.history)
    assert budget.open_budget(path, "2", -1.0) == 2


def test_a_broken_file_or_a_broken_call_asks_a_person(path: Path) -> None:
    code, printed = budget.gate("this is not what Claude Code sends", path)
    assert code == 0 and json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "ask"
    path.parent.mkdir(parents=True)
    path.write_text("{ not json", encoding="utf-8")
    assert _decision(path, PILOT)[0] == budget.ASK
    path.write_text('{"phase": "1"}', encoding="utf-8")  # valid JSON, wrong shape
    assert _decision(path, PILOT)[0] == budget.ASK
    assert budget.show(path) == 1
    assert budget.open_budget(path, "1", 5.0) == 0  # the lead tab can start a new file
    assert _decision(path, PILOT)[0] == budget.ALLOW


def test_the_command_line_shows_opens_closes_and_gates(
    monkeypatch: pytest.MonkeyPatch, path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(budget, "BUDGET_FILE", path)
    assert budget.main(["budget"]) == 0
    assert "No phase budget is open" in capsys.readouterr().out
    assert budget.main(["budget", "open", "1", "25"]) == 0
    assert "Budget: 25.00 US dollars, open" in capsys.readouterr().out
    assert budget.main(["budget", "close"]) == 0
    assert "not open" in capsys.readouterr().out
