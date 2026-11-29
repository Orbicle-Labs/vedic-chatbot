"""Building passages from the stored records. Task A1.4.

    uv run vedic lib passages

Reads each record and its sections from lib, cuts it with `vedic.library.passages`, and stores
the passages. Only a record that names one mantra and has text gets passages. A record whose
passages have not changed is left alone, so a second run changes nothing and keeps every ID.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import Connection, Engine, and_, delete, exists, select

from vedic.db import lib_tables as lib
from vedic.db import lib_write
from vedic.library.passages import cut_passages
from vedic.library.records import RecordText, Section

Row = dict[str, Any]


def passage_rows(
    record_id: str,
    mantra_id: str,
    work_id: str,
    text: str,
    sections: Iterable[Section],
    work_searched: bool,
    searched_languages: frozenset[str],
) -> list[Row]:
    """The passage rows of one record, numbered from 1 in text order."""
    record = RecordText(text, tuple(sorted(sections, key=lambda s: s.start)))
    for section in record.sections:
        if not 0 <= section.start < section.end <= len(text):
            raise ValueError(f"{record_id}: section {section.column!r} lies outside the text")
    veda = mantra_id.split("/", 1)[0]
    return [
        {
            "record_id": record_id,
            "ordinal": ordinal,
            "passage_id": cut.passage_id,
            "work_id": work_id,
            "mantra_id": mantra_id,
            "veda": veda,
            "lang": cut.lang,
            "start_pos": cut.start,
            "end_pos": cut.end,
            "sections": list(cut.sections),
            "text": cut.text,
            "searched": work_searched and cut.lang in searched_languages,
        }
        for ordinal, cut in enumerate(cut_passages(record_id, record), start=1)
    ]


def _work_passages(
    conn: Connection, work_id: str, searched: bool, languages: frozenset[str]
) -> tuple[list[str], list[Row]]:
    r, s = lib.records, lib.sections
    records = conn.execute(
        select(r.c.record_id, r.c.mantra_id, r.c.text).where(
            r.c.work_id == work_id, r.c.mantra_id.is_not(None), r.c.text != ""
        )
    ).all()
    sections: dict[str, list[Section]] = defaultdict(list)
    stored = conn.execute(
        select(s.c.record_id, s.c.column_name, s.c.lang, s.c.start_pos, s.c.end_pos)
        .join(r, r.c.record_id == s.c.record_id)
        .where(r.c.work_id == work_id)
    ).all()
    for row in stored:
        sections[row.record_id].append(
            Section(row.column_name, row.lang, row.start_pos, row.end_pos)
        )
    rows: list[Row] = []
    for record in records:
        rows += passage_rows(
            record.record_id,
            record.mantra_id,
            work_id,
            record.text,
            sections[record.record_id],
            searched,
            languages,
        )
    return [record.record_id for record in records], rows


def run_passages(engine: Engine, searched_languages: frozenset[str]) -> Counter[str]:
    """Cut every record into passages, in one transaction. Returns counts only."""
    counts: Counter[str] = Counter()
    w, r, p = lib.works, lib.records, lib.passages
    with engine.begin() as conn:
        works: Sequence[Any] = conn.execute(
            select(w.c.work_id, w.c.searched).order_by(w.c.work_id)
        ).all()
        for work in works:
            record_ids, rows = _work_passages(conn, work.work_id, work.searched, searched_languages)
            counts["records"] += len(record_ids)
            counts["passages"] += len(rows)
            counts["searched"] += sum(1 for row in rows if row["searched"])
            counts["records_changed"] += lib_write.replace_changed(
                conn, "passages", record_ids, rows
            )
        # A record that lost its mantra or its text loses its passages.
        qualifies = exists().where(
            and_(r.c.record_id == p.c.record_id, r.c.mantra_id.is_not(None), r.c.text != "")
        )
        counts["passages_removed"] = conn.execute(delete(p).where(~qualifies)).rowcount
    return counts
