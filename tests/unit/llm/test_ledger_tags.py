"""`ledger.tagged`: every call made under a tag, in the tasks it starts too, carries the tag in the
call log, and its cost is summed once. The test runner uses it for a question's whole cost."""

from __future__ import annotations

import asyncio
from pathlib import Path

from vedic.llm import ledger


def record(call_id: str, cost: float) -> ledger.CallRecord:
    return ledger.CallRecord(
        ts="2026-11-30T00:00:00+00:00",
        day="2026-11-30",
        call_id=call_id,
        attempt=1,
        provider="anthropic",
        model="invented-model",
        role="select",
        status="ok",
        cost_usd=cost,
    )


async def test_calls_under_a_tag_carry_it_also_from_the_tasks_they_start(tmp_path: Path) -> None:
    path = tmp_path / "calls.jsonl"

    async def support_check(call_id: str) -> None:
        ledger.append(record(call_id, 0.001), path)

    with ledger.tagged("run-q1"):
        ledger.append(record("c1", 0.002), path)
        await asyncio.gather(asyncio.create_task(support_check("c2")), support_check("c3"))
    ledger.append(record("c4", 0.5), path)  # another tab's call, outside the tag

    records, _ = ledger.read(path)
    assert [(r.call_id, r.tag) for r in records] == [
        ("c1", "run-q1"),
        ("c2", "run-q1"),
        ("c3", "run-q1"),
        ("c4", None),
    ]
    assert round(ledger.take_spent("run-q1"), 6) == 0.004
    assert ledger.take_spent("run-q1") == 0.0  # the sum is given once


def test_an_old_line_without_a_tag_still_reads(tmp_path: Path) -> None:
    path = tmp_path / "calls.jsonl"
    old = record("c0", 0.01).model_dump_json(exclude={"tag"})
    path.write_text(old + "\n", encoding="utf-8")
    records, broken = ledger.read(path)
    assert broken == 0 and records[0].tag is None
