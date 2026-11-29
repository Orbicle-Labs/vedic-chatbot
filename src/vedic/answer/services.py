"""The answer pipeline's live services: session A's read functions and session B's search,
wired into `Services` (tasks C1.5 and C2.5).

    services = await build_services("mini")
    async for event in answer_question(question, request_id=..., services=services): ...

The service builds this once at start and reuses it for every question.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from sqlalchemy import Engine

from vedic.answer.family import ReadSettings
from vedic.answer.pipeline import Services
from vedic.answer.references import WorkNames
from vedic.answer.understand import reference_finder
from vedic.contracts.models import Passage
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.search.build import build_search, exact_index


def _passage(row: lib_read.PassageRow) -> Passage:
    return Passage(
        passage_id=row.passage_id,
        record_id=row.record_id,
        mantra_id=row.mantra_id,
        work_id=row.work_id,
        lang=row.lang,
        sections=list(row.sections),
        text=row.text,
    )


class DbLibrary:
    """The special paths' `Library`, over session A's `vedic.db.lib_read`."""

    def __init__(self, scope: Scope, engine: Engine | None = None) -> None:
        self.scope = scope
        self.engine = engine

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        rows = lib_read.searched_passages_for_mantras(mantra_ids, self.scope, self.engine)
        return [_passage(row) for row in rows]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        rows = lib_read.works_for_mantra(mantra_id, self.engine)
        return [WorkNames(work_id=r.work_id, title=r.title, author=r.author) for r in rows]


def db_works(work_ids: Sequence[str], engine: Engine | None = None) -> dict[str, WorkNames]:
    """The works lookup for references, over `works_by_ids`."""
    rows = lib_read.works_by_ids(work_ids, engine)
    return {
        work_id: WorkNames(work_id=row.work_id, title=row.title, author=row.author)
        for work_id, row in rows.items()
    }


async def build_services(scope: Scope) -> Services:
    """Session B's retriever and selector, the reference finder over the mantra table, the
    works table, the library, and the read settings of config/pipeline.yaml, for one scope
    ("mini" or "full")."""
    search = await build_search(scope)
    index = await asyncio.to_thread(exact_index, scope)
    return Services(
        retriever=search.retriever,
        selector=search.selector,
        works=db_works,
        find_references=reference_finder(index),
        library=DbLibrary(scope),
        read=ReadSettings.from_pipeline(),
    )
