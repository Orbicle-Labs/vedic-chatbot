"""The phase budget: what the paid runs of a phase may cost on this laptop.

The lead writes BUDGET into the phase prompt. The laptop's lead tab opens that budget here,
and Claude Code asks the lead to confirm it: opening a budget is the one click of a phase.
A Claude Code hook then calls `gate` before every shell command that names `vedic`, in every
tab and in every permission mode. A command under `vedic gen`, `vedic embed` or `vedic eval`:

    is not written as "uv run vedic <group> ..."  refused: one form, alone on its line
    has no --max-usd, or has it twice             refused: it names its ceiling once
    has --max-usd 0                               passes: it prints its estimate, cannot spend
    no budget is open, or it was not kept         Claude Code asks a person
    asks for more than 20 dollars in one run      Claude Code asks a person
    goes past the pilot of sets or of cards       Claude Code asks a person: bulk runs wait
    does not fit into what is left                refused: the session parks the run
    fits                                          counted here, and it runs with no prompt

    uv run poe budget                  what is open, what was let through, what is left
    uv run poe budget open 1 25        the lead tab, phase 1, 25 US dollars. Asks the lead
    uv run poe budget keep             the lead tab, each morning: the budget stays open
    uv run poe budget close            the lead tab, at the end of the phase

The count holds ceilings and not real costs, so it can only err on the careful side. A
budget that nobody kept for 36 hours counts as closed. The file lives in
../vedic-local/work/ops, outside Git, and keeps every change in its history for the phase
report. The gateway's daily cap is still the hard stop for money.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BUDGET_FILE = ROOT.parent / "vedic-local" / "work" / "ops" / "phase_budget.json"

GROUPS = ("gen", "embed", "eval")
ASK_ABOVE_USD = 20.0  # one run above this always asks a person
# What `vedic gen sets` and `vedic gen cards` may cost in one phase without a person: the
# pilots in session A's track file. More than that is a bulk run, and those wait for the lead.
PILOT_TOTALS = {"sets": 2.0, "cards": 5.0}
LIVE_HOURS = 36  # an open budget that the lead tab did not keep for this long counts as closed
LOCK_WAIT_SECONDS = 10.0
LOCK_STALE_SECONDS = 30.0

LOOKS_PAID = re.compile(r"vedic(?:\.exe|\.cli)?[\"'`]?\s+[\"'`]?(?:gen|embed|eval)\b", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")
OPERATOR_CHARS = frozenset("();<>|&")
# Programs that run the text they are given. A paid command must not hide inside one.
RUNS_TEXT: tuple[str, ...] = (
    *("bash", "sh", "zsh", "dash", "cmd", "powershell", "pwsh", "python", "python3"),
    *("py", "node", "eval", "exec", "xargs", "env", "wsl"),
)
# Inside double quotes a shell still runs these first, so a quoted word is not always just text.
RUNS_INSIDE_QUOTES = ("$(", "${", "<(", ">(", "`")

PASS, ALLOW, ASK, DENY = "pass", "allow", "ask", "deny"
PARK = "In a phase, do not wait here and do not try another form: park the run."
FORM = (
    "Write a paid command in one form only, alone on its line: "
    "uv run vedic <gen, embed or eval> ... --max-usd <dollars>. "
)
AS_TEXT = (
    "If this line only writes about a paid command, as in an issue or a note, put the text "
    "into a file and pass the file: --body-file <file> or -F <file>. "
)


@dataclass
class Run:
    at: str
    max_usd: float
    kind: str
    command: str


@dataclass
class Budget:
    phase: str
    budget_usd: float
    kept: str
    is_open: bool = True
    runs: list[Run] = field(default_factory=list)
    history: list[str] = field(default_factory=list)

    @property
    def let_through(self) -> float:
        return sum(run.max_usd for run in self.runs)

    def let_through_for(self, kind: str) -> float:
        return sum(run.max_usd for run in self.runs if run.kind == kind)

    def is_live(self, now: datetime) -> bool:
        """Open, above 0, and kept by the lead tab in the last 36 hours."""
        try:
            kept = datetime.fromisoformat(self.kept)
        except ValueError:
            return False
        fresh = timedelta(0) <= now - kept <= timedelta(hours=LIVE_HOURS)
        return self.is_open and self.budget_usd > 0 and fresh

    def left(self, now: datetime) -> float:
        return max(0.0, self.budget_usd - self.let_through) if self.is_live(now) else 0.0


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


def read(path: Path) -> Budget | None:
    """The budget file, or None when there is none. A broken file raises ValueError."""
    if not path.exists():
        return None
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    try:
        runs = [
            Run(str(r["at"]), float(r["max_usd"]), str(r["kind"]), str(r["command"]))
            for r in raw["runs"]
        ]
        return Budget(
            phase=str(raw["phase"]),
            budget_usd=float(raw["budget_usd"]),
            kept=str(raw["kept"]),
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
    """Two tabs may reach the file in the same second. One waits. Nobody waits for ever.

    The gate never breaks a lock: if one is stuck, every paid run asks a person, which is
    safe. Only the lead tab's own commands break a lock that a stopped command left behind,
    and they tell it by its age alone, so a fresh lock is never taken away.
    """

    def __init__(self, path: Path, breaks_old_lock: bool = False) -> None:
        self.lock = path.with_suffix(".lock")
        self.breaks_old_lock = breaks_old_lock

    def __enter__(self) -> Locked:
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while True:
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError("the budget file is in use")
            try:
                age = time.time() - self.lock.stat().st_mtime
            except OSError:
                age = 0.0  # the holder has just let go
            if self.breaks_old_lock and age > LOCK_STALE_SECONDS:
                self.lock.unlink(missing_ok=True)
            else:
                time.sleep(0.05)

    def __exit__(self, *_: object) -> None:
        self.lock.unlink(missing_ok=True)


# ----------------------------------------------------------------------------- the gate


def paid_command(command: str) -> tuple[str, str, list[str]]:
    """("none", "", []) or ("bad", why, []) or ("paid", its group, its own arguments)."""
    if "vedic" not in command.lower():
        return "none", "", []
    try:
        lexer = shlex.shlex(command.replace("`", " "), posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:  # a quote that never closes
        if LOOKS_PAID.search(command):
            return "bad", "The budget gate cannot read this line. " + FORM, []
        return "none", "", []

    def is_vedic(token: str) -> bool:
        low = token.lower()
        return low == "vedic.cli" or low.endswith(("vedic", "vedic.exe"))

    def runs_text(token: str) -> bool:
        low = token.lower().removesuffix(".exe")
        return low in RUNS_TEXT or low.endswith(tuple(f"/{name}" for name in RUNS_TEXT))

    calls = [
        index
        for index, token in enumerate(tokens[:-1])
        if is_vedic(token) and tokens[index + 1].lower() in GROUPS
    ]
    if not calls:
        # One quoted word may hold a paid command as plain text: a commit message, an issue
        # title. That is fine, unless the line runs that text: by handing it to a shell or a
        # program, or by a substitution that the shell carries out inside the quotes.
        if any(LOOKS_PAID.search(token) for token in tokens) and (
            any(map(runs_text, tokens)) or any(mark in command for mark in RUNS_INSIDE_QUOTES)
        ):
            why = "A paid command must not run inside another shell, program or substitution. "
            return "bad", why + FORM, []
        return "none", "", []
    alone = (
        # no second line, and no "$" at all: a shell would run $(...) even inside quotes
        not any(mark in command for mark in ("\n", "\r", "`", "$"))
        and not any(token and set(token) <= OPERATOR_CHARS for token in tokens)
        and tokens[:3] == ["uv", "run", "vedic"]
        and tokens[3] in GROUPS
    )
    if not alone:
        return "bad", FORM + (AS_TEXT if "<<" in command else ""), []
    return "paid", tokens[3], tokens[4:]


def ceiling_of(args: list[str]) -> tuple[float | None, str]:
    """(the ceiling, "") or (None, why the command is refused)."""
    values: list[str] = []
    for index, arg in enumerate(args):
        if arg == "--max-usd":
            values.append(args[index + 1] if index + 1 < len(args) else "")
        elif arg.startswith("--max-usd"):
            values.append(arg.removeprefix("--max-usd=") if "=" in arg else "")
    if not values:
        why = (
            "Every command under vedic gen, vedic embed and vedic eval names its ceiling: "
            "add --max-usd <its cost estimate in US dollars>. With --max-usd 0 it only "
            "prints its estimate."
        )
        return None, why
    if len(values) > 1:
        return None, "Name the ceiling once: this line has --max-usd more than once. "
    if not NUMBER.fullmatch(values[0]):
        return None, "After --max-usd comes a plain number of US dollars, such as 2 or 0.50. "
    return float(values[0]), ""


def kind_of(group: str, args: list[str]) -> str:
    if group == "gen":
        words = {arg.lower() for arg in args}
        for kind in PILOT_TOTALS:
            if kind in words:
                return f"gen {kind}"
    return group


def decide(command: str, budget: Budget | None, now: datetime) -> tuple[str, str, float, str]:
    """(pass, allow, ask or deny; the reason; the ceiling to count; the kind) for one command."""
    found, detail, args = paid_command(command)
    if found == "none":
        return PASS, "", 0.0, ""
    if found == "bad":
        return DENY, detail + PARK, 0.0, ""
    group = detail
    # Help passes only on a line with no ceiling at all. Next to --max-usd, "--help" may be
    # the value of another option, and then the command would run.
    if "--help" in args and not any(arg.startswith("--max-usd") for arg in args):
        return PASS, "", 0.0, ""
    ceiling, why = ceiling_of(args)
    if ceiling is None:
        return DENY, why, 0.0, ""
    if ceiling == 0:
        return PASS, "", 0.0, ""
    if budget is None or not budget.is_live(now):
        why = "No phase budget is open on this laptop, so a paid run needs a person's yes. "
        return ASK, why + PARK, 0.0, ""
    if ceiling > ASK_ABOVE_USD:
        why = f"One run above {ASK_ABOVE_USD:.0f} US dollars needs a person's yes. "
        return ASK, why + PARK, 0.0, ""
    kind = kind_of(group, args)
    pilot = PILOT_TOTALS.get(kind.removeprefix("gen "))
    if pilot is not None and budget.let_through_for(kind) + ceiling > pilot + 1e-9:
        why = (
            f"The pilot of {kind.removeprefix('gen ')} may cost {pilot:.2f} US dollars in a "
            f"phase, and {budget.let_through_for(kind):.2f} is let through. More than that is "
            "a bulk run, and a bulk run needs the lead's yes. "
        )
        return ASK, why + PARK, 0.0, ""
    if budget.let_through + ceiling > budget.budget_usd + 1e-9:
        why = (
            f"Over the budget of phase {budget.phase}: {budget.let_through:.2f} of "
            f"{budget.budget_usd:.2f} US dollars is let through, and this run asks for "
            f"{ceiling:.2f}. "
        )
        return DENY, why + PARK, 0.0, ""
    left = budget.budget_usd - budget.let_through - ceiling
    why = f"Inside the budget of phase {budget.phase}: {ceiling:.2f} counted, {left:.2f} left."
    return ALLOW, why, ceiling, kind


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


def gate(hook_input: str, path: Path, now: datetime | None = None) -> tuple[int, str]:
    """(exit code, text for Claude Code). An empty text leaves the command to the usual rules."""
    now = now or utc_now()
    try:
        command = str(json.loads(hook_input)["tool_input"]["command"])
    except (ValueError, KeyError, TypeError):
        return 0, answer(ASK, "The budget gate could not read this command. " + PARK)
    if paid_command(command)[0] == "none":
        return 0, ""
    try:
        with Locked(path):
            budget = read(path)
            decision, reason, ceiling, kind = decide(command, budget, now)
            if decision == ALLOW and budget is not None:
                line = " ".join(command.split())[:200]
                budget.runs.append(Run(stamp(now), ceiling, kind, line))
                write(path, budget)
    except (ValueError, OSError, TimeoutError):
        return 0, answer(ASK, "The budget file cannot be read. Tell the lead. " + PARK)
    return 0, "" if decision == PASS else answer(decision, reason)


# ----------------------------------------------------------------------------- the lead tab


def open_budget(path: Path, phase: str, usd: float, now: datetime | None = None) -> int:
    now = now or utc_now()
    if usd < 0:
        print("A budget cannot be below 0.")
        return 2
    with Locked(path, breaks_old_lock=True):
        try:
            old = read(path)
        except ValueError:
            old = None
            print("The old budget file could not be read. A new one is started.")
        if old is not None and old.phase == phase:
            budget = old
            if not old.is_open or old.budget_usd != usd:
                budget.history.append(
                    f"{stamp(now)} phase {phase}: budget set to {usd:.2f}, "
                    f"it was {old.budget_usd:.2f} and {'open' if old.is_open else 'closed'}"
                )
            budget.budget_usd, budget.is_open, budget.kept = usd, True, stamp(now)
        else:
            history = list(old.history) if old is not None else []
            if old is not None:
                history.append(
                    f"{stamp(now)} phase {old.phase} ended: {old.let_through:.2f} of "
                    f"{old.budget_usd:.2f} let through in {len(old.runs)} runs"
                )
            history.append(f"{stamp(now)} phase {phase}: budget opened at {usd:.2f}")
            budget = Budget(phase=phase, budget_usd=usd, kept=stamp(now), history=history)
        write(path, budget)
    return show(path, now)


def keep_budget(path: Path, now: datetime | None = None) -> int:
    """The lead tab says each morning that the phase goes on. It cannot raise or reopen."""
    now = now or utc_now()
    with Locked(path, breaks_old_lock=True):
        try:
            budget = read(path)
        except ValueError:
            budget = None
        if budget is None or not budget.is_live(now):
            print("No budget is open, or it was not kept in time. Opening one asks the lead:")
            print("  uv run poe budget open <phase> <dollars>")
            return 1
        budget.kept = stamp(now)
        write(path, budget)
    return show(path, now)


def close_budget(path: Path, now: datetime | None = None) -> int:
    now = now or utc_now()
    with Locked(path, breaks_old_lock=True):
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
                f"{stamp(now)} phase {budget.phase}: budget closed, "
                f"{budget.let_through:.2f} of {budget.budget_usd:.2f} let through"
            )
            write(path, budget)
    return show(path, now)


def show(path: Path, now: datetime | None = None) -> int:
    now = now or utc_now()
    try:
        budget = read(path)
    except ValueError as error:
        print(f"The budget file cannot be read ({error}). Every paid run asks a person.")
        return 1
    if budget is None:
        print("No phase budget is open on this laptop. Every paid run asks a person.")
        return 0
    state = "open" if budget.is_live(now) else "not open"
    count = len(budget.runs)
    runs = "1 run" if count == 1 else f"{count} runs"
    print(f"Phase {budget.phase}    Budget: {budget.budget_usd:.2f} US dollars, {state}")
    print(f"Let through: {budget.let_through:.2f} in {runs}    Left: {budget.left(now):.2f}")
    if state == "open":
        print(f"Kept: {budget.kept}. It stays open for {LIVE_HOURS} hours after that.")
    else:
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
    commands.add_parser("keep", help="the lead tab, each morning: the open budget stays open")
    commands.add_parser("close", help="the lead tab: close the budget at the end of a phase")
    commands.add_parser("gate", help="called by Claude Code before a command that names vedic")
    args = parser.parse_args(argv[1:])

    if args.command == "gate":
        code, text = gate(sys.stdin.read(), BUDGET_FILE)
        if text:
            print(text)
        return code
    try:
        if args.command == "open":
            return open_budget(BUDGET_FILE, str(args.phase), float(args.usd))
        if args.command == "keep":
            return keep_budget(BUDGET_FILE)
        if args.command == "close":
            return close_budget(BUDGET_FILE)
    except TimeoutError:
        print("The budget file is in use by another command. Try again in a moment.")
        return 1
    return show(BUDGET_FILE)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
