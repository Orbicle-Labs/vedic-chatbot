"""Operating modes (task D2.4, ARCHITECTURE 11 and 13), read on every request.

    normal         the full pipeline
    approved_only  no Claude call: committee-approved answers, else a fixed reply
    passages_only  no Claude call: the matching passages as they are stored
    off            the API refuses every question

The mode is stored in ../vedic-local/work/ops/flags.json as {"mode": ...} until the table
ops.flags exists. That table is a migration in the ops schema, which waits for the migration
turn. `vedic ops mode` shows and sets the mode.

- **No file** means normal.
- **An unreadable file or an unknown mode** means approved_only. It costs nothing, so it is
  the safe side, and the log names the cause.
- **When the day's spend reaches the gateway's daily cap,** normal becomes approved_only
  (ARCHITECTURE 13), so a visitor gets the fixed reply and not an error from the cap.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast, get_args

import structlog

from vedic.core.config import get_settings

log = structlog.get_logger("vedic.guard")

Mode = Literal["normal", "approved_only", "passages_only", "off"]
MODES: tuple[Mode, ...] = get_args(Mode)
SAFE: Mode = "approved_only"
CACHE_S = 10.0  # the mode and the day's spend are read at most this often


def flags_path() -> Path:
    return get_settings().work_dir / "ops" / "flags.json"


def stored_mode(path: Path | None = None) -> Mode:
    source = path or flags_path()
    if not source.exists():
        return "normal"
    try:
        value = json.loads(source.read_text(encoding="utf-8")).get("mode")
    except (OSError, ValueError, AttributeError) as error:
        log.warning("mode_unreadable", error=type(error).__name__)
        return SAFE
    if value not in MODES:
        log.warning("mode_unknown")
        return SAFE
    return cast(Mode, value)


def set_mode(mode: str, path: Path | None = None) -> Path:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}, not {mode!r}")
    target = path or flags_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    body = {"mode": mode, "set": datetime.now(UTC).isoformat()}
    target.write_text(json.dumps(body) + "\n", encoding="utf-8", newline="\n")
    return target


def effective_mode(stored: Mode, spent_today: float, daily_cap: float) -> Mode:
    """The mode a question gets: the stored one, unless the day's spend has reached the cap."""
    if stored == "normal" and spent_today >= daily_cap:
        return SAFE
    return stored


def _spent_today() -> float:
    from vedic.llm import ledger  # the gateway's call log

    return ledger.spent_on(datetime.now(UTC).date().isoformat())


def _daily_cap() -> float:
    from vedic.llm.config import model_book

    return model_book().daily_cap_usd


class ModeReader:
    """What the API calls on every request. It reads the file and the spend at most once in
    `CACHE_S` seconds, so a busy minute does not read the call log for every question."""

    def __init__(
        self,
        *,
        stored: Callable[[], Mode] = stored_mode,
        spent: Callable[[], float] = _spent_today,
        cap: Callable[[], float] = _daily_cap,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._stored, self._spent, self._cap, self._clock = stored, spent, cap, clock
        self._at: float | None = None
        self._mode: Mode = "normal"
        # True when the daily cap, not a person, brought approved_only (D-62): the pipeline then
        # serves only an exact approved match, with no paid call (`may_pay=False`).
        self.capped = False

    def __call__(self) -> Mode:
        now = self._clock()
        if self._at is None or now - self._at >= CACHE_S:
            stored = self._stored()
            self._mode = effective_mode(stored, self._spent(), self._cap())
            self.capped = stored == "normal" and self._mode == SAFE
            self._at = now
        return self._mode
