"""The audit trail's own check (task D3.4, rule 11: every answer writes an audit row).

`vedic ops audit` reads ops.ask_log and ops.feedback for a span of days and counts what would
make a question impossible to replay or to review:

    no record or no versions    the row cannot say what the answer ran on
    answered, nothing shown     an answer the committee could not approve (from 0007 on)
    reports with no row         a visitor reported an answer the log does not hold
    rows only in the file       the database was down and the question log file took the row

`--load` brings the file's rows into ops.ask_log; a row already there is left as it is. Counts
and IDs only: the check never prints a question.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from vedic.core.database import get_engine
from vedic.ops import asklog
from vedic.ops.audit import ask_log, feedback

ANSWERED = ("answered", "partial", "approved")


@dataclass(frozen=True)
class Report:
    rows: int
    by_decision: dict[str, int]
    errors: dict[str, int]
    usd: float
    no_record: int
    no_versions: int
    answered_not_shown: int
    reports: int
    reports_without_row: list[int] = field(default_factory=list)  # feedback IDs
    file_rows: int = 0
    file_only: list[str] = field(default_factory=list)  # request IDs

    def problems(self) -> list[str]:
        out = []
        if self.no_record:
            out.append(f"{self.no_record} rows without a record")
        if self.no_versions:
            out.append(f"{self.no_versions} rows without versions")
        if self.answered_not_shown:
            out.append(f"{self.answered_not_shown} answered rows without the answer as shown")
        if self.reports_without_row:
            out.append(f"{len(self.reports_without_row)} reports about a question with no row")
        if self.file_only:
            out.append(f"{len(self.file_only)} rows only in the question log file")
        return out


def _empty(column: sa.ColumnElement[Any]) -> sa.ColumnElement[bool]:
    """SQL NULL, or JSON null: a Python None written to a JSONB column becomes the second."""
    return sa.or_(column.is_(None), sa.func.jsonb_typeof(column) == "null")


def _when(row: dict[str, Any]) -> datetime | None:
    """A file row's time, or None when it has none that reads: such a row is still counted."""
    try:
        return datetime.fromisoformat(str(row["ts"]))
    except (KeyError, ValueError):
        return None


def _since(row: dict[str, Any], since: datetime) -> bool:
    when = _when(row)
    return when is None or when >= since


def file_rows(path: Path | None = None) -> list[dict[str, Any]]:
    """The file's rows. A line that does not read is skipped here; retention reports it."""
    target = path or asklog.ask_log_path()
    if not target.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with target.open(encoding="utf-8", errors="surrogateescape") as handle:  # a cut letter
        for line in handle:
            try:
                row = json.loads(line) if line.strip() else None
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def check(since: datetime, *, path: Path | None = None, engine: sa.Engine | None = None) -> Report:
    recent = ask_log.c.ts >= since
    with (engine or get_engine()).connect() as conn:
        decisions = conn.execute(
            sa.select(ask_log.c.decision, sa.func.count(), sa.func.sum(ask_log.c.cost_usd))
            .where(recent)
            .group_by(ask_log.c.decision)
        ).all()
        errors = conn.execute(
            sa.select(ask_log.c.error, sa.func.count())
            .where(recent, ask_log.c.error.is_not(None))
            .group_by(ask_log.c.error)
        ).all()

        def count(*where: sa.ColumnElement[bool]) -> int:
            return int(conn.execute(sa.select(sa.func.count()).where(recent, *where)).scalar_one())

        no_record = count(_empty(ask_log.c.record))
        no_versions = count(ask_log.c.versions["git"].astext.is_(None))  # NULL, null or no git
        not_shown = count(  # a row whose text retention removed ("") lost its shown on purpose
            ask_log.c.decision.in_(ANSWERED), _empty(ask_log.c.shown), ask_log.c.question != ""
        )
        reports = conn.execute(
            sa.select(feedback.c.id, feedback.c.request_id).where(feedback.c.ts >= since)
        ).all()
        asked = {r for r in (row.request_id for row in reports) if r}
        known = set(
            conn.execute(
                sa.select(ask_log.c.request_id).where(ask_log.c.request_id.in_(asked))
            ).scalars()
        )
        in_file = [row for row in file_rows(path) if row.get("request_id") and _since(row, since)]
        ids = [str(row["request_id"]) for row in in_file]
        loaded = set(
            conn.execute(
                sa.select(ask_log.c.request_id).where(ask_log.c.request_id.in_(ids))
            ).scalars()
        )
    return Report(
        rows=sum(int(n) for _, n, _ in decisions),
        by_decision={str(d): int(n) for d, n, _ in decisions},
        errors={str(e): int(n) for e, n in errors},
        usd=round(sum(float(usd or 0) for _, _, usd in decisions), 4),
        no_record=no_record,
        no_versions=no_versions,
        answered_not_shown=not_shown,
        reports=len(reports),
        reports_without_row=sorted(
            int(row.id) for row in reports if row.request_id and row.request_id not in known
        ),
        file_rows=len(in_file),
        file_only=sorted(i for i in ids if i not in loaded),
    )


def load_file(
    rows: Sequence[dict[str, Any]] | None = None, *, engine: sa.Engine | None = None
) -> int:
    """The question log file's rows into ops.ask_log, as the API would have written them, with
    no answer as shown (the file keeps none). A row already there stays as it is."""
    values = []
    for row in rows if rows is not None else file_rows():
        record = row.get("record") or {}
        stage_ms = record.get("stage_ms") or {}
        values.append(
            {
                "request_id": row["request_id"],
                "ts": _when(row) or sa.func.now(),
                "session_id": row.get("session_id"),
                "question": "" if row.get("text_removed") else record.get("question", ""),
                "route": record.get("route"),
                "language": record.get("language"),
                "decision": record.get("decision"),
                "error": record.get("error"),
                "cost_usd": record.get("cost_usd") or 0,
                "total_ms": sum(stage_ms.values()) if stage_ms else None,
                "earlier": row.get("earlier") or [],
                "record": record,
                "versions": row.get("versions") or sa.null(),
                "shown": sa.null(),
            }
        )
    added = 0
    with (engine or get_engine()).begin() as conn:  # row by row: sa.null() needs its own insert
        for value in values:
            insert = postgresql.insert(ask_log).values(**value).on_conflict_do_nothing()
            added += len(conn.execute(insert.returning(ask_log.c.request_id)).fetchall())
    return added
