"""The call log: one JSON line per attempt, numbers and labels only, never text.

It stands in for the table ops.llm_calls until task D1.3. Both tabs and the API append to the
same file, so each record is written as one line in a single write, and a reader skips a broken
line (for example the last line of a process that died mid-write).
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from vedic.core.config import get_settings

LEDGER_ENV = "VEDIC_LLM_LEDGER"
JOBS_ENV = "VEDIC_LLM_JOBS"

Status = Literal[
    "ok", "timeout", "rate_limit", "overloaded", "refused", "truncated", "error", "cap_refused"
]


class CallRecord(BaseModel):
    """One attempt at one model call. `day` is the UTC date, which the daily cap counts by."""

    model_config = ConfigDict(frozen=True)

    ts: str
    day: str
    call_id: str
    attempt: int
    provider: Literal["anthropic", "google"]
    model: str
    role: str | None = None
    prompt: str | None = None
    prompt_sha: str | None = None
    status: Status
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int | None = None
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    items: int = 1
    cost_usd: float = 0.0
    cost_complete: bool = True
    duration_ms: int = 0
    request_id: str | None = None  # the provider's ID of the request
    error: str | None = None  # an error class and status code, never the message text
    tag: str | None = None  # the caller's label, such as a test run's request ID (`tagged`)


def now_utc() -> datetime:
    return datetime.now(UTC)


def ledger_path() -> Path:
    override = os.environ.get(LEDGER_ENV)
    if override:
        return Path(override)
    return get_settings().work_dir / "ops" / "llm_calls.jsonl"


def ends_mid_line(path: Path) -> bool:
    """The file's last write was cut off: the next record must start on a new line."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with path.open("rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) != b"\n"


LOCK_WAIT_S = 30.0  # how long an append waits for another process's append to end


@contextmanager
def locked(target: Path) -> Iterator[None]:
    """One process at a time writes to a log file: the call log, and the question log file
    (vedic.ops.asklog), which retention also rewrites. On Windows an append is not atomic
    across processes: two writers can both seek to the same end, and the second overwrites
    the first. Two runs at once lost a record that way on 30 Nov. The lock is a file beside
    the log; it holds no data."""
    lock = target.with_name(target.name + ".lock")
    handle = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if sys.platform == "win32":
            import msvcrt

            deadline = time.monotonic() + LOCK_WAIT_S
            while True:
                try:
                    msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.01)
            try:
                yield
            finally:
                os.lseek(handle, 0, os.SEEK_SET)
                msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)


_TAG: ContextVar[str | None] = ContextVar("vedic_llm_tag", default=None)
_SPENT_BY_TAG: dict[str, float] = {}


@contextmanager
def tagged(tag: str) -> Iterator[None]:
    """Label every call made inside, in this task and in the tasks it starts, with `tag`.

    The test runner wraps each question in it, so the call log says which calls one question
    made, the selector's and the support checks' included, and `take_spent` gives their cost
    even while other tabs make calls of their own."""
    token = _TAG.set(tag)
    try:
        yield
    finally:
        _TAG.reset(token)


def take_spent(tag: str) -> float:
    """The cost of the calls this process made under `tag`, once: the sum is then forgotten."""
    return _SPENT_BY_TAG.pop(tag, 0.0)


def append(record: CallRecord, path: Path | None = None) -> None:
    """Write one record as one line, in one write call. Inside `tagged`, the record carries
    the tag and its cost is added to the tag's sum."""
    tag = _TAG.get()
    if tag is not None and record.tag is None:
        record = record.model_copy(update={"tag": tag})
    if record.tag is not None:
        _SPENT_BY_TAG[record.tag] = _SPENT_BY_TAG.get(record.tag, 0.0) + record.cost_usd
    target = path or ledger_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (record.model_dump_json() + "\n").encode("utf-8")
    with locked(target):
        if ends_mid_line(target):
            data = b"\n" + data  # never glue a new record onto a broken line
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
        handle = os.open(target, flags, 0o644)
        try:
            written = os.write(handle, data)
        finally:
            os.close(handle)
    if written != len(data):
        raise OSError(f"short write to the call log {target}")


def read(path: Path | None = None) -> tuple[list[CallRecord], int]:
    """Return (records, broken line count)."""
    source = path or ledger_path()
    if not source.exists():
        return [], 0
    records: list[CallRecord] = []
    broken = 0
    with source.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                records.append(CallRecord.model_validate_json(line))
            except ValidationError:
                broken += 1
    return records, broken


def spent_on(day: str, path: Path | None = None) -> float:
    records, _ = read(path)
    return sum(record.cost_usd for record in records if record.day == day)


def jobs_dir() -> Path:
    """Where the batch job files live, until the table ops.jobs (task D1.3)."""
    override = os.environ.get(JOBS_ENV)
    return Path(override) if override else get_settings().work_dir / "ops" / "jobs"


def reserved_usd(directory: Path | None = None) -> float:
    """The worst cost of the live batch jobs submitted and not yet fetched.

    Their real cost is logged only when they are fetched, but the money may be spent at any
    time, so the cap check counts it as spent until then. A job file that cannot be read
    counts as nothing, because its submission was already checked against the cap.
    """
    folder = directory or jobs_dir()
    if not folder.is_dir():
        return 0.0
    total = 0.0
    for path in folder.glob("*.json"):  # the results files end in .jsonl
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(job, dict) or job.get("mode") == "replay":
            continue
        if job.get("status") in ("submitted", "ended"):
            total += float(job.get("worst_usd", 0.0))
    return total
