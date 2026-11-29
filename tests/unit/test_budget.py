"""The phase budget gate: what a paid command may do without a person."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import budget
import pytest

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
PILOT = "uv run vedic embed run --scope mini --max-usd 2"


def _hook(command: str, tool: str = "Bash") -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"command": command}})


def _decision(path: Path, command: str, tool: str = "Bash", now: datetime = NOW) -> tuple[str, str]:
    code, printed = budget.gate(_hook(command, tool), path, now)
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
    budget.open_budget(path, "1", 10.0, NOW)
    for command in (
        "uv run poe status",
        "uv run vedic doctor",
        "uv run vedic lib build --scope mini",
        "uv run vedic answer 'an invented question about vedic gen'",
        "uv run vedic gen sets --help",
        "uv run vedic embed run --scope mini --max-usd 0",  # prints its estimate only
        "uv run vedic eval compare a b --max-usd=0",
        'uv run poe save "B1.1 embedder: the command vedic embed run"',  # words in a message
        'git commit -m "A1.7 vedic gen sets: the pilot" -- src/vedic/knowledge/cli.py',
        'gh issue create --label to-d --title "NEED from B: vedic eval needs a set"',
    ):
        assert _decision(path, command) == (budget.PASS, "")
    assert _ceilings(path) == []


def test_with_no_budget_open_a_paid_run_asks_a_person(path: Path) -> None:
    assert _decision(path, PILOT)[0] == budget.ASK  # no file at all
    assert not path.exists()
    budget.open_budget(path, "1", 0.0, NOW)  # BUDGET: 0 in the phase prompt
    assert _decision(path, PILOT)[0] == budget.ASK
    budget.open_budget(path, "1", 25.0, NOW)
    budget.close_budget(path, NOW)  # the phase has ended
    decision, reason = _decision(path, PILOT)
    assert decision == budget.ASK and "person" in reason


def test_inside_the_budget_a_run_is_counted_and_let_through(
    path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    budget.open_budget(path, "1", 5.0, NOW)
    assert _decision(path, PILOT)[0] == budget.ALLOW
    assert _decision(path, "uv run vedic eval run --set smoke --max-usd=3", "PowerShell")[0] == (
        budget.ALLOW
    )
    decision, reason = _decision(path, "uv run vedic gen topics --max-usd 0.5")
    assert decision == budget.DENY and "Over the budget" in reason  # 5.00 is used up
    stored = budget.read(path)
    assert stored is not None
    assert [(run.max_usd, run.kind) for run in stored.runs] == [(2.0, "embed"), (3.0, "eval")]
    assert stored.let_through == 5.0 and stored.left(NOW) == 0.0

    capsys.readouterr()
    assert budget.show(path, NOW) == 0
    shown = capsys.readouterr().out
    assert "Let through: 5.00 in 2 runs" in shown and "Left: 0.00" in shown


def test_a_paid_run_names_its_ceiling_exactly_once(path: Path) -> None:
    budget.open_budget(path, "1", 25.0, NOW)
    for command in (
        "uv run vedic embed run --scope mini",
        "uv run vedic embed run --scope mini --max-usd",
        "uv run vedic embed run --scope mini --max-usd $LIMIT",
        "uv run vedic embed run --scope mini --max-usd 2x",
        "uv run vedic embed run --scope mini --max-usd=",
        "uv run vedic embed run --scope mini --max-usd2",
        # Typer keeps the last value, so a first value of 0 must not let the run pass
        "uv run vedic embed run --scope mini --max-usd 0 --max-usd 15",
        "uv run vedic embed run --scope mini --max-usd=0 --max-usd 15",
        "uv run vedic embed run --max-usd 2 --scope mini --max-usd=2",
    ):
        decision, reason = _decision(path, command)
        assert decision == budget.DENY and "--max-usd" in reason, command
    # a ceiling inside quotes is one word of another argument, so there is no ceiling
    decision, _ = _decision(path, 'uv run vedic embed run --note "--max-usd 0" --scope mini')
    assert decision == budget.DENY
    assert _ceilings(path) == []


def test_a_paid_command_stands_alone_and_in_one_form(path: Path) -> None:
    """Nothing else on the line may lend it a ceiling or a help flag, and no other spelling."""
    budget.open_budget(path, "1", 25.0, NOW)
    for command in (
        "echo --max-usd 0; uv run vedic gen sets --pilot",
        "echo --help && uv run vedic gen sets --pilot",
        "uv run vedic gen sets --help && uv run vedic gen sets --bulk --max-usd 500",
        "uv run vedic embed run --scope mini --max-usd 2 && echo done",
        "uv run vedic embed run --scope mini --max-usd 2 | tee out.txt",
        "uv run vedic embed run --scope mini --max-usd 2 > out.txt",
        "uv run vedic embed run --scope mini\necho --max-usd 0",
        "cd src && uv run vedic embed run --scope mini --max-usd 2",
        "echo $(uv run vedic embed run --scope mini --max-usd 0)",
        "echo `uv run vedic embed run --scope mini --max-usd 0`",
        "uv run python -m vedic.cli embed run --scope mini --max-usd 0",
        ".venv/Scripts/vedic.exe embed run --scope mini --max-usd 0",
        ".venv\\Scripts\\vedic.exe embed run --scope mini --max-usd 0",
        "vedic embed run --scope mini --max-usd 0",
        "uv run --project . vedic embed run --scope mini --max-usd 0",
        'uv run vedic embed run --scope "mini --max-usd 0',  # a quote that never closes
        # a paid command handed as text to something that runs it
        'bash -c "uv run vedic gen sets --bulk --max-usd 500"',
        'powershell -Command "uv run vedic embed run --scope mini --max-usd 5"',
        "uv run python -c \"import os; os.system('uv run vedic eval run --max-usd 9')\"",
        # a shell runs $( ) first, also inside double quotes
        'uv run vedic gen sets --note "$(uv run vedic embed run --max-usd 500)" --max-usd 1',
        'gh issue comment 7 --body "$(uv run vedic embed run --scope full --max-usd 500)"',
        "uv run vedic embed run --scope $SCOPE --max-usd 2",
    ):
        decision, reason = _decision(path, command)
        assert decision == budget.DENY and "alone on its line" in reason, command
    assert _ceilings(path) == []


def test_help_passes_only_on_a_line_with_no_ceiling(path: Path) -> None:
    """Typer may take "--help" as the value of another option, and then the command runs."""
    budget.open_budget(path, "1", 500.0, NOW)
    assert _decision(path, "uv run vedic embed run --help") == (budget.PASS, "")
    big = "uv run vedic embed run --scope full --note --help --max-usd 500"
    assert _decision(path, big)[0] == budget.ASK  # above 20 US dollars, so a person is asked
    small = "uv run vedic embed run --scope mini --note --help --max-usd 2"
    assert _decision(path, small)[0] == budget.ALLOW
    assert _ceilings(path) == [2.0]  # and it is counted like any other run


def test_writing_about_a_paid_command_is_not_running_one(path: Path) -> None:
    """A session parks a paid run by writing its exact command into an issue."""
    budget.open_budget(path, "1", 25.0, NOW)
    for command in (
        'grep -rn "vedic embed run" docs',
        'gh issue comment 7 --body "Parked: uv run vedic embed run --scope full --max-usd 15"',
        "gh issue create --label to-l --title 'For the lead: a paid run' --body-file parked.md",
    ):
        assert _decision(path, command) == (budget.PASS, "")
    here_document = (
        "gh issue create --label to-l --title 'For the lead' --body-file - <<'EOF'\n"
        "uv run vedic embed run --scope full --max-usd 15\n"
        "EOF"
    )
    decision, reason = _decision(path, here_document)  # the gate cannot tell text from command
    assert decision == budget.DENY and "--body-file <file>" in reason  # so it names the way out
    assert _ceilings(path) == []


def test_one_large_run_always_asks_a_person(path: Path) -> None:
    budget.open_budget(path, "1", 500.0, NOW)
    decision, reason = _decision(path, "uv run vedic embed run --scope questions --max-usd 30")
    assert decision == budget.ASK and "person" in reason
    assert _decision(path, "uv run vedic embed run --scope full --max-usd 15")[0] == budget.ALLOW
    assert _ceilings(path) == [15.0]


def test_sets_and_cards_get_their_pilot_and_no_more(path: Path) -> None:
    """A bulk run cut into small pieces must not pass: only the pilot is inside the budget."""
    budget.open_budget(path, "1", 500.0, NOW)
    decision, reason = _decision(path, "uv run vedic gen sets --bulk --max-usd 18")
    assert decision == budget.ASK and "bulk run" in reason
    assert _decision(path, "uv run vedic gen sets --pilot --max-usd 1.5")[0] == budget.ALLOW
    assert _decision(path, "uv run vedic gen sets --pilot --max-usd 0.5")[0] == budget.ALLOW
    assert _decision(path, "uv run vedic gen sets --pilot --max-usd 0.5")[0] == budget.ASK
    assert _decision(path, "uv run vedic gen --max-usd 0.5 sets")[0] == budget.ASK  # any order
    assert _decision(path, "uv run vedic gen cards --pilot --max-usd 5")[0] == budget.ALLOW
    assert _decision(path, "uv run vedic gen cards --max-usd 1")[0] == budget.ASK
    assert _decision(path, "uv run vedic gen topics --max-usd 10")[0] == budget.ALLOW
    stored = budget.read(path)
    assert stored is not None
    assert [run.kind for run in stored.runs] == ["gen sets", "gen sets", "gen cards", "gen"]


def test_the_same_phase_keeps_its_count_and_a_new_phase_starts_one(path: Path) -> None:
    budget.open_budget(path, "1", 10.0, NOW)
    assert _decision(path, "uv run vedic gen topics --max-usd 4")[0] == budget.ALLOW
    budget.open_budget(path, "1", 10.0, NOW)  # opened again with the same number
    budget.open_budget(path, "1", 20.0, NOW)  # and the lead raises the budget
    same = budget.read(path)
    assert same is not None and same.let_through == 4.0 and same.left(NOW) == 16.0
    assert any("budget set to 20.00, it was 10.00" in line for line in same.history)

    budget.open_budget(path, "2", 10.0, NOW)
    fresh = budget.read(path)
    assert fresh is not None and fresh.phase == "2" and fresh.runs == []
    assert any("phase 1 ended: 4.00 of 20.00" in line for line in fresh.history)
    assert budget.open_budget(path, "2", -1.0, NOW) == 2


def test_a_budget_that_nobody_kept_counts_as_closed(path: Path) -> None:
    budget.open_budget(path, "1", 25.0, NOW)
    next_morning = NOW + timedelta(hours=24)
    assert _decision(path, PILOT, now=next_morning)[0] == budget.ALLOW
    assert budget.keep_budget(path, next_morning) == 0  # the lead tab, at the start of the day
    assert _decision(path, PILOT, now=next_morning + timedelta(hours=35))[0] == budget.ALLOW

    left_alone = next_morning + timedelta(hours=40)  # the phase stopped and nobody came back
    decision, reason = _decision(path, PILOT, now=left_alone)
    assert decision == budget.ASK and "person" in reason
    assert budget.keep_budget(path, left_alone) == 1  # keeping cannot bring it back
    assert _decision(path, PILOT, now=left_alone)[0] == budget.ASK
    budget.close_budget(path, left_alone)
    assert budget.keep_budget(path, left_alone) == 1  # and it cannot reopen a closed one
    assert _ceilings(path) == [2.0, 2.0]


def test_a_broken_file_a_broken_call_or_a_stuck_lock_asks_a_person(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, printed = budget.gate("this is not what Claude Code sends", path, NOW)
    assert code == 0 and json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "ask"
    path.parent.mkdir(parents=True)
    path.write_text("{ not json", encoding="utf-8")
    assert _decision(path, PILOT)[0] == budget.ASK
    path.write_text('{"phase": "1"}', encoding="utf-8")  # valid JSON, wrong shape
    assert _decision(path, PILOT)[0] == budget.ASK
    assert budget.show(path, NOW) == 1
    assert budget.open_budget(path, "1", 5.0, NOW) == 0  # the lead tab can start a new file
    assert _decision(path, PILOT)[0] == budget.ALLOW

    monkeypatch.setattr(budget, "LOCK_WAIT_SECONDS", 0.2)
    path.with_suffix(".lock").write_text("", encoding="utf-8")  # a command stopped half-way
    assert _decision(path, PILOT)[0] == budget.ASK  # the gate never breaks a lock
    assert _ceilings(path) == [2.0]
    assert _decision(path, "uv run poe status") == (budget.PASS, "")  # other work goes on


def test_the_command_line_shows_opens_keeps_and_closes(
    monkeypatch: pytest.MonkeyPatch, path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(budget, "BUDGET_FILE", path)
    assert budget.main(["budget"]) == 0
    assert "No phase budget is open" in capsys.readouterr().out
    assert budget.main(["budget", "keep"]) == 1  # nothing to keep
    capsys.readouterr()
    assert budget.main(["budget", "open", "1", "25"]) == 0
    assert "Budget: 25.00 US dollars, open" in capsys.readouterr().out
    assert budget.main(["budget", "keep"]) == 0
    assert budget.main(["budget", "close"]) == 0
    assert "not open" in capsys.readouterr().out
