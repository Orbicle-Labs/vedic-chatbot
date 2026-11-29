"""Writing the library to Postgres and reading back what was built.

A build replaces the ``lib`` tables in one transaction, so a failed build leaves the last
good library in place. Rows go in with COPY. Vectors and other derived items live in ``kb``,
keyed by each record's text hash, so they survive a rebuild and are reused when the text
has not changed.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from sqlalchemy import Engine

from vedic.library.build import FieldRow, Issue, MantraRow, RecordRow, WorkResult, WorkRow

_MANTRA_COLUMNS = (
    "mantra_id, veda, ref, sort_key, text, text_accented, pada, pada_accented, devata, rishi,"
    " chhanda, swara, same_text_key, same_text_group, source_row"
)
_WORK_COLUMNS = "work_id, title, lang, vedas, source_files, content_hash, searched, records"
_RECORD_COLUMNS = (
    "record_id, work_id, mantra_id, occurrence, lang, searched, char_count, text_hash,"
    " source_file, source_row"
)
_FIELD_COLUMNS = "record_id, field_no, role, lang, column_name, text"
_ISSUE_COLUMNS = "kind, work_id, source_file, source_row, ref, detail"


@contextmanager
def _psycopg(engine: Engine) -> Iterator[psycopg.Connection[Any]]:
    raw = engine.raw_connection()
    try:
        connection = raw.driver_connection
        if not isinstance(connection, psycopg.Connection):
            raise TypeError("the library store needs the psycopg driver")
        yield connection
    finally:
        raw.close()


def last_fingerprint(engine: Engine) -> str | None:
    with _psycopg(engine) as connection:
        row = connection.execute(
            "SELECT fingerprint FROM lib.builds WHERE finished_at IS NOT NULL"
            " ORDER BY build_id DESC LIMIT 1"
        ).fetchone()
        connection.rollback()
    return str(row[0]) if row else None


def write_library(
    engine: Engine,
    *,
    fingerprint: str,
    mantras: list[MantraRow],
    mantra_issues: list[Issue],
    works: Iterable[WorkResult],
) -> dict[str, int]:
    """Replace the library with these rows. ``works`` may be a generator: each work is read
    and written in turn, so memory stays flat however large the export grows."""
    counts = {"mantras": len(mantras), "works": 0, "records": 0, "fields": 0, "issues": 0}
    with _psycopg(engine) as connection, connection.transaction():
        build_id = connection.execute(
            "INSERT INTO lib.builds (fingerprint) VALUES (%s) RETURNING build_id", (fingerprint,)
        ).fetchone()
        connection.execute(
            "TRUNCATE lib.fields, lib.records, lib.works, lib.mantras, lib.data_issues"
        )
        with connection.cursor() as cursor:
            _copy(cursor, "lib.mantras", _MANTRA_COLUMNS, (_mantra(m) for m in mantras))
            _copy(cursor, "lib.data_issues", _ISSUE_COLUMNS, (_issue(i) for i in mantra_issues))
            counts["issues"] += len(mantra_issues)
            for result in works:
                _copy(cursor, "lib.works", _WORK_COLUMNS, [_work(result.work)])
                _copy(cursor, "lib.records", _RECORD_COLUMNS, (_record(r) for r in result.records))
                _copy(cursor, "lib.fields", _FIELD_COLUMNS, (_field(f) for f in result.fields))
                _copy(cursor, "lib.data_issues", _ISSUE_COLUMNS, (_issue(i) for i in result.issues))
                counts["works"] += 1
                counts["records"] += len(result.records)
                counts["fields"] += len(result.fields)
                counts["issues"] += len(result.issues)
        connection.execute(
            "UPDATE lib.builds SET finished_at = now(), counts = %s WHERE build_id = %s",
            (json.dumps(counts), build_id[0] if build_id else None),
        )
    return counts


def _copy(
    cursor: psycopg.Cursor[Any], table: str, columns: str, rows: Iterable[tuple[Any, ...]]
) -> None:
    with cursor.copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def _mantra(m: MantraRow) -> tuple[Any, ...]:
    return (
        m.mantra_id, m.veda, m.ref, list(m.sort_key), m.text, m.text_accented, m.pada,
        m.pada_accented, m.devata, m.rishi, m.chhanda, m.swara, m.same_text_key,
        m.same_text_group, m.source_row,
    )  # fmt: skip


def _work(w: WorkRow) -> tuple[Any, ...]:
    return (
        w.work_id, w.title, w.lang, list(w.vedas), list(w.source_files), w.content_hash,
        w.searched, w.records,
    )  # fmt: skip


def _record(r: RecordRow) -> tuple[Any, ...]:
    return (
        r.record_id, r.work_id, r.mantra_id, r.occurrence, r.lang, r.searched, r.char_count,
        r.text_hash, r.source_file, r.source_row,
    )  # fmt: skip


def _field(f: FieldRow) -> tuple[Any, ...]:
    return (f.record_id, f.field_no, f.role, f.lang, f.column_name, f.text)


def _issue(i: Issue) -> tuple[Any, ...]:
    return (i.kind, i.work_id, i.source_file, i.source_row, i.ref, i.detail)
