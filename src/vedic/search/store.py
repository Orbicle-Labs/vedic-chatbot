"""The `PassageStore` over session A's read functions in `vedic.db.lib_read`.

A's functions are plain database calls, so they run in a worker thread and never hold up the
event loop of the service.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from vedic.contracts.models import Passage
from vedic.db import lib_read
from vedic.db.lib_read import PassageRow, Scope


def to_passage(row: PassageRow) -> Passage:
    return Passage(
        passage_id=row.passage_id,
        record_id=row.record_id,
        mantra_id=row.mantra_id,
        work_id=row.work_id,
        lang=row.lang,
        sections=list(row.sections),
        text=row.text,
    )


class DbPassageStore:
    def __init__(self, scope: Scope = "full") -> None:
        self.scope: Scope = scope

    async def passages(self, passage_ids: Sequence[str]) -> dict[str, Passage]:
        rows = await asyncio.to_thread(lib_read.passages_by_ids, list(passage_ids))
        return {passage_id: to_passage(row) for passage_id, row in rows.items()}

    async def passages_of_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[Passage]]:
        rows = await asyncio.to_thread(
            lib_read.searched_passages_for_mantras, list(mantra_ids), self.scope
        )
        grouped: dict[str, list[Passage]] = {}
        for row in rows:
            grouped.setdefault(row.mantra_id, []).append(to_passage(row))
        return grouped

    async def twins(self, passage_ids: Sequence[str]) -> dict[str, list[Passage]]:
        rows = await asyncio.to_thread(lib_read.twin_passages, list(passage_ids), self.scope)
        return {pid: [to_passage(row) for row in found] for pid, found in rows.items()}

    async def same_text_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[str]]:
        # Any Veda; passages_of_mantras then keeps only the mantras of this scope.
        return await asyncio.to_thread(lib_read.same_text_mantras, list(mantra_ids))
