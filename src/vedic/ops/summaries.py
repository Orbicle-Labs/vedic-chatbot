"""D-78 on the service: what the summary on top did, read from ops.ask_log. Counts and IDs only.

The lead runs `vedic ops summaries` on the server, where the audit rows are, and its output
can travel in a message: it prints no question, no statement and no summary text. For each
question the summary was due for, it gives the outcome (shown, late, failed, empty or
incomplete), the step's time, the sentences written and shown, the checks that dropped one,
the answer's whole time and cost, and two checks of the row itself:

    agrees      the summary in the record equals the one kept as shown (`ask_log.shown`), the
                one the page was sent; "gone" once retention has removed the text
    positions   every `rests_on` names a statement the visitor was shown
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from vedic.core.database import get_engine
from vedic.ops.audit import ask_log


@dataclass(frozen=True)
class SummaryRow:
    request_id: str
    outcome: str
    ms: int | None
    written: int
    shown: int
    dropped: Mapping[str, int] = field(default_factory=dict)
    total_ms: int | None = None
    cost_usd: float = 0.0
    agrees: str = "yes"  # yes, no, or gone (no text left to compare)
    positions: bool = True


def _sentences(value: Any) -> list[tuple[str, tuple[int, ...]]]:
    rows = value if isinstance(value, list) else []
    return [
        (str(row.get("text", "")), tuple(int(n) for n in row.get("rests_on") or ()))
        for row in rows
        if isinstance(row, Mapping)
    ]


def summary_row(
    request_id: str,
    record: Mapping[str, Any],
    shown: Mapping[str, Any] | None,
    *,
    total_ms: int | None = None,
    cost_usd: float = 0.0,
) -> SummaryRow | None:
    """One question's summary, or None when none was due for it."""
    outcome = record.get("summary_outcome")
    if outcome is None:
        return None
    recorded = _sentences(record.get("summary"))
    statements = len((shown or {}).get("sentences") or [])
    if shown is None:
        agrees = "gone"
    else:
        agrees = "yes" if _sentences(shown.get("summary")) == recorded else "no"
    positions = all(1 <= n <= statements for _, rests in recorded for n in rests) or (shown is None)
    return SummaryRow(
        request_id=request_id,
        outcome=str(outcome),
        ms=record.get("summary_ms"),
        written=int(record.get("summary_written") or 0),
        shown=len(recorded),
        dropped=dict(record.get("summary_dropped") or {}),
        total_ms=total_ms,
        cost_usd=cost_usd,
        agrees=agrees,
        positions=positions,
    )


def read(
    since: datetime, request_ids: Sequence[str] = (), *, engine: sa.Engine | None = None
) -> list[SummaryRow]:
    """The summaries of the questions asked since `since`, or of the named requests only."""
    query = sa.select(
        ask_log.c.request_id,
        ask_log.c.record,
        ask_log.c.shown,
        ask_log.c.total_ms,
        ask_log.c.cost_usd,
    ).order_by(ask_log.c.ts)
    if request_ids:
        query = query.where(ask_log.c.request_id.in_(list(request_ids)))
    else:
        query = query.where(ask_log.c.ts >= since)
    rows: list[SummaryRow] = []
    with (engine or get_engine()).connect() as conn:
        for request_id, record, shown, total_ms, cost in conn.execute(query):
            made = summary_row(
                request_id,
                record or {},
                shown,
                total_ms=total_ms,
                cost_usd=float(cost or 0.0),
            )
            if made is not None:
                rows.append(made)
    return rows


def totals(rows: Sequence[SummaryRow]) -> dict[str, Any]:
    outcomes = Counter(row.outcome for row in rows)
    dropped: Counter[str] = Counter()
    for row in rows:
        dropped.update(row.dropped)
    times = sorted(row.ms for row in rows if row.ms is not None)
    return {
        "due": len(rows),
        "outcomes": dict(sorted(outcomes.items())),
        "dropped": dict(sorted(dropped.items())),
        "ms_median": int(statistics.median(times)) if times else None,
        "ms_max": times[-1] if times else None,
        "disagree": sum(1 for row in rows if row.agrees == "no"),
        "bad_positions": sum(1 for row in rows if not row.positions),
    }
