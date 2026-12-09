"""The call log counted by status, role and question: to tell a provider's limits from the
hardware after a load test (D-d, 9 Dec). Numbers, labels and IDs only, never text. Free.

A provider that is at its limit answers `rate_limit` (429) or `overloaded` (529, Gemini's 503);
a call that waited too long ends `timeout`. Each is an attempt in the log, and the call is asked
again (vedic.llm.retry), so a call can have several attempts. A call `failed` when its last
attempt is not ok: then the question's step failed, as the visitor saw it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from typing import Any

from vedic.llm.ledger import CallRecord


def when(text: str) -> datetime:
    """An ISO time; one with no zone is UTC, as the call log's own."""
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _p(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def _usd(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def chosen(
    records: Sequence[CallRecord],
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    tags: Collection[str] | None = None,
) -> list[CallRecord]:
    """The attempts in [since, until) and, given tags, of those questions only."""
    kept: list[CallRecord] = []
    for record in records:
        at = when(record.ts)
        if since is not None and at < since:
            continue
        if until is not None and at >= until:
            continue
        if tags is not None and record.tag not in tags:
            continue
        kept.append(record)
    return kept


def count(records: Sequence[CallRecord]) -> dict[str, Any]:
    """What the attempts say, in one body."""
    last: dict[str, CallRecord] = {}
    for record in records:
        if record.call_id not in last or record.attempt >= last[record.call_id].attempt:
            last[record.call_id] = record
    by_role: dict[str, Counter[str]] = defaultdict(Counter)
    took: dict[str, list[float]] = defaultdict(list)
    for record in records:
        by_role[f"{record.provider}/{record.role or '-'}"][record.status] += 1
        if record.status == "ok":
            took[f"{record.provider}/{record.role or '-'}"].append(record.duration_ms / 1000)
    per_question: dict[str, float] = defaultdict(float)
    for record in records:
        if record.tag:
            per_question[record.tag] += record.cost_usd
    costs = list(per_question.values())
    return {
        "attempts": len(records),
        "calls": len(last),
        "statuses": dict(sorted(Counter(r.status for r in records).items())),
        "asked_again": sum(1 for r in last.values() if r.attempt > 1),
        "failed_calls": dict(
            sorted(Counter(r.status for r in last.values() if r.status != "ok").items())
        ),
        "errors": dict(sorted(Counter(r.error for r in records if r.error).items())),
        "by_role": {role: dict(sorted(c.items())) for role, c in sorted(by_role.items())},
        "seconds_ok": {
            role: {"p50": _p(values, 0.5), "p95": _p(values, 0.95), "n": len(values)}
            for role, values in sorted(took.items())
        },
        "cost_usd": round(sum(r.cost_usd for r in records), 6),
        "cost_unknown": sum(1 for r in records if not r.cost_complete),
        "questions": len(per_question),
        "question_usd": {
            "mean": round(sum(costs) / len(costs), 6) if costs else None,
            "p95": _usd(_p(costs, 0.95)),
            "max": _usd(max(costs) if costs else None),
        },
    }
