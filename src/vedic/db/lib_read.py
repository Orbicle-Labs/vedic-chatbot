"""Reads from the lib tables, for sessions B and C. They call these and write no SQL of their own
against lib (CLAUDE.md, ARCHITECTURE 4.1). `word_meaning_passages` also reads the dictionary
in kb.

Every function takes a list of IDs and returns a dict keyed by ID. An ID that is not stored is
left out. The rows are frozen values. Pass `engine` only in tests; it defaults to the service's.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from functools import lru_cache
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, Engine, case, exists, func, or_, select, text, true

from vedic.core.database import get_engine
from vedic.db import kb_tables as kb
from vedic.db import lib_tables as lib
from vedic.library.corrections import (
    SOURCE_WORK,
    Correction,
    KnownWords,
    corrections,
    known_words,
)
from vedic.library.lists import ListIndex, ListKind, MantraNames
from vedic.library.shifted import DetailCells, shifted_mantras


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WorkNamesRow(_Frozen):
    """A work's names for a reference, the fields of `vedic.answer.references.WorkNames`, and
    its twin: the same author's Sanskrit and Hindi work, either way round, as `twin_passages`
    joins them (#340). None for a work with no twin."""

    work_id: str
    title: str
    author: str | None = None
    twin: str | None = None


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
    """A mantra for the exact lookup: plain text, accented text and pada, and its same-text
    group. The accented text of most Yajurveda mantras is written in another spelling than
    the plain text, and some in another reading (#65), so it is keyed on its own."""

    mantra_id: str
    text: str
    pada: str
    group_id: str
    text_accented: str = ""  # always filled from the database; empty only in an older fake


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


def word_meaning_passages(
    key: str, mantra_ids: Sequence[str], scope: Scope = "full", engine: Engine | None = None
) -> list[PassageRow]:
    """The searched passages of the given mantras that hold a word-meaning entry (A2.2,
    `kb.word_meanings`, every profile) whose search key is exactly `key`. A passage holds an
    entry when it is cut from the entry's record and its span contains the entry's word_start.
    Make `key` as the dictionary does: `search_key(entry_key(word))`, from
    `vedic.knowledge.dictionary`.

    In the order of `mantra_ids`, then by record and passage, each passage once. A mantra
    outside the scope is left out. An empty key or no mantras gives an empty list, with no
    query (#342)."""
    if not key or not mantra_ids:
        return []
    p, m, e = lib.passages, lib.mantras, kb.word_meanings
    asked = list(dict.fromkeys(mantra_ids))
    holds = exists().where(
        e.c.record_id == p.c.record_id,
        e.c.search_key == key,
        e.c.word_start >= p.c.start_pos,
        e.c.word_start < p.c.end_pos,
    )
    stmt = (
        select(
            p.c.passage_id,
            p.c.record_id,
            p.c.mantra_id,
            p.c.work_id,
            p.c.lang,
            p.c.sections,
            p.c.text,
            p.c.ordinal,
        )
        .join(m, m.c.mantra_id == p.c.mantra_id)
        .where(p.c.mantra_id.in_(asked), p.c.searched, _in_scope(scope), holds)
    )
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt).all()
    place = {mantra_id: n for n, mantra_id in enumerate(asked)}
    # records by code point, not by the database's collation, so every laptop agrees
    rows = sorted(rows, key=lambda row: (place[row.mantra_id], row.record_id, row.ordinal))
    return [PassageRow(**{f: getattr(row, f) for f in PassageRow.model_fields}) for row in rows]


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
        select(m.c.mantra_id, m.c.text, m.c.text_accented, m.c.pada, m.c.group_id)
        .where(_in_scope(scope))
        .order_by(m.c.veda, m.c.seq)
    )
    with (engine or get_engine()).connect() as conn:
        return [LookupMantraRow(**row._asdict()) for row in conn.execute(stmt).all()]


class MantraWorkRow(_Frozen):
    """A work that comments on a mantra: it has a record with text for it."""

    work_id: str
    title: str
    author: str | None = None
    lang: str
    searched: bool


def same_text_mantras(
    mantra_ids: Sequence[str], engine: Engine | None = None
) -> dict[str, list[str]]:
    """For each given mantra, the other mantras with the same text, in any Veda, in Veda and
    reference order. A mantra whose text no other mantra shares gets an empty list."""
    if not mantra_ids:
        return {}
    stmt = text(
        "select m.mantra_id, o.mantra_id as other from lib.mantras m"
        " join lib.mantras o on o.group_id = m.group_id and o.mantra_id <> m.mantra_id"
        " where m.mantra_id = any(:ids)"
        " order by m.mantra_id,"
        " array_position(array['rig','sama','yajur','atharva'], o.veda), o.seq"
    )
    found: dict[str, list[str]] = {mid: [] for mid in set(mantra_ids)}
    with (engine or get_engine()).connect() as conn:
        known = set(
            conn.execute(
                select(lib.mantras.c.mantra_id).where(lib.mantras.c.mantra_id.in_(list(found)))
            ).scalars()
        )
        for row in conn.execute(stmt, {"ids": list(found)}).all():
            found[row.mantra_id].append(row.other)
    return {mid: others for mid, others in found.items() if mid in known}


def neighbours(
    mantra_ids: Sequence[str], engine: Engine | None = None
) -> dict[str, tuple[str | None, str | None]]:
    """For each given mantra, the one before and the one after it in its hymn: the same Veda
    and every reference part but the last. A Samaveda mantra's hymn is the whole Samaveda."""
    if not mantra_ids:
        return {}
    stmt = text(
        "select mantra_id, prev, next from ("
        " select mantra_id, lag(mantra_id) over w as prev, lead(mantra_id) over w as next"
        " from lib.mantras"
        " window w as (partition by veda, ref_parts[1:array_length(ref_parts, 1) - 1]"
        " order by seq)) h where mantra_id = any(:ids)"
    )
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt, {"ids": list(set(mantra_ids))}).all()
    return {row.mantra_id: (row.prev, row.next) for row in rows}


def works_for_mantra(mantra_id: str, engine: Engine | None = None) -> list[MantraWorkRow]:
    """The works that comment on a mantra, in every language, ordered by work_id. A work that
    is not in the list did not comment on it."""
    w, r = lib.works, lib.records
    stmt = (
        select(w.c.work_id, w.c.display_title, w.c.display_author, w.c.lang, w.c.searched)
        .where(
            w.c.work_id.in_(select(r.c.work_id).where(r.c.mantra_id == mantra_id, r.c.text != ""))
        )
        .order_by(w.c.work_id)
    )
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(stmt).all()
    return [
        MantraWorkRow(
            work_id=row.work_id,
            title=row.display_title,
            author=row.display_author,
            lang=row.lang,
            searched=row.searched,
        )
        for row in rows
    ]


def coverage_by_work(engine: Engine | None = None) -> dict[str, int]:
    """How many mantras each work comments on, counting records with text only."""
    r = lib.records
    stmt = (
        select(r.c.work_id, func.count(func.distinct(r.c.mantra_id)))
        .where(r.c.mantra_id.is_not(None), r.c.text != "")
        .group_by(r.c.work_id)
    )
    with (engine or get_engine()).connect() as conn:
        return {row[0]: int(row[1]) for row in conn.execute(stmt).all()}


def works_by_ids(work_ids: Sequence[str], engine: Engine | None = None) -> dict[str, WorkNamesRow]:
    """Names of the given works: the display title, and the author when the society's list
    has given one. With each, its twin either way round: the work it points to, or the work
    that points to it."""
    if not work_ids:
        return {}
    w = lib.works
    asked = list(set(work_ids))
    names = select(w.c.work_id, w.c.display_title, w.c.display_author).where(w.c.work_id.in_(asked))
    pairs = (
        select(w.c.work_id, w.c.twin_work_id)
        .where(
            w.c.twin_work_id.is_not(None),
            or_(w.c.work_id.in_(asked), w.c.twin_work_id.in_(asked)),
        )
        .order_by(w.c.work_id)
    )
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(names).all()
        twins = _twins(conn.execute(pairs).tuples().all())
    return {
        row.work_id: WorkNamesRow(
            work_id=row.work_id,
            title=row.display_title,
            author=row.display_author,
            twin=twins.get(row.work_id),
        )
        for row in rows
    }


def _twins(pairs: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Each work's twin, either way round, from (work_id, twin_work_id) pairs. The table points
    from a Sanskrit work to its Hindi twin, which points nowhere (`vedic.library.tables`). A
    work's own pointer comes first; if two works point to one, the first pair given wins."""
    found: dict[str, str] = {}
    for work, twin in pairs:
        found[work] = twin
        found.setdefault(twin, work)
    return found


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


class CommentaryRow(_Frozen):
    """A record with text on a mantra: one work's commentary on it, as it is cited."""

    record_id: str
    work_id: str
    lang: str
    searched: bool
    occurrence: int


def commentaries_for(
    mantra_ids: Sequence[str], scope: Scope = "full", engine: Engine | None = None
) -> dict[str, list[CommentaryRow]]:
    """Every commentary on each given mantra, in every language, ordered by work and
    occurrence (by code point, not by the database's collation, so every laptop agrees). A
    mantra that no work comments on gets an empty list; an unknown one is left out. With
    scope `mini`, only the mini library's mantras."""
    if not mantra_ids:
        return {}
    r, w, m = lib.records, lib.works, lib.mantras
    known_stmt = select(m.c.mantra_id).where(
        m.c.mantra_id.in_(list(set(mantra_ids))), _in_scope(scope)
    )
    stmt = (
        select(r.c.mantra_id, r.c.record_id, r.c.work_id, w.c.lang, w.c.searched, r.c.occurrence)
        .join(w, w.c.work_id == r.c.work_id)
        .join(m, m.c.mantra_id == r.c.mantra_id)
        .where(r.c.mantra_id.in_(list(set(mantra_ids))), r.c.text != "", _in_scope(scope))
    )
    with (engine or get_engine()).connect() as conn:
        found: dict[str, list[CommentaryRow]] = {
            mantra_id: [] for mantra_id in conn.execute(known_stmt).scalars()
        }
        for row in conn.execute(stmt).all():
            found[row.mantra_id].append(
                CommentaryRow(
                    record_id=row.record_id,
                    work_id=row.work_id,
                    lang=row.lang,
                    searched=row.searched,
                    occurrence=row.occurrence,
                )
            )
    return {
        mantra_id: sorted(rows, key=lambda row: (row.work_id, row.occurrence))
        for mantra_id, rows in found.items()
    }


def twin_passages(
    passage_ids: Sequence[str], scope: Scope = "full", engine: Engine | None = None
) -> dict[str, list[PassageRow]]:
    """For each given passage, the searched passages of its twin work on the same mantra, in
    record and passage order (ARCHITECTURE 4.6 and 7.4). A twin is the same author's Sanskrit
    and Hindi work, either way round. A passage whose work has no twin, or whose twin does
    not comment on that mantra, gets an empty list; an unknown passage is left out."""
    if not passage_ids:
        return {}
    stmt = text(
        "select p.passage_id as asked, t.passage_id, t.record_id, t.mantra_id, t.work_id,"
        " t.lang, t.sections, t.text"
        " from lib.passages p"
        " join lib.works w on w.work_id = p.work_id"
        " join lib.works tw on tw.work_id = w.twin_work_id or tw.twin_work_id = w.work_id"
        " join lib.passages t on t.work_id = tw.work_id and t.mantra_id = p.mantra_id"
        " join lib.mantras m on m.mantra_id = t.mantra_id"
        " where p.passage_id = any(:ids) and t.searched and (:full or m.in_mini)"
        " order by p.passage_id, t.record_id, t.ordinal"
    )
    known = select(lib.passages.c.passage_id).where(
        lib.passages.c.passage_id.in_(list(set(passage_ids)))
    )
    with (engine or get_engine()).connect() as conn:
        _in_scope(scope)  # refuses a wrong scope
        found: dict[str, list[PassageRow]] = {pid: [] for pid in conn.execute(known).scalars()}
        params = {"ids": list(set(passage_ids)), "full": scope == "full"}
        for row in conn.execute(stmt, params).all():
            fields = row._asdict()
            found[fields.pop("asked")].append(PassageRow(**fields))
    return found


def series_for(work_ids: Sequence[str], engine: Engine | None = None) -> dict[str, list[str]]:
    """For each given work, every work of its series in series order, itself included. A work
    in no series gets a list of itself; an unknown work is left out."""
    if not work_ids:
        return {}
    w = lib.works
    with (engine or get_engine()).connect() as conn:
        asked = conn.execute(
            select(w.c.work_id, w.c.series_id).where(w.c.work_id.in_(list(set(work_ids))))
        ).all()
        series_ids = {row.series_id for row in asked if row.series_id}
        members: dict[str, list[str]] = {}
        if series_ids:
            for row in conn.execute(
                select(w.c.series_id, w.c.work_id)
                .where(w.c.series_id.in_(series_ids))
                .order_by(w.c.series_id, w.c.series_order, w.c.work_id)
            ).all():
                members.setdefault(row.series_id, []).append(row.work_id)
    return {row.work_id: members.get(row.series_id, [row.work_id]) for row in asked}


class MantraListRow(_Frozen):
    """A list by code (D-54): the stored name found in the question, the words of the question
    that matched, and every mantra of the scope with that name."""

    kind: ListKind
    name: str  # the stored name, or for "word" the pada form, NFC, as shown in the reply
    typed: str  # the words of the question that matched, exactly as in the text
    mantra_ids: list[str]  # in Veda order (rig, sama, yajur, atharva), then by reference


@lru_cache(maxsize=4)
def list_index(engine: Engine, scope: Scope) -> ListIndex:
    """The index of names and pada forms for a scope, read once per process. A running
    service keeps it until it restarts, so restart it after a rebuild of the library.

    The left-out Atharvaveda mantras of D-59 and D-66 are found over the whole library,
    whatever the scope. Their seer, deity and metre cells are left out, except the fields that
    a second source confirms (D-70, `vedic.library.corrections`): those are listed with the
    corrected value."""
    _in_scope(scope)  # refuses a wrong scope before any read
    m = lib.mantras
    veda_order = case({"rig": 0, "sama": 1, "yajur": 2, "atharva": 3}, value=m.c.veda, else_=4)
    stmt = select(m.c.mantra_id, m.c.deity, m.c.seer, m.c.metre, m.c.pada, m.c.in_mini).order_by(
        veda_order, m.c.seq
    )
    with engine.connect() as conn:
        rows = conn.execute(stmt).all()
    cells = [DetailCells(r.mantra_id, r.seer, r.deity, r.metre) for r in rows]
    shifted = shifted_mantras(cells)
    known = known_words(c for c in cells if c.mantra_id not in shifted)
    fixed: dict[str, dict[str, str]] = {}
    for found in detail_corrections(engine, [r for r in rows if r.mantra_id in shifted], known):
        fixed.setdefault(found.mantra_id, {})[found.field] = found.value

    def names(r: ListedRow) -> MantraNames:
        if r.mantra_id in fixed:
            field = fixed[r.mantra_id]
            return MantraNames(
                r.mantra_id, field.get("deity"), field.get("seer"), field.get("metre"), r.pada
            )
        return MantraNames(r.mantra_id, r.deity, r.seer, r.metre, r.pada)

    return ListIndex(
        (names(r) for r in rows if scope == "full" or r.in_mini),
        left_out=frozenset(shifted.keys() - fixed.keys()),
    )


class DetailRow(Protocol):
    """A mantra's ID and its three cells as headed, as a database row or a named tuple has them."""

    @property
    def mantra_id(self) -> str: ...
    @property
    def seer(self) -> str | None: ...
    @property
    def deity(self) -> str | None: ...
    @property
    def metre(self) -> str | None: ...


class ListedRow(DetailRow, Protocol):
    @property
    def pada(self) -> str: ...


def detail_corrections(
    engine: Engine, mantras: Sequence[DetailRow], known: KnownWords
) -> list[Correction]:
    """The confirmed fields of the given left-out mantras (D-70, #283): each with the value
    moved from the society's cell and the record of `SOURCE_WORK` that confirms it. A mantra
    with no record there gets none. `known` holds the word keys of the stored names outside
    the left-out mantras. Computed from the stored rows each time; nothing stored."""
    if not mantras:
        return []
    r = lib.records
    stmt = (
        select(r.c.mantra_id, r.c.record_id, r.c.details)
        .where(r.c.work_id == SOURCE_WORK, r.c.mantra_id.in_([m.mantra_id for m in mantras]))
        .order_by(r.c.mantra_id, r.c.occurrence)
    )
    with engine.connect() as conn:
        source: dict[str, tuple[str, str]] = {}
        for row in conn.execute(stmt):
            source.setdefault(row.mantra_id, (" ".join(row.details.values()), row.record_id))
    return [
        found
        for m in mantras
        if m.mantra_id in source
        for found in corrections(
            DetailCells(m.mantra_id, m.seer, m.deity, m.metre), *source[m.mantra_id], known
        )
    ]


def mantras_listed(
    kind: ListKind, text: str, scope: Scope = "full", engine: Engine | None = None
) -> list[MantraListRow]:
    """The mantras of the deity, seer or metre named in `text`, or where the pada form in
    `text` occurs. `text` is the user's question: the stored name of that kind is found in
    it across spellings and scripts, the longest first. For "word", Devanagari only, with
    accents and the avagraha mark ignored. Empty when no stored name or form is in the text.

    A deity or a seer gives one row per stored form of the name found, each with only its own
    mantras: the form the question named first, then the most mantras first (D-71 point 11,
    #265). A metre gives one row, and a main metre (D-58) its own row first, then one row per
    stored variant that holds it, the most mantras first. A word gives one row. Every row
    carries the same `typed`. The left-out Atharvaveda mantras of D-59 and D-66 are in no
    deity, seer or metre row."""
    return [
        MantraListRow(kind=row.kind, name=row.name, typed=row.typed, mantra_ids=row.mantra_ids)
        for row in list_index(engine or get_engine(), scope).find(kind, text)
    ]
