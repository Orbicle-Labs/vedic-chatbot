"""How long what a visitor typed is kept (task D3.4, ARCHITECTURE 11).

config/app.yaml keeps a question's text for `logging.keep_question_text_days`. After that,
`vedic ops retention --apply` removes what the visitor wrote, and the row keeps its numbers
and IDs: route, language, decision, cost, times, versions, passages, references and calls.

    ops.ask_log      the question, the earlier turns, the answer as shown, and in the record the
                     question, its rewritten forms, its standalone form and the summary (D-78)
    ops.feedback     the report's note
    the question log file (vedic.ops.asklog)   the same fields, line by line

A question whose report is still open keeps its text until a reviewer handles it. An approved
answer keeps its own copy of the question in qa.approved_answers: the committee chose to keep
it. Running it twice removes nothing more. Without --apply it only counts.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from vedic.core.config import load_config
from vedic.core.database import get_engine
from vedic.llm import ledger
from vedic.ops import asklog
from vedic.ops.audit import JSONB, ask_log, feedback

# The fields of session C's AskRecord that hold what the visitor typed, as they read after
# removal. The record keeps its shape, so it still loads. tests/unit/ops/test_retention.py
# names every field of AskRecord as removed or kept, so a new field must be placed.
# The summary on top (D-78) was written for this question, from its answer, so it goes with it;
# its outcome, counts and time stay.
RECORD_TEXT: dict[str, Any] = {
    "question": "",
    "forms": [],
    "standalone_question": None,
    "summary": [],
}


def keep_days(config: Mapping[str, Any] | None = None) -> int:
    section = (config if config is not None else load_config("app"))["logging"]
    days = int(section["keep_question_text_days"])
    if days < 1:
        raise ValueError("logging.keep_question_text_days must be 1 or more")
    return days


def cutoff(days: int, now: datetime | None = None) -> datetime:
    """Text written before this moment is due."""
    return (now or ledger.now_utc()) - timedelta(days=days)


@dataclass(frozen=True)
class Counts:
    questions: int  # ops.ask_log rows whose text is due
    kept_open: int  # ... of which a report is still open: kept
    notes: int  # ops.feedback notes due
    file_rows: int  # lines of the question log file due
    file_broken: int = 0  # lines that do not read: kept as they are, for a person to look at


def _open_reports() -> sa.Select[tuple[str]]:
    return sa.select(feedback.c.request_id).where(
        feedback.c.handled_at.is_(None), feedback.c.request_id.is_not(None)
    )


def _due_questions(before: datetime) -> sa.ColumnElement[bool]:
    # A removed question is "": the column is NOT NULL, and the API takes no empty question.
    return sa.and_(ask_log.c.ts < before, ask_log.c.question != "")


def _due_notes(before: datetime) -> sa.ColumnElement[bool]:
    return sa.and_(
        feedback.c.ts < before, feedback.c.note.is_not(None), feedback.c.handled_at.is_not(None)
    )


def count_db(before: datetime, *, engine: sa.Engine | None = None) -> tuple[int, int, int]:
    """(questions due, of which kept for an open report, notes due)."""
    due = _due_questions(before)
    kept = sa.and_(due, ask_log.c.request_id.in_(_open_reports()))
    with (engine or get_engine()).connect() as conn:
        n_due = conn.execute(sa.select(sa.func.count()).where(due)).scalar_one()
        n_kept = conn.execute(sa.select(sa.func.count()).where(kept)).scalar_one()
        n_notes = conn.execute(
            sa.select(sa.func.count()).select_from(feedback).where(_due_notes(before))
        ).scalar_one()
    return int(n_due), int(n_kept), int(n_notes)


def apply_db(before: datetime, *, engine: sa.Engine | None = None) -> tuple[int, int]:
    """Remove the due text in one transaction. Returns (questions, notes) changed."""
    questions = (
        sa.update(ask_log)
        .where(_due_questions(before), ask_log.c.request_id.not_in(_open_reports()))
        .values(
            question="",
            earlier=sa.literal([], JSONB),
            shown=sa.null(),
            record=ask_log.c.record.op("||", return_type=JSONB)(sa.literal(RECORD_TEXT, JSONB)),
        )
    )
    notes = sa.update(feedback).where(_due_notes(before)).values(note=None)
    with (engine or get_engine()).begin() as conn:
        n_questions = conn.execute(questions).rowcount
        n_notes = conn.execute(notes).rowcount
    return int(n_questions), int(n_notes)


def _scrubbed(row: dict[str, Any]) -> dict[str, Any]:
    record = row.get("record")
    return {
        **row,
        "earlier": [],
        "record": {**record, **RECORD_TEXT} if isinstance(record, dict) else record,
        "text_removed": True,
    }


def _due_line(row: Mapping[str, Any], before: datetime) -> bool:
    try:
        written = datetime.fromisoformat(str(row["ts"]))
    except (KeyError, ValueError):
        return False
    return written < before and not row.get("text_removed")


def _lines(target: Path) -> list[tuple[str, dict[str, Any] | None]]:
    """Each line of the file with its row, or None for a line that does not read as one. A
    broken line never stops retention: it is kept as it is and reported for a person."""
    out: list[tuple[str, dict[str, Any] | None]] = []
    # A write cut inside a multi-byte letter is not UTF-8: surrogateescape keeps its bytes.
    # Rows end at "\n" only, as the writer's do: str.splitlines() also splits at U+2028,
    # U+2029 and U+0085, which json.dumps leaves raw inside a question (C's point on #191).
    text = target.read_bytes().decode("utf-8", errors="surrogateescape")
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        out.append((line, row if isinstance(row, dict) else None))
    return out


def count_file(before: datetime, path: Path | None = None) -> tuple[int, int]:
    """(lines due, broken lines)."""
    target = path or asklog.ask_log_path()
    if not target.is_file():
        return 0, 0
    lines = _lines(target)
    due = sum(1 for _, row in lines if row is not None and _due_line(row, before))
    return due, sum(1 for _, row in lines if row is None)


def apply_file(before: datetime, path: Path | None = None) -> int:
    """Rewrite the question log file with the due lines scrubbed; every other line, a broken
    one included, stays byte for byte. It holds the lock the API's append takes
    (vedic.ops.asklog), so no line is written while the file is rewritten."""
    target = path or asklog.ask_log_path()
    if not target.is_file():
        return 0
    with ledger.locked(target):
        lines = _lines(target)
        due = {i for i, (_, row) in enumerate(lines) if row is not None and _due_line(row, before)}
        if not due:
            return 0
        text = "".join(
            (json.dumps(_scrubbed(row), ensure_ascii=False) if i in due and row else line) + "\n"
            for i, (line, row) in enumerate(lines)
        )
        temporary = target.with_suffix(".retention.tmp")
        temporary.write_text(text, encoding="utf-8", errors="surrogateescape", newline="\n")
        os.replace(temporary, target)
    return len(due)


def count(before: datetime, *, engine: sa.Engine | None = None) -> Counts:
    questions, kept, notes = count_db(before, engine=engine)
    due, broken = count_file(before)
    return Counts(
        questions=questions, kept_open=kept, notes=notes, file_rows=due, file_broken=broken
    )
