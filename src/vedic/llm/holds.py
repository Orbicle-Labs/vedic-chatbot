"""Holds: the daily cap's count of money that may be spent and is not in the call log yet.

The cap check used to read the day's spend, compare, and let the call go. Two callers that
read at the same moment both saw room for one call and both took it, and a call in flight
counted for nothing until its cost was logged (the audit of 2 Dec, section 5.2). Now every
paid attempt takes a hold first:

    hold = take("<call id>:<attempt>", worst_usd, cap)   # refused: NoRoom, nothing written
    ... the attempt ...
    release(hold)        # its cost is in the call log, or it failed before it could cost
    keep(hold, "why")    # a timeout or a cancel: it may have been billed, nobody knows

`take` reads and writes under the call log's own lock, across tabs and processes: the day's
spend from the call log, the open holds, the batches submitted and not yet fetched, and this
attempt's worst case. Only when their sum stays under the cap is the hold written, before the
lock is let go. So whatever the number of callers, the holds and the spend together never
pass the cap.

What stays open, and for how long:

- A hold that is kept (an attempt of unknown charge: a time-out, a cancel) counts for the
  rest of its UTC day. A stream that broke or was left early is not kept: its prompt and what
  it had written are logged as its cost, as an upper bound, and the hold is given back.
- A hold whose process died counts the same way: the request may have reached the provider.
- A person can list the day's holds and give one back by hand, after checking the provider's
  usage page: `vedic ops holds` and `vedic ops holds --release <key> --by <label>` (the lead,
  2 Dec). Each such release is also a line in llm_hold_releases.jsonl, which is never removed.
- At the turn of the UTC day a new file starts, as the cap does. A call that began before
  midnight logs its cost on the day it ends, and its hold stays in the day it began.
- A batch holds through `take` only while it is being submitted. Once its job file is saved,
  the job file holds its worst case until the first fetch (`ledger.reserved_usd`).

A hold is a line in ../vedic-local/work/ops/llm_holds-<day>.jsonl, beside the call log: an
ID, a day and an amount, never text. The call log stays the only record of what was spent.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import structlog

from vedic.llm import ledger

log = structlog.get_logger("vedic.llm")

PREFIX = "llm_holds-"
KEPT_DAYS = 2  # the files of earlier days are removed once they are this old


@dataclass(frozen=True)
class Hold:
    """A place taken under the cap: which attempt, on which UTC day, for how much."""

    key: str
    day: str
    usd: float


@dataclass(frozen=True)
class NoRoom:
    """Why a hold was refused: what the day already counts, part by part."""

    spent: float
    held: float
    batches: float
    worst: float
    cap: float


def holds_path(day: str, ledger_file: Path | None = None) -> Path:
    """The day's holds, beside the call log."""
    return (ledger_file or ledger.ledger_path()).with_name(f"{PREFIX}{day}.jsonl")


class _Open:
    def __init__(self) -> None:
        self.tail = ledger.Tail()
        self.usd: dict[str, float] = {}


_OPEN: dict[str, _Open] = {}
_COUNTING = threading.Lock()


def open_holds(day: str, ledger_file: Path | None = None) -> dict[str, float]:
    """Each hold of the day that was not released: its key and its amount. The file is read
    once and then only its new lines, as the call log is."""
    path = holds_path(day, ledger_file)
    with _COUNTING:
        known = _OPEN.setdefault(str(path), _Open())
        again, lines = known.tail.new_lines(path)
        if again:
            known.usd = {}
        for raw in lines:
            try:
                line = json.loads(raw.decode("utf-8", errors="replace"))
                key, kind = str(line["key"]), line["op"]
            except (ValueError, KeyError, TypeError):
                continue  # a line cut off by a kill: no hold
            if kind == "hold":
                known.usd[key] = float(line.get("usd", 0.0))
            elif kind == "release":
                known.usd.pop(key, None)
        return dict(known.usd)


def held_on(day: str, ledger_file: Path | None = None) -> float:
    """What the day's open holds add up to."""
    return sum(open_holds(day, ledger_file).values())


def _today() -> str:
    return ledger.now_utc().date().isoformat()


def take(key: str, worst_usd: float, cap: float, *, role: str = "") -> Hold | NoRoom:
    """A place under the cap for one attempt, or the reason there is none. Checked and written
    under the call log's lock, so no two callers can both take the last room. `role` names
    what the call was for, such as write_deep, for a person who lists the holds."""
    log_file = ledger.ledger_path()
    log_file.parent.mkdir(parents=True, exist_ok=True)
    day = _today()
    path = holds_path(day, log_file)
    with ledger.locked(log_file):
        spent = ledger.spent_on(day, log_file)
        held = held_on(day, log_file)
        batches = ledger.reserved_usd()
        if spent + held + batches + worst_usd > cap:
            return NoRoom(spent=spent, held=held, batches=batches, worst=worst_usd, cap=cap)
        first_of_the_day = not path.exists()
        line = {"op": "hold", "key": key, "usd": worst_usd} | ({"role": role} if role else {})
        ledger.write_line(path, json.dumps(line))
        if first_of_the_day:
            _drop_old_days(path, day)
    return Hold(key=key, day=day, usd=worst_usd)


def release(hold: Hold) -> None:
    """The attempt's cost is in the call log, or it failed before it could cost anything: the
    cap stops counting its worst case. Written to the file of the day the hold was taken on."""
    _mark(hold, "release", None)


def keep(hold: Hold, why: str) -> None:
    """The attempt may have been billed and nobody knows: its worst case stays counted until
    its UTC day ends. `why` is a class name or a status, never text."""
    _mark(hold, "keep", why)


def _mark(hold: Hold, kind: str, why: str | None) -> None:
    log_file = ledger.ledger_path()
    line = {"op": kind, "key": hold.key} | ({"why": why} if why else {})
    try:
        with ledger.locked(log_file):
            ledger.write_line(holds_path(hold.day, log_file), json.dumps(line))
    except OSError as error:
        # The hold stays open, which only counts too much: the safe side of a cap.
        log.warning("hold_not_marked", op=kind, error=type(error).__name__)


def _drop_old_days(today_file: Path, day: str) -> None:
    """Remove the holds files of days that are over and counted by nothing any more."""
    names = sorted(p.name for p in today_file.parent.glob(f"{PREFIX}*.jsonl"))
    for name in names[:-KEPT_DAYS]:
        if name < today_file.name:
            try:
                (today_file.parent / name).unlink()
            except OSError:
                continue
    with _COUNTING:
        for path in [key for key in _OPEN if Path(key).name < f"{PREFIX}{day}.jsonl"]:
            _OPEN.pop(path, None)


@dataclass(frozen=True)
class Listed:
    """One open hold, for a person: what it is for, how much, and why it is still there."""

    key: str
    usd: float
    role: str
    state: str  # "kept": its charge is unknown; "open": in flight, or its process died
    why: str  # for a kept hold, the reason as a class name or a status


def listing(day: str, ledger_file: Path | None = None) -> list[Listed]:
    """The day's open holds, oldest first, from a whole read of the day's file."""
    path = holds_path(day, ledger_file)
    found: dict[str, Listed] = {}
    if not path.is_file():
        return []
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            line = json.loads(raw)
            key, kind = str(line["key"]), line["op"]
        except (ValueError, KeyError, TypeError):
            continue
        if kind == "hold":
            found[key] = Listed(
                key=key,
                usd=float(line.get("usd", 0.0)),
                role=str(line.get("role", "")),
                state="open",
                why="",
            )
        elif kind == "release":
            found.pop(key, None)
        elif kind == "keep" and key in found:
            kept = found[key]
            found[key] = Listed(kept.key, kept.usd, kept.role, "kept", str(line.get("why", "")))
    return list(found.values())


RELEASES = "llm_hold_releases.jsonl"  # never removed: who gave which hold back, and when


def releases_path(ledger_file: Path | None = None) -> Path:
    """The lasting record of the holds given back by hand, beside the call log."""
    return (ledger_file or ledger.ledger_path()).with_name(RELEASES)


def releases_by_hand(ledger_file: Path | None = None) -> list[dict[str, object]]:
    """Every hold a person gave back, oldest first: ts, day, key, usd, role, why and by."""
    path = releases_path(ledger_file)
    if not path.is_file():
        return []
    found: list[dict[str, object]] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and "key" in line:
            found.append(line)
    return found


def release_by_hand(key: str, day: str, by: str) -> float | None:
    """A person gives a hold back, after checking the provider's usage page that the call was
    not billed or is already counted. Returns what was held, or None when the day holds no such
    open hold. `by` is a label for who did it, never a key or a token.

    It is a hand on the money guard, so its trace outlives the day: the lasting line is written
    first, to a file that is never removed, and only then the release in the day's file. If
    the lasting line cannot be written, nothing is given back."""
    log_file = ledger.ledger_path()
    with ledger.locked(log_file):
        usd = open_holds(day, log_file).get(key)
        if usd is None:
            return None
        listed = next((item for item in listing(day, log_file) if item.key == key), None)
        lasting = {
            "ts": ledger.now_utc().isoformat(timespec="seconds"),
            "day": day,
            "key": key,
            "usd": usd,
            "role": listed.role if listed else "",
            "why": listed.why if listed else "",
            "by": by,
        }
        ledger.write_line(releases_path(log_file), json.dumps(lasting))
        line = {"op": "release", "key": key, "by": by}
        ledger.write_line(holds_path(day, log_file), json.dumps(line))
    log.info("hold_released_by_hand", key=key, usd=round(usd, 6), by=by)
    return usd


def committed_on(day: str) -> float:
    """Everything the cap counts for the day: the spend in the call log, the open holds and
    the batches not yet fetched. When this reaches the cap, no paid call can start."""
    return ledger.spent_on(day) + held_on(day) + ledger.reserved_usd()
