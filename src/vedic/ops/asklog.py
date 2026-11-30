"""The question log file: the fallback for ops.ask_log (vedic.ops.audit).

When the database cannot take a question's row, the row goes here instead, as one JSON line
in ../vedic-local/work/ops/ask_log.jsonl, written in one write as the call log is. The row
holds the question, so it lives outside Git and is kept as config/app.yaml says
(`logging.keep_question_text_days`). Unit tests use it in place of the database.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from vedic.core.config import get_settings
from vedic.llm import ledger

ASK_LOG_ENV = "VEDIC_ASK_LOG"


def ask_log_path() -> Path:
    override = os.environ.get(ASK_LOG_ENV)
    return Path(override) if override else get_settings().work_dir / "ops" / "ask_log.jsonl"


def _plain(value: Any) -> Any:
    return value.model_dump(mode="json") if isinstance(value, BaseModel) else dict(value)


def append(
    request_id: str,
    session_id: str,
    record: Any,
    path: Path | None = None,
    *,
    earlier: Sequence[Any] = (),
    versions: Mapping[str, str] | None = None,
) -> None:
    """Write one row. `record` is the pipeline's audit record, a Pydantic model or a dict.
    `versions` is what the answer ran on, as ops.ask_log keeps it (D3.4)."""
    row = {
        "ts": ledger.now_utc().isoformat(timespec="milliseconds"),
        "request_id": request_id,
        "session_id": session_id,
        "earlier": [_plain(turn) for turn in earlier],
        "record": _plain(record),
        "versions": dict(versions) if versions else None,
    }
    target = path or ask_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    with ledger.locked(target):  # retention rewrites this file under the same lock
        if ledger.ends_mid_line(target):
            data = b"\n" + data  # never glue a new row onto a line cut off mid-write
        handle = os.open(target, flags, 0o644)
        try:
            os.write(handle, data)
        finally:
            os.close(handle)
