"""The ops audit tables (task D1.3): the question log, the model calls, the jobs, spend per day
and the report button. Only session D's code writes the schema ops.

    record_question(...)   the API's audit row for each question (rule 11)
    load_calls()           the gateway's call log into ops.llm_calls and ops.spend_daily
    load_jobs()            the batch job files into ops.jobs
    add_feedback(...)      one report from the page

A question's row holds enough to replay it: the question, the earlier turns of its session,
the pipeline's record (route, forms, passages found and chosen, decision, the IDs of its model
calls, whose rows in ops.llm_calls name the model and prompt version) and the versions of the
app and its config. The gateway keeps writing its call log as one JSON line per attempt;
`load_calls` brings it in, and loading twice adds nothing twice.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlalchemy as sa
import structlog
from pydantic import BaseModel
from sqlalchemy.dialects import postgresql

from vedic import __version__
from vedic.core.config import CONFIG_DIR, REPO_ROOT
from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.llm import ledger
from vedic.ops import asklog

log = structlog.get_logger("vedic.ops")

metadata = sa.MetaData(schema="ops")
JSONB = postgresql.JSONB

ask_log = sa.Table(
    "ask_log",
    metadata,
    sa.Column("request_id", sa.Text, primary_key=True),
    sa.Column("ts", sa.DateTime(timezone=True)),
    sa.Column("session_id", sa.Text),
    sa.Column("question", sa.Text),
    sa.Column("route", sa.Text),
    sa.Column("language", sa.Text),
    sa.Column("decision", sa.Text),
    sa.Column("error", sa.Text),
    sa.Column("cost_usd", sa.Numeric(12, 6)),
    sa.Column("total_ms", sa.Integer),
    sa.Column("earlier", JSONB),
    sa.Column("record", JSONB),
    sa.Column("versions", JSONB),
    sa.Column("shown", JSONB),  # the answer as the visitor saw it (0007, D2.5)
)

llm_calls = sa.Table(
    "llm_calls",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True),
    *(
        sa.Column(name, kind)
        for name, kind in (
            ("ts", sa.DateTime(timezone=True)),
            ("day", sa.Date),
            ("call_id", sa.Text),
            ("attempt", sa.Integer),
            ("provider", sa.Text),
            ("model", sa.Text),
            ("role", sa.Text),
            ("prompt", sa.Text),
            ("prompt_sha", sa.Text),
            ("status", sa.Text),
            ("stop_reason", sa.Text),
            ("input_tokens", sa.Integer),
            ("output_tokens", sa.Integer),
            ("thinking_tokens", sa.Integer),
            ("cache_read_tokens", sa.Integer),
            ("cache_write_tokens", sa.Integer),
            ("items", sa.Integer),
            ("cost_usd", sa.Numeric(14, 8)),
            ("cost_complete", sa.Boolean),
            ("duration_ms", sa.Integer),
            ("request_id", sa.Text),
            ("error", sa.Text),
        )
    ),
)

jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("job_id", sa.Text, primary_key=True),
    *(
        sa.Column(name, kind)
        for name, kind in (
            ("provider", sa.Text),
            ("kind", sa.Text),
            ("mode", sa.Text),
            ("role", sa.Text),
            ("model", sa.Text),
            ("prompt", sa.Text),
            ("status", sa.Text),
            ("items", sa.Integer),
            ("worst_usd", sa.Numeric(14, 6)),
            ("cost_usd", sa.Numeric(14, 8)),
            ("cost_complete", sa.Boolean),
            ("counts", JSONB),
            ("created", sa.DateTime(timezone=True)),
            ("updated", sa.DateTime(timezone=True)),
        )
    ),
)

spend_daily = sa.Table(
    "spend_daily",
    metadata,
    sa.Column("day", sa.Date, primary_key=True),
    sa.Column("provider", sa.Text, primary_key=True),
    sa.Column("cost_usd", sa.Numeric(14, 8)),
    sa.Column("attempts", sa.Integer),
    sa.Column("cost_complete", sa.Boolean),
    sa.Column("updated", sa.DateTime(timezone=True)),
)

feedback = sa.Table(
    "feedback",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("ts", sa.DateTime(timezone=True)),
    sa.Column("request_id", sa.Text),
    sa.Column("session_id", sa.Text),
    sa.Column("kind", sa.Text),
    sa.Column("note", sa.Text),
    sa.Column("status", sa.Text),
    sa.Column("handled_at", sa.DateTime(timezone=True)),  # 0007: a reviewer acted on it
    sa.Column("handled_by", sa.Text),  # the reviewer's label
)

FEEDBACK_KINDS = ("wrong", "unclear", "offensive", "other")


@lru_cache(maxsize=1)
def versions() -> dict[str, str]:
    """What this answer ran on: the app, its Git commit, and a hash of the config files."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        commit = done.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    files = sorted(CONFIG_DIR.glob("*.yaml"))
    config = content_hash(*(path.read_text(encoding="utf-8") for path in files), length=16)
    return {"app": __version__, "git": commit, "config_sha": config}


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, BaseModel):
        dumped: dict[str, Any] = value.model_dump(mode="json")
        return dumped
    return dict(value)


def write_ask(
    request_id: str,
    session_id: str,
    earlier: Sequence[Any],
    record: Any,
    *,
    shown: dict[str, Any] | None = None,
    engine: sa.Engine | None = None,
) -> None:
    """One row per question. Writing the same request twice adds nothing. `shown` is the
    answer as the page drew it (vedic.api.shown), so a reported answer can be approved."""
    body = _as_dict(record)
    stage_ms = body.get("stage_ms") or {}
    row = {
        "request_id": request_id,
        "session_id": session_id,
        "question": body.get("question", ""),
        "route": body.get("route"),
        "language": body.get("language"),
        "decision": body.get("decision"),
        "error": body.get("error"),
        "cost_usd": body.get("cost_usd") or 0,
        "total_ms": sum(stage_ms.values()) if stage_ms else None,
        "earlier": [_as_dict(turn) for turn in earlier],
        "record": body,
        "versions": versions(),
        "shown": shown,
    }
    insert = postgresql.insert(ask_log).values(**row).on_conflict_do_nothing()
    with (engine or get_engine()).begin() as conn:
        conn.execute(insert)


def record_question(
    request_id: str,
    session_id: str,
    earlier: Sequence[Any],
    record: Any,
    shown: dict[str, Any] | None = None,
) -> None:
    """The API's audit writer. The row goes to ops.ask_log. If the database cannot take it,
    it goes to the question log file instead, so that no row is lost, and the error's class
    name is logged. The file keeps no shown answer: such a question cannot be approved."""
    try:
        write_ask(request_id, session_id, earlier, record, shown=shown)
    except Exception as error:
        log.error("ask_log_to_file", request_id=request_id, error=type(error).__name__)
        asklog.append(request_id, session_id, record, earlier=earlier, versions=versions())


def load_calls(path: Path | None = None, *, engine: sa.Engine | None = None) -> int:
    """Bring the call log into ops.llm_calls and recount ops.spend_daily for its days.
    Returns the number of new rows."""
    records, _ = ledger.read(path)
    if not records:
        return 0
    # The table has a column for every field the log had at migration 0003. A newer field,
    # such as `tag`, stays in the log until a migration adds its column.
    columns = set(llm_calls.c.keys())
    rows = [
        {k: v for k, v in record.model_dump().items() if k in columns}
        | {"ts": datetime.fromisoformat(record.ts), "day": date.fromisoformat(record.day)}
        for record in records
    ]
    insert = postgresql.insert(llm_calls).on_conflict_do_nothing(constraint="uq_llm_calls_attempt")
    days = sorted({date.fromisoformat(record.day) for record in records})
    with (engine or get_engine()).begin() as conn:
        added = conn.execute(insert.returning(llm_calls.c.id), rows).fetchall()
        _recount_days(conn, days)
    return len(added)


def _recount_days(conn: sa.Connection, days: Sequence[date]) -> None:
    for day in days:
        conn.execute(sa.delete(spend_daily).where(spend_daily.c.day == day))
        conn.execute(
            sa.insert(spend_daily).from_select(
                ["day", "provider", "cost_usd", "attempts", "cost_complete", "updated"],
                sa.select(
                    llm_calls.c.day,
                    llm_calls.c.provider,
                    sa.func.sum(llm_calls.c.cost_usd),
                    sa.func.count(),
                    sa.func.bool_and(llm_calls.c.cost_complete),
                    sa.func.now(),
                )
                .where(llm_calls.c.day == day)
                .group_by(llm_calls.c.day, llm_calls.c.provider),
            )
        )


def load_jobs(directory: Path | None = None, *, engine: sa.Engine | None = None) -> int:
    """Bring the batch job files into ops.jobs. A job seen again is updated."""
    folder = directory or ledger.jobs_dir()
    rows: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        embeddings = "dim" in job
        rows.append(
            {
                "job_id": job["job_id"],
                "provider": "google" if embeddings else "anthropic",
                "kind": "embeddings" if embeddings else "messages",
                "mode": job["mode"],
                "role": job.get("role"),
                "model": job["model"],
                "prompt": job.get("prompt"),
                "status": job["status"],
                "items": len(job["keys"]),
                "worst_usd": job["worst_usd"],
                "cost_usd": job.get("cost_usd", 0),
                "cost_complete": job.get("cost_complete", True),
                "counts": job.get("counts", {}),
                "created": datetime.fromisoformat(job["created"]),
            }
        )
    if not rows:
        return 0
    insert = postgresql.insert(jobs)
    upsert = insert.on_conflict_do_update(
        index_elements=[jobs.c.job_id],
        set_={
            name: insert.excluded[name]
            for name in ("status", "cost_usd", "cost_complete", "counts")
        }
        | {"updated": sa.func.now()},
    )
    with (engine or get_engine()).begin() as conn:
        conn.execute(upsert, rows)
    return len(rows)


def add_feedback(
    request_id: str,
    kind: str,
    *,
    session_id: str | None = None,
    note: str | None = None,
    engine: sa.Engine | None = None,
) -> int:
    """One report from the page. Returns its ID."""
    if kind not in FEEDBACK_KINDS:
        raise ValueError(f"feedback kind must be one of {', '.join(FEEDBACK_KINDS)}")
    statement = (
        sa.insert(feedback)
        .values(request_id=request_id, session_id=session_id, kind=kind, note=note)
        .returning(feedback.c.id)
    )
    with (engine or get_engine()).begin() as conn:
        new_id: int = conn.execute(statement).scalar_one()
    return new_id
