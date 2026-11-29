"""The phase budget: what the paid runs of a phase may cost on this laptop.

The lead writes BUDGET into the phase prompt, and the laptop's lead tab opens that budget
here. A Claude Code hook then calls `gate` before every command under `vedic gen`,
`vedic embed` and `vedic eval`, in every tab and in every permission mode:

    no budget is open              Claude Code asks a person, as it did before phase mode
    the command has no --max-usd   refused: every command in the three groups names its ceiling
    --max-usd 0                    passes: the command prints its estimate and cannot spend
    one run above 20 dollars       Claude Code asks a person: the bulk runs wait for the lead
    it does not fit the budget     refused: the session parks the run
    it fits                        counted here, and it runs with no prompt

    uv run poe budget                  what is open, what was let through, what is left
    uv run poe budget open 1 25        the lead tab, at the start of phase 1: 25 US dollars
    uv run poe budget close            the lead tab, at the end of the phase

The count holds ceilings and not real costs, so it can only err on the careful side. The
file lives in ../vedic-local/work/ops, outside Git. The gateway's daily cap is still the
hard stop for money. This gate guards against a mistake, not against a session that
rewrites the file: every change is kept in the file's history for the phase report.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BUDGET_FILE = ROOT.parent / "vedic-local" / "work" / "ops" / "phase_budget.json"
ASK_ABOVE_USD = 20.0  # one run above this always asks a person
LOCK_SECONDS = 5.0

PAID = re.compile(r"\bvedic(?:\.exe|\.cli)?\s+(?:gen|embed|eval)\b")
CEILING = re.compile(r"--max-usd(?:=|\s+)[\"']?(\d+(?:\.\d+)?)(?![\w.])")
HELP = re.compile(r"(?:^|\s)(?:--help|-h)(?:\s|$)")

PASS, ALLOW, ASK, DENY = "pass", "allow", "ask", "deny"
PARK = "In a phase, do not wait here and do not try another form: park the run."


@dataclass
class Run:
    at: str
    max_usd: float
    command: str


@dataclass
class Budget:
    phase: str
    budget_usd: float
    is_open: bool = True
    runs: list[Run] = field(default_factory=list)
    history: list[str] = field(default_factory=list)

    @property
    def let_through(self) -> float:
        return sum(run.max_usd for run in self.runs)

    @property
    def left(self) -> float:
        return max(0.0, self.budget_usd - self.let_through) if self.is_open else 0.0


def now_text() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def read(path: Path) -> Budget | None:
    """The budget file, or None when there is none. A broken file raises ValueError."""
    if not path.exists():
        return None
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    try:
        runs = [Run(str(r["at"]), float(r["max_usd"]), str(r["command"])) for r in raw["runs"]]
        return Budget(
            phase=str(raw["phase"]),
            budget_usd=float(raw["budget_usd"]),
            is_open=bool(raw["is_open"]),
            runs=runs,
            history=[str(line) for line in raw["history"]],
        )
    except (KeyError, TypeError) as error:
        raise ValueError(f"the budget file has the wrong shape: {error}") from error


def write(path: Path, budget: Budget) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(asdict(budget), indent=2) + "\n", encoding="utf-8")
    os.replace(draft, path)


class Locked:
    """Two tabs may reach the gate in the same second. One of them waits a moment."""

    def __init__(self, path: Path) -> None:
        self.lock = path.with_suffix(".lock")

    def __enter__(self) -> Locked:
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                if time.monotonic() > deadline:  # a lock left behind by a stopped command
                    self.lock.unlink(missing_ok=True)
                time.sleep(0.05)

    def __exit__(self, *_: object) -> None:
        self.lock.unlink(missing_ok=True)


# ----------------------------------------------------------------------------- the gate


def decide(command: str, budget: Budget | None) -> tuple[str, str, float]:
    """(pass, allow, ask or deny; the reason; the ceiling to count) for one shell command."""
    paid = PAID.findall(command)
    if not paid or HELP.search(command):
        return PASS, "", 0.0
    if len(paid) > 1:
        return DENY, "Run one paid command in one call, so that each is counted. " + PARK, 0.0
    found = CEILING.search(command)
    if found is None:
        why = (
            "Every command under vedic gen, vedic embed and vedic eval names its ceiling: "
            "add --max-usd <its cost estimate in US dollars>. With --max-usd 0 it only "
            "prints its estimate."
        )
        return DENY, why, 0.0
    ceiling = float(found.group(1))
    if ceiling == 0:
        return PASS, "", 0.0
    if budget is None or not budget.is_open or budget.budget_usd <= 0:
        why = "No phase budget is open on this laptop, so a paid run needs a person's yes. "
        return ASK, why + PARK, 0.0
    if ceiling > ASK_ABOVE_USD:
        why = f"One run above {ASK_ABOVE_USD:.0f} US dollars needs a person's yes. "
        return ASK, why + PARK, 0.0
    if budget.let_through + ceiling > budget.budget_usd + 1e-9:
        why = (
            f"Over the budget of phase {budget.phase}: {budget.let_through:.2f} of "
            f"{budget.budget_usd:.2f} US dollars is let through, and this run asks for "
            f"{ceiling:.2f}. "
        )
        return DENY, why + PARK, 0.0
    left = budget.budget_usd - budget.let_through - ceiling
    why = f"Inside the budget of phase {budget.phase}: {ceiling:.2f} counted, {left:.2f} left."
    return ALLOW, why, ceiling


def answer(decision: str, reason: str) -> str:
    """What Claude Code reads from a PreToolUse hook."""
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        }
    )


def gate(hook_input: str, path: Path = BUDGET_FILE) -> tuple[int, str]:
    """(exit code, text for Claude Code). An empty text leaves the command to the usual rules."""
    try:
        command = str(json.loads(hook_input)["tool_input"]["command"])
    except (ValueError, KeyError, TypeError):
        return 0, answer(ASK, "The budget gate could not read this command. " + PARK)
    if not PAID.search(command):
        return 0, ""
    with Locked(path):
        try:
            budget = read(path)
        except ValueError:
            return 0, answer(ASK, "The budget file cannot be read. Tell the lead. " + PARK)
        decision, reason, ceiling = decide(command, budget)
        if decision == ALLOW and budget is not None:
            budget.runs.append(Run(now_text(), ceiling, " ".join(command.split())[:200]))
            write(path, budget)
    return 0, "" if decision == PASS else answer(decision, reason)


# ----------------------------------------------------------------------------- the lead tab


def open_budget(path: Path, phase: str, usd: float) -> int:
    if usd < 0:
        print("A budget cannot be below 0.")
        return 2
    with Locked(path):
        try:
            old = read(path)
        except ValueError:
            old = None
            print("The old budget file could not be read. A new one is started.")
        if old is not None and old.phase == phase:
            budget = old
            if not old.is_open or old.budget_usd != usd:
                budget.history.append(
                    f"{now_text()} phase {phase}: budget set to {usd:.2f}, "
                    f"it was {old.budget_usd:.2f} and {'open' if old.is_open else 'closed'}"
                )
            budget.budget_usd, budget.is_open = usd, True
        else:
            history = list(old.history) if old is not None else []
            if old is not None:
                history.append(
                    f"{now_text()} phase {old.phase} ended: {old.let_through:.2f} of "
                    f"{old.budget_usd:.2f} let through in {len(old.runs)} runs"
                )
            history.append(f"{now_text()} phase {phase}: budget opened at {usd:.2f}")
            budget = Budget(phase=phase, budget_usd=usd, history=history)
        write(path, budget)
    return show(path)


def close_budget(path: Path) -> int:
    with Locked(path):
        try:
            budget = read(path)
        except ValueError:
            budget = None
        if budget is None:
            print("No budget file. Nothing to close.")
            return 0
        if budget.is_open:
            budget.is_open = False
            budget.history.append(
                f"{now_text()} phase {budget.phase}: budget closed, "
                f"{budget.let_through:.2f} of {budget.budget_usd:.2f} let through"
            )
            write(path, budget)
    return show(path)


def show(path: Path) -> int:
    try:
        budget = read(path)
    except ValueError as error:
        print(f"The budget file cannot be read ({error}). Every paid run asks a person.")
        return 1
    if budget is None:
        print("No phase budget is open on this laptop. Every paid run asks a person.")
        return 0
    state = "open" if budget.is_open and budget.budget_usd > 0 else "not open"
    print(f"Phase {budget.phase}    Budget: {budget.budget_usd:.2f} US dollars, {state}")
    count = len(budget.runs)
    runs = "1 run" if count == 1 else f"{count} runs"
    print(f"Let through: {budget.let_through:.2f} in {runs}    Left: {budget.left:.2f}")
    if state != "open":
        print("Every paid run asks a person.")
    for run in budget.runs:
        print(f"  {run.at}  {run.max_usd:>7.2f}  {run.command}")
    if budget.history:
        print("History")
        for line in budget.history:
            print(f"  {line}")
    print("These are ceilings. Real costs: uv run vedic ops spend")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles are not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="budget", description="The phase budget of this laptop.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("show", help="what is open, what was let through, what is left")
    open_parser = commands.add_parser("open", help="the lead tab: open the budget of a phase")
    open_parser.add_argument("phase", help="the phase number, as in 1")
    open_parser.add_argument("usd", type=float, help="US dollars for the whole phase")
    commands.add_parser("close", help="the lead tab: close the budget at the end of a phase")
    commands.add_parser("gate", help="called by Claude Code before a paid command")
    args = parser.parse_args(argv[1:])

    if args.command == "gate":
        code, text = gate(sys.stdin.read(), BUDGET_FILE)
        if text:
            print(text)
        return code
    if args.command == "open":
        return open_budget(BUDGET_FILE, str(args.phase), float(args.usd))
    if args.command == "close":
        return close_budget(BUDGET_FILE)
    return show(BUDGET_FILE)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
