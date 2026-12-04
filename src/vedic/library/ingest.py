"""Ingest: the Excel export into the lib tables. Task A1.2.

    uv run vedic lib ingest

The row builders here are pure functions over sheets that `vedic.library.excel` has read.
`run_ingest` reads the files, builds the rows and writes them with `vedic.db.lib_write`, which
leaves a stored row alone when it has not changed. So a second run over the same export
changes nothing. Nothing is deleted here: a fresh export is task A2.8.

Every row of every work becomes a record, in every language. A row whose reference names no
single mantra keeps its Excel row as its ID (`<work_id>|row/<excel row>|1`), has no mantra
and gets no passages.

An anthology row whose reference exists in two Vedas gets its mantra from its own text (D-70,
A3.2): when it quotes one of the two mantras whole, or holds `MIN_OWN_WORDS` words that only one
of them has and none that only the other has. It keeps its row ID, since nothing is deleted
here and a work holds one record per Excel row, and it counts its occurrence after the work's
other records of that mantra, so their IDs never move.
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy import Engine

from vedic.core.config import REPO_ROOT, load_config
from vedic.core.ids import content_hash, mantra_id, record_id
from vedic.db import lib_write
from vedic.library.clean import clean_cell, is_filler
from vedic.library.excel import ExcelFile, Sheet, file_sha256, list_files, read_sheet
from vedic.library.lists import pada_forms, word_key
from vedic.library.mantras import mantra_key
from vedic.library.records import record_text
from vedic.library.refs import parse_ref, ref_text, vedas_for
from vedic.library.shifted import SHIFTED_KIND, DetailCells, shifted_mantras
from vedic.library.tables import REF_COLUMN, Tables, Veda, Work

Row = dict[str, Any]

VEDA_ORDER: dict[str, int] = {"rig": 0, "sama": 1, "yajur": 2, "atharva": 3}
# Detail columns of the mantra tables, and the field each one fills.
DETAIL_FIELDS: dict[str, str] = {
    "Devata": "deity",
    "Rishi": "seer",
    "Chhanda": "metre",
    "Chhand": "metre",
    "Swara": "swara",
}


@dataclass(frozen=True)
class Scope:
    """The part of config/app.yaml that decides which works are searched."""

    searched_languages: frozenset[str]
    excluded_works: frozenset[str]

    @classmethod
    def from_config(cls) -> Scope:
        scope = load_config("app")["scope"]
        return cls(frozenset(scope["searched_languages"]), frozenset(scope["excluded_works"]))


def display_title(work_id: str) -> str:
    """The file name with a space before each capital that follows a small letter."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", work_id)


def mantra_rows(veda: Veda, sheet: Sheet, tables: Tables) -> list[Row]:
    """One row per mantra of one mantra table, in reference order, with `seq` from 1.

    `group_id` is set later by `with_groups`, over all four tables.
    """
    names = tables.mantra_columns
    spec = tables.mantra_tables[veda]
    unknown = [column for column in spec.details if column not in DETAIL_FIELDS]
    if unknown:
        raise ValueError(f"{veda} mantra table: no field for detail columns {unknown}")
    rows: list[Row] = []
    seen: set[str] = set()
    for sheet_row in sheet.rows:
        parts = parse_ref(sheet_row.cells[REF_COLUMN])
        if parts is None:
            raise ValueError(f"{veda} mantra table, Excel row {sheet_row.excel_row}: no reference")
        mid = mantra_id(veda, parts)
        if mid in seen:
            raise ValueError(f"{veda} mantra table, Excel row {sheet_row.excel_row}: {mid} twice")
        seen.add(mid)
        text = clean_cell(sheet_row.cells[names.text], plain=True)
        row: Row = {
            "mantra_id": mid,
            "veda": veda,
            "ref_parts": list(parts),
            "excel_row": sheet_row.excel_row,
            "text": text,
            "text_accented": clean_cell(sheet_row.cells[names.text_accented]),
            "pada": clean_cell(sheet_row.cells[names.pada], plain=True),
            "pada_accented": clean_cell(sheet_row.cells[names.pada_accented]),
            "deity": None,
            "seer": None,
            "metre": None,
            "swara": None,
            "text_key": mantra_key(text),
            "in_mini": False,
        }
        for column in spec.details:
            row[DETAIL_FIELDS[column]] = clean_cell(sheet_row.cells[column]) or None
        rows.append(row)
    rows.sort(key=lambda row: row["ref_parts"])
    return [{**row, "seq": seq} for seq, row in enumerate(rows, start=1)]


def with_groups(rows: Iterable[Row]) -> list[Row]:
    """Set `group_id`: the first mantra with the same text_key, in Veda order and then by
    reference. A mantra whose text no other mantra shares is its own group."""
    ordered = sorted(rows, key=lambda row: (VEDA_ORDER[row["veda"]], row["seq"]))
    first: dict[str, str] = {}
    out: list[Row] = []
    for row in ordered:
        key = row["text_key"]
        group = first.setdefault(key, row["mantra_id"]) if key else row["mantra_id"]
        out.append({**row, "group_id": group})
    return out


def work_row(work: Work, sheet: Sheet, sha256: str, scope: Scope) -> Row:
    excluded = work.exclude_reason is not None or work.work_id in scope.excluded_works
    return {
        "work_id": work.work_id,
        "veda": work.veda,
        "lang": work.lang,
        "files": list(work.files),
        "file_sha256": sha256,
        "data_rows": len(sheet.rows),
        "display_title": display_title(work.work_id),
        "display_author": None,
        "status": "excluded" if excluded else "pending",
        "exclude_reason": work.exclude_reason,
        "searched": not excluded and work.lang in scope.searched_languages,
        "twin_work_id": work.twin,
        "series_id": work.series,
        "series_order": work.series_order,
    }


MIN_OWN_WORDS = 3  # words that only one mantra has, which name an anthology row's mantra
MIN_WORD = 3  # characters of a word's key: shorter words say nothing
_DEVANAGARI_WORD = re.compile(r"[\u0900-\u097f\u1cd0-\u1cff\ua8e0-\ua8ff]+")


@dataclass(frozen=True)
class MantraWords:
    """What an anthology row's own text is matched on: a mantra's key and its words."""

    text_key: str
    words: frozenset[str]


def mantra_words(mantras: Iterable[Row]) -> dict[str, MantraWords]:
    """The key and the words of every mantra: its pada forms and the words of its text."""
    found: dict[str, MantraWords] = {}
    for row in mantras:
        words = {word_key(form) for form in pada_forms(row["pada"] or "")}
        words |= {word_key(word) for word in _DEVANAGARI_WORD.findall(row["text"] or "")}
        found[row["mantra_id"]] = MantraWords(
            row["text_key"], frozenset(word for word in words if len(word) >= MIN_WORD)
        )
    return found


def named_by_text(
    cells: Mapping[str, str], hits: Sequence[str], mantras: Mapping[str, MantraWords]
) -> str | None:
    """The one of `hits` that a row's own text names, or None (D-70, A3.2)."""
    text = " ".join(clean_cell(value) for value in cells.values())
    key = mantra_key(text)
    whole = [hit for hit in hits if mantras[hit].text_key and mantras[hit].text_key in key]
    if whole:
        return whole[0] if len(whole) == 1 else None
    row_words = {word_key(word) for word in _DEVANAGARI_WORD.findall(text)}
    own = {
        hit: len(
            row_words.intersection(
                mantras[hit].words.difference(
                    *(mantras[other].words for other in hits if other != hit)
                )
            )
        )
        for hit in hits
    }
    named = [hit for hit in hits if own[hit] >= MIN_OWN_WORDS]
    touched = [hit for hit in hits if own[hit]]
    return named[0] if len(named) == 1 and len(touched) == 1 else None


def _hits(work: Work, parts: tuple[int, ...] | None, mantra_ids: Container[str]) -> list[str]:
    """The mantras a reference may name in this work."""
    if parts is None:
        return []
    vedas: Sequence[str] = vedas_for(parts) if work.veda == "multi" else (work.veda,)
    return [hit for hit in (f"{veda}/{ref_text(parts)}" for veda in vedas) if hit in mantra_ids]


def record_rows(
    work: Work,
    sheet: Sheet,
    mantra_ids: Container[str],
    mantras: Mapping[str, MantraWords] | None = None,
) -> list[Row]:
    """One row per Excel row of a work, in sheet order."""
    return records_and_sections(work, sheet, mantra_ids, mantras)[0]


def records_and_sections(
    work: Work,
    sheet: Sheet,
    mantra_ids: Container[str],
    mantras: Mapping[str, MantraWords] | None = None,
) -> tuple[list[Row], list[Row]]:
    """The record rows of a work, and the section rows of those that have text: one per
    commentary column, with its language and its place in the record text. With `mantras`,
    an anthology row whose reference exists in two Vedas gets the mantra its own text names."""
    occurrences: Counter[str] = Counter()
    rows: list[Row] = []
    sections: list[Row] = []
    by_text: list[tuple[Row, str]] = []  # anthology rows and the mantra their text names
    for sheet_row in sheet.rows:
        ref_cell = sheet_row.cells[REF_COLUMN]
        hits = _hits(work, parse_ref(ref_cell), mantra_ids)
        mid = hits[0] if len(hits) == 1 else None
        named = None
        if len(hits) > 1 and mantras is not None:
            named = named_by_text(sheet_row.cells, hits, mantras)
        flags: list[str] = []
        if mid is None:
            rid, occurrence = record_id(work.work_id, f"row/{sheet_row.excel_row}"), 1
            if named is None:
                flags.append("no_single_mantra")
        else:
            occurrences[mid] += 1
            occurrence = occurrences[mid]
            rid = record_id(work.work_id, mid, occurrence)
            if occurrence > 1:
                flags.append("repeated_reference")
        record = record_text(sheet_row.cells, work)
        text = record.text if record else ""
        if not text and any(is_filler(sheet_row.cells[column]) for column in work.commentary):
            flags.append("filler_only")
        details = {
            column: value
            for column in work.details
            if (value := clean_cell(sheet_row.cells[column]))
        }
        rows.append(
            {
                "record_id": rid,
                "work_id": work.work_id,
                "mantra_id": mid,
                "occurrence": occurrence,
                "excel_row": sheet_row.excel_row,
                "ref_cell": ref_cell,
                "text": text,
                "text_hash": content_hash(text),
                "details": details,
                "flags": flags,
            }
        )
        if named is not None:
            by_text.append((rows[-1], named))
        for ordinal, section in enumerate(record.sections if record else (), start=1):
            sections.append(
                {
                    "record_id": rid,
                    "ordinal": ordinal,
                    "column_name": section.column,
                    "lang": section.lang,
                    "start_pos": section.start,
                    "end_pos": section.end,
                }
            )
    for row, named in by_text:  # after every other record of the mantra, so no ID moves
        occurrences[named] += 1
        row["mantra_id"], row["occurrence"] = named, occurrences[named]
        if row["occurrence"] > 1:
            row["flags"].append("repeated_reference")
    return rows, sections


CELL_LIMIT = 32_767  # Excel's longest cell. A cell this long was probably cut
YAJUR_EXTRA_ROWS = ("25/47", "25/48")
YAJUR_EXTRA_DETAIL = (
    "1,976 rows against the usual 1,975: the mantra text of 25/47 already holds the first words "
    "of 25/48, and the pada text numbers them 47 and 48. One mantra is probably split into two "
    "rows. To confirm with the society."
)


def _issue(work_id: str | None, kind: str, excel_row: int, ref_cell: str, **more: Any) -> Row:
    return {
        "kind": kind,
        "work_id": work_id,
        "mantra_table": more.get("mantra_table"),
        "excel_row": excel_row,
        "ref_cell": ref_cell,
        "column_name": more.get("column_name", REF_COLUMN),
        "record_id": more.get("record_id"),
        "detail": more.get("detail", ""),
    }


def issue_rows(
    work: Work, sheet: Sheet, records: Sequence[Row], mantra_ids: Container[str]
) -> list[Row]:
    """The data issues of one work. Ported from issues() in legacy/c2/C/data_issues.py, plus
    the rows that hold only filler, which C2 counted in its audit and not in that file. An
    anthology row stays an issue when its own text named its mantra, and its detail says so."""
    record_of = {record["excel_row"]: record["record_id"] for record in records}
    mantra_of = {record["excel_row"]: record["mantra_id"] for record in records}
    rows: list[Row] = []
    by_ref: dict[str, list[int]] = {}
    for sheet_row in sheet.rows:
        excel_row, ref_cell = sheet_row.excel_row, sheet_row.cells[REF_COLUMN]
        found = {"record_id": record_of.get(excel_row)}
        parts = parse_ref(ref_cell)
        if parts is None:
            detail = "the reference cell is not of the form n/n/n"
            rows.append(
                _issue(
                    work.work_id,
                    "unreadable_reference",
                    excel_row,
                    ref_cell,
                    detail=detail,
                    **found,
                )
            )
        else:
            ref = ref_text(parts)
            by_ref.setdefault(ref, []).append(excel_row)
            vedas: Sequence[str] = vedas_for(parts) if work.veda == "multi" else (work.veda,)
            hits = [veda for veda in vedas if f"{veda}/{ref}" in mantra_ids]
            if len(hits) > 1:
                detail = "anthology row; the reference exists in both " + " and ".join(hits)
                if mantra_of.get(excel_row):
                    detail += f"; the row's own text names {mantra_of[excel_row]} (D-70)"
                rows.append(
                    _issue(
                        work.work_id, "unclear_veda", excel_row, ref_cell, detail=detail, **found
                    )
                )
            elif not hits:
                detail = f"no mantra with this reference in the {'/'.join(vedas)} mantra table"
                rows.append(
                    _issue(
                        work.work_id, "verse_missing", excel_row, ref_cell, detail=detail, **found
                    )
                )
        for column, value in sheet_row.cells.items():
            if len(value) >= CELL_LIMIT:
                detail = "the cell holds exactly 32,767 characters, Excel's limit: probably cut"
                rows.append(
                    _issue(
                        work.work_id,
                        "cell_cut_at_32767",
                        excel_row,
                        ref_cell,
                        column_name=column,
                        detail=detail,
                        **found,
                    )
                )
    for excel_rows in by_ref.values():
        if len(excel_rows) > 1:
            detail = "the same reference on Excel rows " + ", ".join(map(str, excel_rows))
            for excel_row in excel_rows:
                ref_cell = next(r.cells[REF_COLUMN] for r in sheet.rows if r.excel_row == excel_row)
                rows.append(
                    _issue(
                        work.work_id,
                        "duplicate_reference_in_work",
                        excel_row,
                        ref_cell,
                        detail=detail,
                        record_id=record_of.get(excel_row),
                    )
                )
    for record in records:
        if "filler_only" in record["flags"]:
            detail = "every commentary cell is empty or holds filler such as 'missing'"
            rows.append(
                _issue(
                    work.work_id,
                    "filler_only",
                    record["excel_row"],
                    record["ref_cell"],
                    column_name=None,
                    detail=detail,
                    record_id=record["record_id"],
                )
            )
    return rows


def mantra_table_issues(veda: Veda, sheet: Sheet, tables: Tables) -> list[Row]:
    """Issues in a mantra table. C2 found one: Yajurveda 25/47 and 25/48."""
    if veda != "yajur":
        return []
    rows: list[Row] = []
    for sheet_row in sheet.rows:
        parts = parse_ref(sheet_row.cells[REF_COLUMN])
        if parts is not None and ref_text(parts) in YAJUR_EXTRA_ROWS:
            rows.append(
                _issue(
                    None,
                    "yajurveda_extra_row",
                    sheet_row.excel_row,
                    sheet_row.cells[REF_COLUMN],
                    mantra_table="yajur",
                    column_name=tables.mantra_columns.text,
                    detail=YAJUR_EXTRA_DETAIL,
                )
            )
    return rows


def shifted_issues(mantras: Sequence[Row]) -> list[Row]:
    """One issue per mantra left out of the name lists (D-59, widened by D-66 on #224)."""
    cells = [DetailCells(m["mantra_id"], m["seer"], m["deity"], m["metre"]) for m in mantras]
    shifted = shifted_mantras(cells)
    return [
        _issue(
            None,
            SHIFTED_KIND,
            row["excel_row"],
            ref_text(tuple(row["ref_parts"])),
            mantra_table=row["veda"],
            column_name=None,
            detail=shifted[row["mantra_id"]],
        )
        for row in sorted(mantras, key=lambda row: (row["veda"], row["excel_row"]))
        if row["mantra_id"] in shifted
    ]


def check_files(files: Sequence[ExcelFile], tables: Tables) -> None:
    """The export must hold exactly the files the column map names."""
    mantra = {f.name for f in files if f.kind == "mantra"}
    works = {f.name: f for f in files if f.kind == "work"}
    problems: list[str] = []
    if mantra != set(tables.mantra_tables):
        problems.append(f"mantra tables found {sorted(mantra)}")
    for name in sorted(set(works) ^ set(tables.works)):
        problems.append(f"{name}: in the export or in config/tables.yaml, not in both")
    for name, found in works.items():
        if name in tables.works and found.copies != tables.works[name].files:
            problems.append(f"{name}: copies differ from config/tables.yaml")
    if problems:
        raise ValueError("the export does not match config/tables.yaml: " + "; ".join(problems))


@dataclass
class Summary:
    run_id: int = 0
    built: Counter[str] = field(default_factory=Counter)
    changed: Counter[str] = field(default_factory=Counter)
    flags: Counter[str] = field(default_factory=Counter)
    issues: Counter[str] = field(default_factory=Counter)

    def lines(self) -> list[str]:
        out = [f"ingest run {self.run_id}"]
        for table in ("mantras", "works", "records", "sections", "data_issues"):
            built, changed = self.built[table], self.changed[table]
            out.append(f"  {table}: {built:,} in the export, {changed:,} new or changed")
        for name, counter in (("record flags", self.flags), ("issue kinds", self.issues)):
            out.append(f"  {name}: " + ", ".join(f"{k} {v:,}" for k, v in sorted(counter.items())))
        return out

    def counts(self) -> dict[str, Any]:
        return {
            "built": dict(self.built),
            "changed": dict(self.changed),
            "flags": dict(self.flags),
            "issues": dict(self.issues),
        }


def _code_commit() -> str | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return done.stdout.strip() or None


def keep_for_mini(record: Row, work: Row, mini: frozenset[str]) -> bool:
    """A record belongs to the mini library when its mantra is on the list and its work is
    searched (Hindi, Sanskrit or English, and not excluded): DATA_SCOPE section 6."""
    return bool(work["searched"]) and record["mantra_id"] in mini


def run_ingest(
    data_dir: Path,
    tables: Tables,
    engine: Engine,
    scope: Scope,
    library: Literal["full", "mini"] = "full",
) -> Summary:
    """Load the export. One transaction for the data; the run row records the outcome.

    Every mantra and every work is stored either way, and `in_mini` marks the mantras of the
    mini library. `library="mini"` stores only the records of those mantras in searched works.
    """
    mini = frozenset(tables.mini_library)
    if library == "mini" and not mini:
        raise ValueError("config/tables.yaml has no mini_library yet (issue #34)")
    files = list_files(data_dir)
    check_files(files, tables)
    hashes: Mapping[str, str] = {
        copy: file_sha256(data_dir / copy) for found in files for copy in found.copies
    }
    summary = Summary()
    with engine.begin() as conn:
        summary.run_id = lib_write.start_run(conn, dict(hashes), _code_commit())
    try:
        with engine.begin() as conn:
            mantras: list[Row] = []
            issues: list[Row] = []
            for found in files:
                if found.kind == "mantra":
                    veda = cast(Veda, found.name)
                    sheet = read_sheet(found.path)
                    mantras += mantra_rows(veda, sheet, tables)
                    issues += mantra_table_issues(veda, sheet, tables)
            mantras = [{**row, "in_mini": row["mantra_id"] in mini} for row in with_groups(mantras)]
            issues += shifted_issues(mantras)
            summary.built["mantras"] = len(mantras)
            summary.changed["mantras"] = lib_write.upsert(conn, "mantras", mantras, summary.run_id)
            known = {row["mantra_id"] for row in mantras}
            words = mantra_words(mantras)
            del mantras

            work_files = {found.name: found for found in files if found.kind == "work"}
            for work in tables.works_in_load_order():  # a twin is stored before its partner
                found = work_files[work.work_id]
                sheet = read_sheet(found.path)
                row = work_row(work, sheet, hashes[found.copies[0]], scope)
                summary.built["works"] += 1
                summary.changed["works"] += lib_write.upsert(conn, "works", [row], summary.run_id)
                records, sections = records_and_sections(work, sheet, known, words)
                found_issues = issue_rows(work, sheet, records, known)
                if library == "mini":
                    records = [r for r in records if keep_for_mini(r, row, mini)]
                    kept = {r["record_id"] for r in records}
                    sections = [s for s in sections if s["record_id"] in kept]
                    found_issues = [i for i in found_issues if i["record_id"] in kept]
                summary.built["records"] += len(records)
                for record in records:
                    summary.flags.update(record["flags"])
                summary.changed["records"] += lib_write.upsert(
                    conn, "records", records, summary.run_id
                )
                summary.built["sections"] += len(sections)
                summary.changed["sections"] += lib_write.replace_changed(
                    conn, "sections", [r["record_id"] for r in records], sections
                )
                issues += found_issues

            summary.built["data_issues"] = len(issues)
            summary.issues.update(issue["kind"] for issue in issues)
            summary.changed["data_issues"] = lib_write.upsert_issues(conn, issues, summary.run_id)
    except Exception:
        with engine.begin() as conn:
            lib_write.finish_run(conn, summary.run_id, "failed", summary.counts())
        raise
    with engine.begin() as conn:
        lib_write.finish_run(conn, summary.run_id, "done", summary.counts())
    return summary
