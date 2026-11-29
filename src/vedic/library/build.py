"""From spreadsheets to library rows. Pure functions: no database and no file writes here.

The steps, for one export:

1. `mantras_from_sheet` turns each of the four mantra files into mantra rows, and
   `assign_same_text_groups` links mantras whose text is the same.
2. `discover_works` lists the commentary files. A work found in several Veda folders is an
   anthology, loaded once.
3. `column_plan` maps every column of a work to a role and a language from
   ``config/library.yaml``, and fails on a header it does not know.
4. `records_from_sheet` turns each row into one record with its fields. Rows that cannot be
   placed (no reference, unknown mantra, ambiguous Veda, empty, duplicate) become issues.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from vedic.core.ids import VEDAS, content_hash, mantra_id, mantra_sort_key, record_id
from vedic.core.text import clean_cell, same_text_key
from vedic.library.config import SKIP, LibraryConfig
from vedic.library.excel import Sheet, base_header, cell_str
from vedic.library.refs import norm_ref

# Bump when the rules in this module change, so the next build reloads everything.
BUILD_RULES_VERSION = 1


class UnknownColumnsError(ValueError):
    """A commentary file has a header that config/library.yaml does not map."""


# ---------------------------------------------------------------- rows


@dataclass(frozen=True, slots=True)
class MantraRow:
    mantra_id: str
    veda: str
    ref: str
    sort_key: tuple[int, ...]
    text: str
    text_accented: str | None
    pada: str | None
    pada_accented: str | None
    devata: str | None
    rishi: str | None
    chhanda: str | None
    swara: str | None
    same_text_key: str
    same_text_group: str
    source_row: int


@dataclass(frozen=True, slots=True)
class FieldRow:
    record_id: str
    field_no: int
    role: str
    lang: str
    column_name: str
    text: str


@dataclass(frozen=True, slots=True)
class RecordRow:
    record_id: str
    work_id: str
    mantra_id: str
    occurrence: int
    lang: str
    searched: bool
    char_count: int
    text_hash: str
    source_file: str
    source_row: int


@dataclass(frozen=True, slots=True)
class WorkRow:
    work_id: str
    title: str
    lang: str
    vedas: tuple[str, ...]
    source_files: tuple[str, ...]
    content_hash: str
    searched: bool
    records: int


@dataclass(frozen=True, slots=True)
class Issue:
    kind: str
    source_file: str
    work_id: str | None = None
    source_row: int | None = None
    ref: str | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class WorkSource:
    """One commentary work and the files it was found in (several for an anthology)."""

    work_id: str
    files: tuple[str, ...]  # relative to the data folder, in folder order
    vedas: tuple[str, ...]

    @property
    def is_anthology(self) -> bool:
        return len(self.vedas) > 1


@dataclass(frozen=True, slots=True)
class ColumnPlan:
    index: int
    header: str
    role: str
    lang: str
    drop_cell: re.Pattern[str] | None = None


@dataclass
class WorkResult:
    work: WorkRow
    records: list[RecordRow] = field(default_factory=list)
    fields: list[FieldRow] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


# ---------------------------------------------------------------- mantras


def _optional(value: object) -> str | None:
    return clean_cell(value) or None


def mantras_from_sheet(
    veda: str, sheet: Sheet, config: LibraryConfig, source_file: str
) -> tuple[list[MantraRow], list[Issue]]:
    columns = config.samhitas.columns
    index = {name: sheet.header.index(name) for name in sheet.header}
    missing = [name for name in (columns.ref, columns.text) if name not in index]
    if missing:
        raise ValueError(f"{source_file}: missing columns {missing}")

    def get(row: list[object], name: str) -> object:
        position = index.get(name)
        return row[position] if position is not None else None

    mantras: list[MantraRow] = []
    issues: list[Issue] = []
    seen: set[str] = set()
    for offset, row in enumerate(sheet.rows):
        excel_row = offset + 2
        raw_ref = cell_str(get(row, columns.ref))
        ref = norm_ref(raw_ref)
        if not ref:
            issues.append(Issue("bad_ref", source_file, source_row=excel_row, ref=raw_ref[:60]))
            continue
        try:
            identifier = mantra_id(veda, [int(part) for part in ref.split("/")])
        except ValueError as error:
            issues.append(Issue("bad_ref", source_file, None, excel_row, ref, str(error)))
            continue
        if identifier in seen:
            issues.append(Issue("duplicate_mantra", source_file, None, excel_row, ref))
            continue
        seen.add(identifier)
        text = clean_cell(get(row, columns.text))
        _, parts = mantra_sort_key(identifier)
        mantras.append(
            MantraRow(
                mantra_id=identifier,
                veda=veda,
                ref=ref,
                sort_key=(VEDAS.index(veda), *parts),
                text=text,
                text_accented=_optional(get(row, columns.text_accented)),
                pada=_optional(get(row, columns.pada)),
                pada_accented=_optional(get(row, columns.pada_accented)),
                devata=_optional(get(row, columns.devata)),
                rishi=_optional(get(row, columns.rishi)),
                chhanda=_optional(get(row, columns.chhanda)),
                swara=_optional(get(row, columns.swara)),
                same_text_key=same_text_key(text),
                same_text_group=identifier,
                source_row=excel_row,
            )
        )
    return mantras, issues


def assign_same_text_groups(mantras: Iterable[MantraRow]) -> list[MantraRow]:
    """Mantras with the same text share a group, named after the first in library order."""
    ordered = sorted(mantras, key=lambda mantra: mantra.sort_key)
    first: dict[str, str] = {}
    out: list[MantraRow] = []
    for mantra in ordered:
        key = mantra.same_text_key
        if key and key not in first:
            first[key] = mantra.mantra_id
        group = first[key] if key else mantra.mantra_id
        out.append(replace(mantra, same_text_group=group))
    return out


# ---------------------------------------------------------------- works


def discover_works(data_dir: Path, config: LibraryConfig) -> list[WorkSource]:
    """Every commentary work. The same file name in several Veda folders is one anthology."""
    found: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for folder, veda in config.commentary.folders.items():
        for path in sorted((data_dir / "bhashyas" / folder).glob("*.xlsx")):
            if path.name.startswith("~$"):
                continue  # Excel lock file
            found[path.stem].append((path.relative_to(data_dir).as_posix(), veda))
    order = {veda: position for position, veda in enumerate(VEDAS)}
    works = []
    for work_id in sorted(found):
        entries = sorted(found[work_id], key=lambda entry: order[entry[1]])
        works.append(
            WorkSource(
                work_id=work_id,
                files=tuple(path for path, _ in entries),
                vedas=tuple(veda for _, veda in entries),
            )
        )
    return works


def column_plan(
    work_id: str, header: list[str], config: LibraryConfig, work_lang: str
) -> list[ColumnPlan]:
    """Role and language of every commentary column. Skipped columns are left out."""
    overrides = config.column_overrides.get(work_id, {})
    unknown: list[str] = []
    plan: list[ColumnPlan] = []
    for position, name in enumerate(header):
        if name == config.commentary.ref_column:
            continue
        base = base_header(name)
        override = overrides.get(base)
        role = override.role if override and override.role else config.role_by_header.get(base)
        if role is None:
            unknown.append(base)
            continue
        if role == SKIP:
            continue
        plan.append(
            ColumnPlan(
                index=position,
                header=base,
                role=role,
                lang=override.lang if override and override.lang else work_lang,
                drop_cell=config.compiled_cell_rules.get((work_id, base)),
            )
        )
    if unknown:
        raise UnknownColumnsError(
            f"{work_id}: headers not in config/library.yaml: {sorted(set(unknown))}"
        )
    return plan


def records_from_sheet(
    source: WorkSource,
    sheet: Sheet,
    *,
    config: LibraryConfig,
    mantra_refs: Mapping[str, set[str]],
    work_lang: str,
    searched: bool,
) -> WorkResult:
    """Records, fields and issues for one work. ``mantra_refs`` maps a Veda to its refs."""
    source_file = source.files[0]
    plan = column_plan(source.work_id, sheet.header, config, work_lang)
    ref_position = sheet.header.index(config.commentary.ref_column)

    result = WorkResult(
        work=WorkRow(
            work_id=source.work_id,
            title=source.work_id,
            lang=work_lang,
            vedas=source.vedas,
            source_files=source.files,
            content_hash=sheet.content_hash(),
            searched=searched,
            records=0,
        )
    )
    occurrences: dict[str, list[str]] = defaultdict(list)  # mantra -> text hashes so far

    for offset, row in enumerate(sheet.rows):
        excel_row = offset + 2
        raw_ref = cell_str(row[ref_position])
        ref = norm_ref(raw_ref)
        if not ref:
            result.issues.append(
                Issue("bad_ref", source_file, source.work_id, excel_row, raw_ref[:60] or None)
            )
            continue
        vedas = [veda for veda in source.vedas if ref in mantra_refs.get(veda, set())]
        if not vedas:
            result.issues.append(Issue("unknown_ref", source_file, source.work_id, excel_row, ref))
            continue
        if len(vedas) > 1:
            detail = "fits " + " and ".join(vedas)
            result.issues.append(
                Issue("ambiguous_ref", source_file, source.work_id, excel_row, ref, detail)
            )
            continue
        mantra = f"{vedas[0]}/{ref}"

        texts: list[tuple[ColumnPlan, str]] = []
        for column in plan:
            text = clean_cell(row[column.index])
            if not text:
                continue
            if column.drop_cell is not None and column.drop_cell.search(text):
                result.issues.append(
                    Issue(
                        "dropped_cell", source_file, source.work_id, excel_row, ref, column.header
                    )
                )
                continue
            texts.append((column, text))
        if not texts:
            result.issues.append(Issue("empty_row", source_file, source.work_id, excel_row, ref))
            continue

        text_hash = content_hash(*(f"{column.role}\x1d{text}" for column, text in texts))
        if text_hash in occurrences[mantra]:
            result.issues.append(
                Issue("duplicate_row", source_file, source.work_id, excel_row, ref)
            )
            continue
        occurrences[mantra].append(text_hash)
        occurrence = len(occurrences[mantra])
        identifier = record_id(source.work_id, mantra, occurrence)
        result.records.append(
            RecordRow(
                record_id=identifier,
                work_id=source.work_id,
                mantra_id=mantra,
                occurrence=occurrence,
                lang=work_lang,
                searched=searched,
                char_count=sum(len(text) for _, text in texts),
                text_hash=text_hash,
                source_file=source_file,
                source_row=excel_row,
            )
        )
        for number, (column, text) in enumerate(texts, start=1):
            result.fields.append(
                FieldRow(identifier, number, column.role, column.lang, column.header, text)
            )

    result.work = replace(result.work, records=len(result.records))
    return result
