"""The call log: one JSON line per attempt, numbers and labels only, never text.

It stands in for the table ops.llm_calls until task D1.3. Both tabs and the API append to the
same file, so each record is written as one line in a single write, and a reader skips a broken
line (for example the last line of a process that died mid-write).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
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
    # The call this one asks again: a no-thinking reply that thought until its limit and gave
    # no text (`gateway._thought_out`, r115 of 4 Dec). The first call stays logged and paid.
    retry_of: str | None = None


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
        # ValueError: left from another context than it was entered in, as when the server
        # closes a stream after its visitor went away. That context ends with its task, tag
        # and all, so there is nothing to put back.
        with suppress(ValueError):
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
    with locked(target):
        write_line(target, record.model_dump_json())


def write_line(target: Path, text: str) -> None:
    """One line at the end of a log file, in one write. The caller holds the file's lock."""
    data = (text + "\n").encode("utf-8")
    if ends_mid_line(target):
        data = b"\n" + data  # never glue a new record onto a broken line
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    handle = os.open(target, flags, 0o644)
    try:
        written = os.write(handle, data)
    finally:
        os.close(handle)
    if written != len(data):
        raise OSError(f"short write to the log {target}")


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


class Tail:
    """Reads an append-only log once: each call gives only the whole lines added since the
    last one. A line still being written (no line end yet) waits for the next call. A file
    that shrank, or is another file under the same name, is read again from its start."""

    SEAM = 128  # the bytes just before the place read up to, kept to know the file again

    def __init__(self) -> None:
        self.offset = 0
        self._file: tuple[int, int] | None = None
        self._seam = b""

    def new_lines(self, path: Path) -> tuple[bool, list[bytes]]:
        """(the file is read from its start, its new whole lines). "From its start" tells the
        caller to forget what it had counted."""
        try:
            stat = path.stat()
        except OSError:  # no file: nothing is counted
            again = self.offset > 0
            self.offset, self._file, self._seam = 0, None, b""
            return again, []
        with path.open("rb") as handle:
            file = (stat.st_dev, stat.st_ino)
            again = self._file != file or stat.st_size < self.offset
            if not again and self._seam:
                # The same name and at least as long, but is it the file that was read? What
                # stood just before the place read up to must still stand there.
                handle.seek(self.offset - len(self._seam))
                again = handle.read(len(self._seam)) != self._seam
            if again:
                self.offset, self._seam = 0, b""
            self._file = file
            handle.seek(self.offset)
            data = handle.read()
        end = data.rfind(b"\n")
        if end < 0:
            return again, []
        self.offset += end + 1
        self._seam = (self._seam + data[: end + 1])[-self.SEAM :]
        return again, data[:end].split(b"\n")


class _Spent:
    def __init__(self) -> None:
        self.tail = Tail()
        self.by_day: dict[str, float] = {}


_SPENT: dict[str, _Spent] = {}
_COUNTING = threading.Lock()  # the API reads the spend in a worker thread, the gateway in the loop


def spent_on(day: str, path: Path | None = None) -> float:
    """What the call log holds for the day. The log is read once: every call after the first
    reads only the lines added since, so a cap check costs the same on the day's first call as
    on its ten-thousandth (the audit of 2 Dec: every call read the whole log again). It counts
    the very lines `spent_on_scan` counts, so the two agree to within the rounding of adding
    floats one at a time: far below a millionth of a cent."""
    source = path or ledger_path()
    with _COUNTING:
        spent = _SPENT.setdefault(str(source), _Spent())
        again, lines = spent.tail.new_lines(source)
        if again:
            spent.by_day = {}
        for raw in lines:
            line = raw.decode("utf-8", errors="replace")
            if not line.strip():
                continue
            try:
                record = CallRecord.model_validate_json(line)
            except ValidationError:
                continue
            spent.by_day[record.day] = spent.by_day.get(record.day, 0.0) + record.cost_usd
        return spent.by_day.get(day, 0.0)


def spent_by_tag(tag: str, path: Path | None = None) -> float:
    """What the call log holds under one tag, such as a question's request ID: every attempt
    of every call made for it, the selector's and the embeddings included. A request's own
    total (`take_spent`) must agree with this."""
    records, _ = read(path)
    return sum(record.cost_usd for record in records if record.tag == tag)


def spent_on_scan(day: str, path: Path | None = None) -> float:
    """The same sum from a whole read of the call log: the authority `spent_on` must agree
    with, and what a report of the day's money reads."""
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
    seen: set[str] = set()
    for path in folder.glob("*.json"):  # the results files end in .jsonl
        seen.add(str(path))
        total += _job_hold(path)
    for gone in [name for name in _JOB_HOLDS if name.startswith(str(folder)) and name not in seen]:
        del _JOB_HOLDS[gone]
    return total


# job file -> (its size and time when read, what it holds). A job file holds every key of its
# batch, up to 100,000 of them, and was read whole before every model call (the audit of
# 2 Dec). It is read again only when it has changed.
_JOB_HOLDS: dict[str, tuple[tuple[int, int], float]] = {}


def _job_hold(path: Path) -> float:
    try:
        stat = path.stat()
    except OSError:
        return 0.0
    stamp = (stat.st_size, stat.st_mtime_ns)
    known = _JOB_HOLDS.get(str(path))
    if known is not None and known[0] == stamp:
        return known[1]
    held = 0.0
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        job = None
    live = isinstance(job, dict) and job.get("mode") != "replay"
    if live and job.get("status") in ("submitted", "ended"):
        held = float(job.get("worst_usd", 0.0))
    _JOB_HOLDS[str(path)] = (stamp, held)
    return held
