"""Retention and the audit check on the local database (D3.4). Needs Postgres with migration
0007: never in CI.

    uv run pytest -m data tests/integration/ops

Every row here is invented, written in 1999 under IDs that start with "test-keep-", so a cutoff
of 2000-01-01 reaches these rows only. They are removed again at the end.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa

from vedic.answer.pipeline import AskRecord
from vedic.core.database import get_engine
from vedic.ops import audit, auditcheck, retention

pytestmark = pytest.mark.data

PREFIX = "test-keep-"
OLD = datetime(1999, 1, 1, tzinfo=UTC)
CUTOFF = datetime(2000, 1, 1, tzinfo=UTC)


@pytest.fixture
def engine() -> Iterator[sa.Engine]:
    engine = get_engine()
    yield engine
    with engine.begin() as conn:
        conn.execute(sa.delete(audit.ask_log).where(audit.ask_log.c.request_id.like(f"{PREFIX}%")))
        conn.execute(
            sa.delete(audit.feedback).where(audit.feedback.c.request_id.like(f"{PREFIX}%"))
        )


def ask(engine: sa.Engine, name: str) -> None:
    request_id = f"{PREFIX}{name}"
    record = AskRecord(
        request_id=request_id,
        question=f"An invented question {name}?",
        forms=("an invented form",),
        standalone_question="An invented standalone question?",
        selected_ids=("p1",),
        decision="answered",
    )
    audit.write_ask(
        request_id,
        "s1",
        [{"question": "An invented earlier question?", "answer": "x"}],
        record,
        shown={"sentences": [{"text": "An invented shown sentence."}]},
        engine=engine,
    )
    with engine.begin() as conn:
        conn.execute(
            sa.update(audit.ask_log).where(audit.ask_log.c.request_id == request_id).values(ts=OLD)
        )


def report(engine: sa.Engine, name: str, *, handled: bool) -> None:
    with engine.begin() as conn:
        conn.execute(
            sa.insert(audit.feedback).values(
                ts=OLD,
                request_id=f"{PREFIX}{name}",
                kind="wrong",
                note="An invented note.",
                status="handled" if handled else "open",
                handled_at=OLD if handled else None,
            )
        )


def row(engine: sa.Engine, name: str) -> sa.Row[tuple[object, ...]]:
    with engine.connect() as conn:
        return conn.execute(
            sa.select(audit.ask_log).where(audit.ask_log.c.request_id == f"{PREFIX}{name}")
        ).one()


def test_old_text_is_removed_except_while_its_report_is_open(engine: sa.Engine) -> None:
    for name in ("plain", "reported", "handled"):
        ask(engine, name)
    report(engine, "reported", handled=False)
    report(engine, "handled", handled=True)

    questions, kept, notes = retention.count_db(CUTOFF, engine=engine)
    assert (questions, kept, notes) == (3, 1, 1)
    assert retention.apply_db(CUTOFF, engine=engine) == (2, 1)

    for name in ("plain", "handled"):
        done = row(engine, name)
        assert done.question == "" and done.earlier == [] and done.shown is None
        assert done.record["question"] == "" and done.record["forms"] == []
        assert done.record["selected_ids"] == ["p1"] and done.decision == "answered"
        assert done.versions["git"]
        AskRecord.model_validate(done.record)  # the record still loads
    kept_row = row(engine, "reported")
    assert kept_row.question == "An invented question reported?" and kept_row.shown is not None
    with engine.connect() as conn:
        notes_left = conn.execute(
            sa.select(audit.feedback.c.status, audit.feedback.c.note).where(
                audit.feedback.c.request_id.like(f"{PREFIX}%")
            )
        ).all()
    assert sorted(notes_left) == [("handled", None), ("open", "An invented note.")]
    assert retention.apply_db(CUTOFF, engine=engine) == (0, 0)  # twice removes nothing more


def test_the_audit_check_finds_rows_only_in_the_file_and_loads_them(
    engine: sa.Engine, tmp_path: Path
) -> None:
    path = tmp_path / "ask_log.jsonl"
    record = AskRecord(request_id=f"{PREFIX}file", question="An invented question?")
    line = {
        "ts": OLD.isoformat(),
        "request_id": f"{PREFIX}file",
        "session_id": "s1",
        "earlier": [],
        "record": record.model_dump(mode="json"),
        "versions": {"git": "abc", "app": "0", "config_sha": "x"},
    }
    path.write_text(json.dumps(line) + "\n", encoding="utf-8")
    report(engine, "nowhere", handled=False)

    found = auditcheck.check(OLD, path=path, engine=engine)
    assert f"{PREFIX}file" in found.file_only
    with engine.connect() as conn:
        report_id = conn.execute(
            sa.select(audit.feedback.c.id).where(audit.feedback.c.request_id == f"{PREFIX}nowhere")
        ).scalar_one()
    assert report_id in found.reports_without_row

    assert auditcheck.load_file(auditcheck.file_rows(path), engine=engine) == 1
    assert auditcheck.load_file(auditcheck.file_rows(path), engine=engine) == 0  # once only
    loaded = row(engine, "file")
    assert loaded.ts == OLD and loaded.versions["git"] == "abc" and loaded.shown is None
    assert f"{PREFIX}file" not in auditcheck.check(OLD, path=path, engine=engine).file_only
