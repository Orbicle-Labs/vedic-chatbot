"""The ops audit tables on the local database. Needs Postgres with migration 0003: never in CI.

    uv run pytest -m data tests/integration/ops

Every row here is invented, on the invented day 1999-01-01 or under IDs that start with
"test-audit-", and is removed again at the end.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
import sqlalchemy as sa

from vedic.answer.pipeline import AskRecord
from vedic.answer.understand import Turn
from vedic.core.database import get_engine
from vedic.llm import ledger
from vedic.llm.ledger import CallRecord
from vedic.ops import audit

pytestmark = pytest.mark.data

DAY = "1999-01-01"
DAY_DATE = date(1999, 1, 1)
PREFIX = "test-audit-"


@pytest.fixture
def engine() -> Iterator[sa.Engine]:
    engine = get_engine()
    yield engine
    with engine.begin() as conn:
        conn.execute(sa.delete(audit.ask_log).where(audit.ask_log.c.request_id.like(f"{PREFIX}%")))
        conn.execute(sa.delete(audit.llm_calls).where(audit.llm_calls.c.call_id.like(f"{PREFIX}%")))
        conn.execute(sa.delete(audit.spend_daily).where(audit.spend_daily.c.day == DAY_DATE))
        conn.execute(sa.delete(audit.jobs).where(audit.jobs.c.job_id.like(f"{PREFIX}%")))
        conn.execute(
            sa.delete(audit.feedback).where(audit.feedback.c.request_id.like(f"{PREFIX}%"))
        )


def test_a_question_row_holds_enough_to_replay_it(engine: sa.Engine) -> None:
    request_id = f"{PREFIX}q1"
    record = AskRecord(
        request_id=request_id,
        question="An invented follow-up?",
        candidate_ids=("p1", "p2"),
        selected_ids=("p1",),
        call_ids=("c1", "c2"),
        stage_ms={"understand": 400, "write": 900},
    )
    earlier = [Turn(question="An invented first question?", answer="An invented answer.")]
    audit.write_ask(request_id, "s1", earlier, record, engine=engine)
    audit.write_ask(request_id, "s1", earlier, record, engine=engine)  # once only
    with engine.connect() as conn:
        rows = (
            conn.execute(sa.select(audit.ask_log).where(audit.ask_log.c.request_id == request_id))
            .mappings()
            .all()
        )
    [row] = rows
    assert row["question"] == "An invented follow-up?"
    assert row["total_ms"] == 1300
    assert row["earlier"][0]["question"] == "An invented first question?"
    assert row["record"]["selected_ids"] == ["p1"] and row["record"]["call_ids"] == ["c1", "c2"]
    assert set(row["versions"]) == {"app", "git", "config_sha"}


def test_the_call_log_loads_once_and_spend_is_counted_per_day(
    engine: sa.Engine, tmp_path: Path
) -> None:
    path = tmp_path / "llm_calls.jsonl"
    for number, cost in enumerate((0.25, 0.5), start=1):
        record = CallRecord(
            ts=f"{DAY}T10:00:0{number}.000+00:00",
            day=DAY,
            call_id=f"{PREFIX}c{number}",
            attempt=1,
            provider="anthropic",
            model="model-h",
            status="ok",
            cost_usd=cost,
        )
        ledger.append(record, path)
    assert audit.load_calls(path, engine=engine) == 2
    assert audit.load_calls(path, engine=engine) == 0  # loading twice adds nothing
    with engine.connect() as conn:
        spend = (
            conn.execute(sa.select(audit.spend_daily).where(audit.spend_daily.c.day == DAY_DATE))
            .mappings()
            .one()
        )
    assert float(spend["cost_usd"]) == pytest.approx(0.75)
    assert spend["attempts"] == 2 and spend["cost_complete"] is True


def test_a_job_file_loads_and_updates(engine: sa.Engine, tmp_path: Path) -> None:
    job = {
        "job_id": f"{PREFIX}job1",
        "mode": "live",
        "role": "sets",
        "model": "model-h",
        "prompt": "sets/v1",
        "status": "submitted",
        "keys": ["k1", "k2"],
        "worst_usd": 0.5,
        "created": f"{DAY}T10:00:00+00:00",
    }
    (tmp_path / "job1.json").write_text(json.dumps(job), encoding="utf-8")
    assert audit.load_jobs(tmp_path, engine=engine) == 1
    job |= {"status": "fetched", "cost_usd": 0.1}
    (tmp_path / "job1.json").write_text(json.dumps(job), encoding="utf-8")
    audit.load_jobs(tmp_path, engine=engine)
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(audit.jobs).where(audit.jobs.c.job_id == job["job_id"]))
            .mappings()
            .one()
        )
    assert (row["status"], row["items"], row["kind"]) == ("fetched", 2, "messages")


def test_a_report_is_stored(engine: sa.Engine) -> None:
    new_id = audit.add_feedback(f"{PREFIX}q1", "wrong", note="An invented note.", engine=engine)
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(audit.feedback).where(audit.feedback.c.id == new_id))
            .mappings()
            .one()
        )
    assert (row["kind"], row["status"]) == ("wrong", "open")


def test_every_question_through_the_api_writes_its_row(engine: sa.Engine) -> None:
    from fastapi.testclient import TestClient

    from vedic.api import demo
    from vedic.api.app import app

    app.state.pipeline = demo.invented_pipeline
    try:
        response = TestClient(app).post(
            "/v1/ask", json={"question": demo.QUESTION, "session_id": "test-audit-session"}
        )
    finally:
        app.state.pipeline = None
    request_id = response.headers["x-request-id"]
    with engine.begin() as conn:
        row = (
            conn.execute(sa.select(audit.ask_log).where(audit.ask_log.c.request_id == request_id))
            .mappings()
            .one()
        )
        conn.execute(sa.delete(audit.ask_log).where(audit.ask_log.c.request_id == request_id))
    assert row["session_id"] == "test-audit-session"
    assert row["question"] == demo.QUESTION
    assert row["versions"]["git"] != ""
