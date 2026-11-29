"""Reads from the lib tables, for sessions B and C. They call these and write no SQL of their own
against lib (CLAUDE.md, ARCHITECTURE 4.1).

Every function takes a list of IDs and returns a dict keyed by ID. An ID that is not stored is
left out. The rows are frozen values. Pass `engine` only in tests; it defaults to the service's.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, Engine, select, true

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WorkNamesRow(_Frozen):
    """A work's names for a reference. Same fields as `vedic.answer.references.WorkNames`."""

    work_id: str
    title: str
    author: str | None = None


class MantraTextRow(_Frozen):
    """A mantra's text and pada, as stored: NFC, cleaned."""

    mantra_id: str
    veda: str
    text: str
    text_accented: str
    pada: str
    pada_accented: str


class PassageRow(_Frozen):
    """A passage as stored: always the record text from start to end."""

    passage_id: str
    record_id: str
    mantra_id: str
    work_id: str
    lang: str
    sections: list[str]
    text: str


def passages_by_ids(
    passage_ids: Sequence[str], engine: Engine | None = None
) -> dict[str, PassageRow]:
    """The given passages, for the source and exact-quote checks."""
    if not passage_ids:
        return {}
    p = lib.passages
    stmt = select(
        p.c.passage_id, p.c.record_id, p.c.mantra_id, p.c.work_id, p.c.lang, p.c.sections, p.c.text
    ).where(p.c.passage_id.in_(list(set(passage_ids))))
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt).all()
    return {row.passage_id: PassageRow(**row._asdict()) for row in rows}


Scope = Literal["mini", "full"]


class IndexPassageRow(PassageRow):
    """A passage for the keyword and dense index builds."""

    veda: str


class LookupMantraRow(_Frozen):
    """A mantra for the exact lookup: plain text and pada, and its same-text group."""

    mantra_id: str
    text: str
    pada: str
    group_id: str


def _in_scope(scope: Scope) -> ColumnElement[bool]:
    """Mini: only the mantras marked `in_mini` (task A1.6). Full: everything."""
    if scope == "full":
        return true()
    if scope == "mini":
        return lib.mantras.c.in_mini.is_(True)
    raise ValueError(f"scope must be 'mini' or 'full', not {scope!r}")


def searched_passages_for_mantras(
    mantra_ids: Sequence[str], scope: Scope = "full", engine: Engine | None = None
) -> list[PassageRow]:
    """The searched passages of the given mantras, in work, record and passage order."""
    if not mantra_ids:
        return []
    p, m = lib.passages, lib.mantras
    stmt = (
        select(
            p.c.passage_id,
            p.c.record_id,
            p.c.mantra_id,
            p.c.work_id,
            p.c.lang,
            p.c.sections,
            p.c.text,
        )
        .join(m, m.c.mantra_id == p.c.mantra_id)
        .where(p.c.mantra_id.in_(list(set(mantra_ids))), p.c.searched, _in_scope(scope))
        .order_by(p.c.work_id, p.c.record_id, p.c.ordinal)
    )
    with (engine or get_engine()).connect() as conn:
        return [PassageRow(**row._asdict()) for row in conn.execute(stmt).all()]


def searched_passages(
    scope: Scope = "full", batch_size: int = 2000, engine: Engine | None = None
) -> Iterator[list[IndexPassageRow]]:
    """Every searched passage of a scope, in batches, in passage_id order. Each batch is read
    in its own short query, so a long index build holds no transaction open."""
    p, m = lib.passages, lib.mantras
    columns = (
        p.c.passage_id,
        p.c.record_id,
        p.c.mantra_id,
        p.c.work_id,
        p.c.lang,
        p.c.sections,
        p.c.text,
        p.c.veda,
    )
    after = ""
    while True:
        stmt = (
            select(*columns)
            .join(m, m.c.mantra_id == p.c.mantra_id)
            .where(p.c.searched, _in_scope(scope), p.c.passage_id > after)
            .order_by(p.c.passage_id)
            .limit(batch_size)
        )
        with (engine or get_engine()).connect() as conn:
            batch = [IndexPassageRow(**row._asdict()) for row in conn.execute(stmt).all()]
        if not batch:
            return
        yield batch
        after = batch[-1].passage_id


def mantras_for_lookup(
    scope: Scope = "full", engine: Engine | None = None
) -> list[LookupMantraRow]:
    """Every mantra of a scope, for the exact lookup index, ordered by Veda name and reference."""
    m = lib.mantras
    stmt = (
        select(m.c.mantra_id, m.c.text, m.c.pada, m.c.group_id)
        .where(_in_scope(scope))
        .order_by(m.c.veda, m.c.seq)
    )
    with (engine or get_engine()).connect() as conn:
        return [LookupMantraRow(**row._asdict()) for row in conn.execute(stmt).all()]


def works_by_ids(work_ids: Sequence[str], engine: Engine | None = None) -> dict[str, WorkNamesRow]:
    """Names of the given works: the display title, and the author when the society's list
    has given one."""
    if not work_ids:
        return {}
    w = lib.works
    stmt = select(w.c.work_id, w.c.display_title, w.c.display_author).where(
        w.c.work_id.in_(list(set(work_ids)))
    )
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt).all()
    return {
        row.work_id: WorkNamesRow(
            work_id=row.work_id, title=row.display_title, author=row.display_author
        )
        for row in rows
    }


def mantras_by_ids(
    mantra_ids: Sequence[str], engine: Engine | None = None
) -> dict[str, MantraTextRow]:
    """Text and pada of the given mantras, with and without accents."""
    if not mantra_ids:
        return {}
    m = lib.mantras
    stmt = select(
        m.c.mantra_id, m.c.veda, m.c.text, m.c.text_accented, m.c.pada, m.c.pada_accented
    ).where(m.c.mantra_id.in_(list(set(mantra_ids))))
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt).all()
    return {row.mantra_id: MantraTextRow(**row._asdict()) for row in rows}
