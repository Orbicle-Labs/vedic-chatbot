"""Operating modes (task D2.4, ARCHITECTURE 11 and 13), read on every request.

    normal         the full pipeline
    approved_only  committee-approved answers, or a list by code (the lead's decision of 2 Dec),
                   else a fixed reply. Its only paid calls are the approved match's embedding
                   and Haiku check, and none past the daily cap
    passages_only  no Claude call: the matching passages as they are stored, or a list by code
    off            the API refuses every question

tests/unit/answer/test_mode_table.py holds the whole table of what each mode gives (audit 2.2).

The mode lives in the table ops.flags, under the key `mode` (migration 0001). `vedic ops mode`
shows and sets it. Each set also writes ../vedic-local/work/ops/flags.json, a mirror read only
when the database cannot be.

- **The database answers:** its value. A missing row means normal; an unknown value means
  approved_only, and the log names the cause.
- **The database cannot be read:** the mirror file's mode; with no file, approved_only. It
  costs nothing, so it is the safe side.
- **When the day's spend reaches the visitor's cap,** normal becomes approved_only
  (ARCHITECTURE 13), so a visitor gets the fixed reply and not an error from the cap. The
  visitor's cap is `spend.visitor_daily_cap_usd` in config/app.yaml, which the gateway uses for
  a visitor's question (`vedic.llm.config.for_a_visitor`). It is null since the lead's words of
  10 Dec: no cap, so the day's spend never changes the mode.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

import sqlalchemy as sa
import structlog
from sqlalchemy.dialects import postgresql

from vedic.core.config import get_settings

log = structlog.get_logger("vedic.guard")

Mode = Literal["normal", "approved_only", "passages_only", "off"]
MODES: tuple[Mode, ...] = get_args(Mode)
SAFE: Mode = "approved_only"
CACHE_S = 10.0  # the mode and the day's spend are read at most this often
KEY = "mode"

flags = sa.Table(
    "flags",
    sa.MetaData(schema="ops"),
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("value", sa.Text),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
)


def flags_path() -> Path:
    return get_settings().work_dir / "ops" / "flags.json"


def _known(value: Any) -> Mode:
    if value not in MODES:
        log.warning("mode_unknown")
        return SAFE
    return cast(Mode, value)


def file_mode(path: Path) -> Mode:
    """The mirror file's mode. No file means normal; an unreadable one, approved_only."""
    if not path.exists():
        return "normal"
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("mode")
    except (OSError, ValueError, AttributeError) as error:
        log.warning("mode_unreadable", error=type(error).__name__)
        return SAFE
    return _known(value)


def db_mode(engine: sa.Engine | None = None) -> Mode:
    """ops.flags' mode. Raises when the database cannot be read."""
    from vedic.core.database import get_engine

    with (engine or get_engine()).connect() as conn:
        value = conn.execute(sa.select(flags.c.value).where(flags.c.key == KEY)).scalar()
    return "normal" if value is None else _known(value)


def stored_mode(path: Path | None = None) -> Mode:
    """The mode as set. With `path`, that file only (for tests and the mirror)."""
    if path is not None:
        return file_mode(path)
    try:
        return db_mode()
    except Exception as error:  # the database is down: the mirror, else the safe side
        log.warning("mode_db_unreadable", error=type(error).__name__)
        mirror = flags_path()
        return file_mode(mirror) if mirror.exists() else SAFE


def write_file_mode(mode: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"mode": mode, "set": datetime.now(UTC).isoformat()}
    path.write_text(json.dumps(body) + "\n", encoding="utf-8", newline="\n")
    return path


def db_set_mode(mode: str, engine: sa.Engine | None = None) -> None:
    from vedic.core.database import get_engine

    row = postgresql.insert(flags).values(key=KEY, value=mode, updated_at=sa.func.now())
    upsert = row.on_conflict_do_update(
        index_elements=[flags.c.key], set_={"value": mode, "updated_at": sa.func.now()}
    )
    with (engine or get_engine()).begin() as conn:
        conn.execute(upsert)


def set_mode(mode: str, path: Path | None = None) -> Path:
    """Set the mode in ops.flags and its mirror file. With `path`, that file only. Returns
    the mirror's path."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}, not {mode!r}")
    if path is not None:
        return write_file_mode(mode, path)
    db_set_mode(mode)
    return write_file_mode(mode, flags_path())


def effective_mode(stored: Mode, spent_today: float, daily_cap: float | None) -> Mode:
    """The mode a question gets: the stored one, unless the day's spend has reached the cap.
    With no cap (None), always the stored one."""
    if stored == "normal" and daily_cap is not None and spent_today >= daily_cap:
        return SAFE
    return stored


def _spent_today() -> float:
    """Everything the gateway's cap counts for today: the spend in the call log, the holds for
    calls in flight or of unknown charge, and the batches not yet fetched. Before 2 Dec only
    the call log counted here, so with a large batch held the mode stayed normal while the
    gateway refused every paid call, and a visitor got an error instead of the limited reply.
    The day is the gateway's own clock, so the mode and the cap turn the day together."""
    from vedic.llm import holds, ledger  # the gateway's count under the daily cap, its clock

    return holds.committed_on(ledger.now_utc().date().isoformat())


def _visitor_cap() -> float | None:
    """The cap a visitor's question counts under in the gateway. None: no cap."""
    from vedic.llm.config import model_book

    return model_book().visitor_daily_cap_usd


class ModeReader:
    """What the API calls on every request. It reads the file and the spend at most once in
    `CACHE_S` seconds, so a busy minute does not read the call log for every question."""

    def __init__(
        self,
        *,
        stored: Callable[[], Mode] = stored_mode,
        spent: Callable[[], float] = _spent_today,
        cap: Callable[[], float | None] = _visitor_cap,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._stored, self._spent, self._cap, self._clock = stored, spent, cap, clock
        self._at: float | None = None
        self._mode: Mode = "normal"
        # True when the mode is approved_only and the day's spend has reached the cap, whether
        # the cap brought the mode or a person set it (D-62, audit 2.2): the pipeline then serves
        # only an exact approved match, with no paid call (`may_pay=False`).
        self.capped = False

    def __call__(self) -> Mode:
        now = self._clock()
        if self._at is None or now - self._at >= CACHE_S:
            stored, spent, cap = self._stored(), self._spent(), self._cap()
            self._mode = effective_mode(stored, spent, cap)
            self.capped = self._mode == SAFE and cap is not None and spent >= cap
            self._at = now
        return self._mode
