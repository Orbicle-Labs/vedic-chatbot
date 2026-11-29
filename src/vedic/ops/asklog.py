"""The question log: one row per answered question, enough to replay it (rule 11).

It stands in for the table ops.ask_log until task D1.3: one JSON line per question in
../vedic-local/work/ops/ask_log.jsonl, written in one write as the call log is. The row holds
the question and the answer, so it lives outside Git and is kept as config/app.yaml says
(`logging.keep_question_text_days`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from vedic.core.config import get_settings
from vedic.llm import ledger

ASK_LOG_ENV = "VEDIC_ASK_LOG"


def ask_log_path() -> Path:
    override = os.environ.get(ASK_LOG_ENV)
    return Path(override) if override else get_settings().work_dir / "ops" / "ask_log.jsonl"


def append(request_id: str, session_id: str, record: Any, path: Path | None = None) -> None:
    """Write one row. `record` is the pipeline's audit record, a Pydantic model or a dict."""
    body = record.model_dump(mode="json") if isinstance(record, BaseModel) else dict(record)
    row = {
        "ts": ledger.now_utc().isoformat(timespec="milliseconds"),
        "request_id": request_id,
        "session_id": session_id,
        "record": body,
    }
    target = path or ask_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    handle = os.open(target, flags, 0o644)
    try:
        os.write(handle, data)
    finally:
        os.close(handle)
