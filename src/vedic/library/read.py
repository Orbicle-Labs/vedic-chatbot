"""Reading the library at answer time. The answer pipeline depends on the `Library`
protocol only, so tests give it `MemoryLibrary` and the service gives it `PostgresLibrary`."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.contracts import Mantra, Record, RecordField, Role, Work


class Library(Protocol):
    async def records(
        self, mantra_ids: Sequence[str], *, searched_only: bool = True
    ) -> dict[str, list[Record]]:
        """Each mantra's commentary records, with their fields, in a stable order."""
        ...

    async def works(self) -> dict[str, Work]: ...

    async def mantras(self, mantra_ids: Sequence[str]) -> dict[str, Mantra]: ...


class MemoryLibrary:
    def __init__(
        self, mantras: Iterable[Mantra], works: Iterable[Work], records: Iterable[Record]
    ) -> None:
        self._mantras = {mantra.mantra_id: mantra for mantra in mantras}
        self._works = {work.work_id: work for work in works}
        self._records: dict[str, list[Record]] = defaultdict(list)
        self._searched: set[str] = set()
        for record in records:
            self._records[record.mantra_id].append(record)

    async def records(
        self, mantra_ids: Sequence[str], *, searched_only: bool = True
    ) -> dict[str, list[Record]]:
        return {m: list(self._records.get(m, [])) for m in mantra_ids}

    async def works(self) -> dict[str, Work]:
        return dict(self._works)

    async def mantras(self, mantra_ids: Sequence[str]) -> dict[str, Mantra]:
        return {m: self._mantras[m] for m in mantra_ids if m in self._mantras}


_RECORDS = text(
    """
    SELECT r.record_id, r.work_id, r.mantra_id, r.lang,
           f.field_no, f.role, f.lang, f.column_name, f.text
    FROM lib.records r
    JOIN lib.fields f ON f.record_id = r.record_id
    WHERE r.mantra_id = ANY(:ids) AND (r.searched OR NOT :searched_only)
    ORDER BY r.mantra_id, r.work_id, r.occurrence, f.field_no
    """
)
_WORKS = text("SELECT work_id, title, lang FROM lib.works")
_MANTRAS = text(
    """
    SELECT mantra_id, veda, ref, text, text_accented, pada, devata, rishi, chhanda
    FROM lib.mantras WHERE mantra_id = ANY(:ids)
    """
)


class PostgresLibrary:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._works: dict[str, Work] | None = None

    async def records(
        self, mantra_ids: Sequence[str], *, searched_only: bool = True
    ) -> dict[str, list[Record]]:
        out: dict[str, list[Record]] = {m: [] for m in mantra_ids}
        if not mantra_ids:
            return out
        async with self.engine.connect() as connection:
            rows = await connection.execute(
                _RECORDS, {"ids": list(mantra_ids), "searched_only": searched_only}
            )
            grouped: dict[str, tuple[str, str, str, list[RecordField]]] = {}
            for record_id, work_id, mantra_id, lang, field_no, role, f_lang, column, body in rows:
                if record_id not in grouped:
                    grouped[record_id] = (work_id, mantra_id, lang, [])
                grouped[record_id][3].append(
                    RecordField(
                        field_no=field_no, role=Role(role), lang=f_lang, column=column, text=body
                    )
                )
        for record_id, (work_id, mantra_id, lang, fields) in grouped.items():
            out[mantra_id].append(
                Record(
                    record_id=record_id,
                    work_id=work_id,
                    mantra_id=mantra_id,
                    lang=lang,
                    fields=tuple(fields),
                )
            )
        return out

    async def works(self) -> dict[str, Work]:
        if self._works is None:
            async with self.engine.connect() as connection:
                rows = await connection.execute(_WORKS)
                self._works = {w: Work(work_id=w, title=t, lang=lang) for w, t, lang in rows}
        return dict(self._works)

    async def mantras(self, mantra_ids: Sequence[str]) -> dict[str, Mantra]:
        if not mantra_ids:
            return {}
        async with self.engine.connect() as connection:
            rows = await connection.execute(_MANTRAS, {"ids": list(mantra_ids)})
            return {
                row[0]: Mantra(
                    mantra_id=row[0],
                    veda=row[1],
                    ref=row[2],
                    text=row[3],
                    text_accented=row[4],
                    pada=row[5],
                    devata=row[6],
                    rishi=row[7],
                    chhanda=row[8],
                )
                for row in rows
            }
