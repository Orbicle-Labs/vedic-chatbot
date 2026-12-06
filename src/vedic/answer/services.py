"""The answer pipeline's live services: session A's read functions and session B's search,
wired into `Services` (tasks C1.5 and C2.5).

    services = await build_services("mini")
    async for event in answer_question(question, request_id=..., services=services): ...

The service builds this once at start and reuses it for every question.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

from qdrant_client import AsyncQdrantClient
from sqlalchemy import Engine

from vedic.answer.collect import DeepSettings
from vedic.answer.lists import ListFinder, StoredRow, list_finder
from vedic.answer.pipeline import Services
from vedic.answer.quoted import QuoteFinder, quote_finder
from vedic.answer.references import WorkNames
from vedic.answer.summary import SummarySettings
from vedic.answer.understand import reference_finder
from vedic.contracts.models import Passage
from vedic.core.config import get_settings, load_config
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.search.build import SearchService, build_search, exact_index
from vedic.search.family import family_settings
from vedic.search.lists import ListKind, parse_list_request
from vedic.search.retriever import DENSE_ARMS
from vedic.search.themes import topic_finder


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


class DbDictionary:
    """C2.5's `Dictionary`, over session A's `lib_read.word_meaning_passages` (#342). Off in
    `build_services` until a measured run turns it on (C's log, 4 Dec): a run sets it."""

    def __init__(self, scope: Scope, engine: Engine | None = None) -> None:
        self.scope = scope
        self.engine = engine

    def passages_for_word(self, key: str, mantra_ids: Sequence[str]) -> list[Passage]:
        rows = lib_read.word_meaning_passages(key, mantra_ids, self.scope, self.engine)
        return [_passage(row) for row in rows]


def db_works(work_ids: Sequence[str], engine: Engine | None = None) -> dict[str, WorkNames]:
    """The works lookup for references, over `works_by_ids`."""
    rows = lib_read.works_by_ids(work_ids, engine)
    return {
        work_id: WorkNames(work_id=row.work_id, title=row.title, author=row.author)
        for work_id, row in rows.items()
    }


def _rows(found: Any) -> list[StoredRow]:
    """Session A's answer as rows: one row today, a list of rows for a metre's family (D-58)
    from A's next change, and nothing when no name was found."""
    if found is None:
        return []
    if isinstance(found, list):
        return list(found)
    return [found]


def db_quote_finder(scope: Scope) -> QuoteFinder:
    """#382's guard over session B's exact index of the scope, for a run that builds its own.
    `build_services` wires the same guard over the index it builds anyway (D-76)."""
    return quote_finder(exact_index(scope))


def db_list_finder(scope: Scope) -> ListFinder:
    """Session B's list parser and session A's `mantras_listed` as the list route's finder."""

    def lookup(kind: ListKind, text: str) -> list[StoredRow]:
        return _rows(lib_read.mantras_listed(kind, text, scope))

    return list_finder(parse_list_request, lookup)


# The deep path for theme questions. It was off while `write_deep` had no room for its answer
# (cut off by thinking, 30 Nov); with D's 3da77ed a live theme question answered in 29.5 s.
# False sends a theme question down the normal path.
DEEP_PATH_ON = True


def dense_on(pipeline: Mapping[str, Any] | None = None) -> bool:
    """config/pipeline.yaml: whether any dense arm (`DENSE_ARMS`: the passages, the sets' questions
    since version 1, cards, translations) is enabled. Session B's build adds each one only when
    the scope's collection exists too, so a scope with no vectors runs without it."""
    config = load_config("pipeline") if pipeline is None else pipeline
    arms = config["arms"]
    return any(bool(arms.get(name, {}).get("enabled")) for name in sorted(DENSE_ARMS))


def support_check_on(pipeline: Mapping[str, Any] | None = None) -> bool:
    """config/pipeline.yaml `normal.support_check`, which must be true or false."""
    config = load_config("pipeline") if pipeline is None else pipeline
    value = config["normal"]["support_check"]
    if not isinstance(value, bool):
        raise ValueError(f"normal.support_check must be true or false, not {value!r}")
    return value


async def _search(scope: Scope) -> SearchService:
    """Session B's search with the dense arms when one is enabled. If Qdrant cannot be reached
    while the service is built, session B's `build_search` leaves the dense arms out, on its
    weights measured without them, and logs `dense_unavailable` (5d03599, #155): the exact
    and keyword arms can still answer. A measured run still refuses, because the arm is
    enabled and not wired (`Services.arms`). The client is this service's: it lives as long as
    the service when a dense arm uses it (the passages' or, since pipeline version 1, the sets'
    questions), and is closed at once when none was wired, whether the scope has no collection
    or Qdrant was down."""
    if not dense_on():
        return await build_search(scope)
    qdrant = AsyncQdrantClient(url=get_settings().qdrant_url)
    search = await build_search(scope, dense=True, qdrant=qdrant)
    if not DENSE_ARMS & set(search.arms):
        await qdrant.close()  # nothing of the service uses it
    return search


async def build_services(scope: Scope) -> Services:
    """Session B's retriever, selector and theme finder, the reference and list finders, the
    works table, the library, and the family and support-check settings of
    config/pipeline.yaml, for one scope ("mini" or "full")."""
    # The dense arm needs a Qdrant client and the scope's collection. It was never asked for
    # before 30 Nov, so every live run until then was keywords only (#144).
    search = await _search(scope)
    # B3.1 (#358): the theme finder reads every topic tag of the scope once, beside the exact
    # index. The planner picks no topic until session A's shortlist is wired (`Services.topics`,
    # #361), so the collect step does not ask it yet and no answer changes.
    index, tagged = await asyncio.gather(
        asyncio.to_thread(exact_index, scope), asyncio.to_thread(topic_finder, scope)
    )
    return Services(
        retriever=search.retriever,
        selector=search.selector,
        works=db_works,
        find_references=reference_finder(index),
        find_list=db_list_finder(scope),
        # #382's route guard, on since D-76: a question quoting one library mantra in
        # quotation marks finds no list and is not sent away, over the same exact index.
        find_quoted=quote_finder(index),
        # The mantra line above an answer (#137, M1), and a source for the step below.
        mantra_texts=lib_read.mantras_by_ids,
        # D-77: rule 6 covers the writer's own quotation marks. The marks come off a Devanagari
        # segment found word for word in no cited passage, cited mantra or the question.
        unquote_unfound=True,
        arms=tuple(search.arms),
        deep=DeepSettings.from_pipeline() if DEEP_PATH_ON else None,
        library=DbLibrary(scope),
        family=family_settings(),
        support_check=support_check_on(),
        topic_mantras=tagged,  # asked only for a deep plan's topics
        # D-78, the summary on top, is the lead's decision of 6 Dec. The switch is on in the code
        # on Brain's word, after C's trial on recorded answers (6 of 7 shown, all within 5.6 s);
        # the full path has not yet run on a machine. It reaches visitors only when the lead
        # updates the server. Measured runs turn it off (vedic.api.wiring.live_pipeline(
        # summary=False), as the eval runner asks). The way back, "summary off": summary=None.
        summary=SummarySettings(),
    )
