"""The column map against the real export. Needs ../vedic-local, so it never runs in CI.

    uv run pytest -m data tests/integration/library

Failure messages name files and columns only, never cell text.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.core.config import get_settings
from vedic.library.excel import ExcelFile, list_files, read_sheet
from vedic.library.tables import REF_COLUMN, load_tables

pytestmark = pytest.mark.data

EXPECTED_FILES = 155


@pytest.fixture(scope="module")
def data_dir() -> Path:
    path = get_settings().data_dir
    if not path.is_dir():
        pytest.skip(f"no export at {path}")
    return path


@pytest.fixture(scope="module")
def files(data_dir: Path) -> list[ExcelFile]:
    return list_files(data_dir)


def test_the_export_holds_exactly_the_files_the_column_map_names(files: list[ExcelFile]) -> None:
    tables = load_tables()
    mantra = {f.name: f for f in files if f.kind == "mantra"}
    works = {f.name: f for f in files if f.kind == "work"}
    assert sum(len(f.copies) for f in files) == EXPECTED_FILES
    assert set(mantra) == set(tables.mantra_tables)
    for veda, found in mantra.items():
        assert found.copies == (tables.mantra_tables[veda].file,)
    assert set(works) == set(tables.works)
    differ = [
        name
        for name, found in works.items()
        if found.copies != tables.works[name].files or found.veda != tables.works[name].veda
    ]
    assert differ == []


def test_every_column_of_every_mantra_table_is_known(files: list[ExcelFile]) -> None:
    tables = load_tables()
    names = tables.mantra_columns
    problems: list[str] = []
    for found in files:
        if found.kind != "mantra":
            continue
        spec = tables.mantra_tables[found.veda]
        sheet = read_sheet(found.path)
        known = [names.text, names.text_accented, names.pada, names.pada_accented]
        known += [*spec.details, *spec.numbers]
        unknown = [column for column in sheet.header if column not in known]
        missing = [column for column in known if column not in sheet.header]
        if unknown or missing:
            problems.append(f"{found.name}: unknown {unknown}, missing {missing}")
        if sheet.header[0] != REF_COLUMN:
            problems.append(f"{found.name}: first column is {sheet.header[0]!r}")
        if len(sheet.rows) != spec.rows:
            problems.append(f"{found.name}: {len(sheet.rows)} rows, the map says {spec.rows}")
    assert problems == []


def test_every_column_of_every_work_has_one_role(data_dir: Path, files: list[ExcelFile]) -> None:
    tables = load_tables()
    problems: list[str] = []
    for found in files:
        if found.kind != "work":
            continue
        work = tables.works[found.name]
        sheet = read_sheet(found.path)
        unknown = [column for column in sheet.header if work.role(column) is None]
        missing = sorted(work.columns() - set(sheet.header))
        if unknown or missing:
            problems.append(f"{found.name}: unknown {unknown}, missing {missing}")
        in_sheet_order = [column for column in sheet.header if column in work.commentary]
        if in_sheet_order != list(work.commentary):
            problems.append(f"{found.name}: commentary columns are not in sheet order")
        if sheet.header[0] != REF_COLUMN:
            problems.append(f"{found.name}: first column is {sheet.header[0]!r}")
        if len(sheet.rows) != work.rows:
            problems.append(f"{found.name}: {len(sheet.rows)} rows, the map says {work.rows}")
        for other in found.copies[1:]:
            copy = read_sheet(data_dir / other)
            same = copy.header == sheet.header and [r.cells for r in copy.rows] == [
                r.cells for r in sheet.rows
            ]
            if not same:
                problems.append(f"{found.name}: the copy {other} differs from {found.copies[0]}")
    assert problems == []
