"""Reading the Excel export. Ported from legacy/c2/common/load.py.

Layout of the data folder (`get_settings().data_dir`):

    samhitas/<veda>-samhita.xlsx          one row per mantra
    bhashyas/<veda folder>/<work>.xlsx    one row per mantra per commentary work

A work whose file sits in more than one Veda folder is an anthology. It is one work, read once,
and each row's reference decides its Veda. Cells are read as strings and are not cleaned here.
"""

from __future__ import annotations

import datetime
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from python_calamine import CalamineWorkbook

from vedic.library.tables import Veda, WorkVeda

VEDA_FOLDERS: dict[str, Veda] = {
    "rigved": "rig",
    "samved": "sama",
    "yajurved": "yajur",
    "atharvaved": "atharva",
}
MANTRA_FILES: dict[str, Veda] = {
    "rigveda-samhita.xlsx": "rig",
    "samaveda-samhita.xlsx": "sama",
    "yajurveda-samhita.xlsx": "yajur",
    "atharvaveda-samhita.xlsx": "atharva",
}

CellValue = (
    int
    | float
    | str
    | bool
    | datetime.time
    | datetime.date
    | datetime.datetime
    | datetime.timedelta
    | None
)


@dataclass(frozen=True)
class ExcelFile:
    """One mantra table, or one work with every copy of its file."""

    kind: Literal["mantra", "work"]
    name: str  # the work_id for a work, the Veda for a mantra table
    veda: WorkVeda
    path: Path  # the copy that is read
    copies: tuple[str, ...]  # every copy, relative to the data folder, with "/"


@dataclass(frozen=True)
class SheetRow:
    excel_row: int  # the row number Excel shows. The header is row 1
    cells: dict[str, str]  # column name to cell text, as read
    ref_type: str  # the type calamine gave the first cell, such as "float" or "str"


@dataclass(frozen=True)
class Sheet:
    header: tuple[str, ...]
    rows: tuple[SheetRow, ...]
    empty_rows: int  # rows with every cell empty, which are skipped


def list_files(data_dir: Path) -> list[ExcelFile]:
    """Every Excel file in the export: the mantra tables in Veda order, then the works by name."""
    files: list[ExcelFile] = []
    order = list(MANTRA_FILES)
    mantra_paths = list((data_dir / "samhitas").glob("*.xlsx"))
    for path in mantra_paths:
        if path.name not in MANTRA_FILES:
            raise ValueError(f"unknown mantra table: {path.name}")
    for path in sorted(mantra_paths, key=lambda path: order.index(path.name)):
        mantra_veda = MANTRA_FILES[path.name]
        relative = (_relative(path, data_dir),)
        files.append(ExcelFile("mantra", mantra_veda, mantra_veda, path, relative))

    copies: dict[str, list[Path]] = {}
    for folder in sorted((data_dir / "bhashyas").iterdir()):
        if not folder.is_dir():
            continue
        if folder.name not in VEDA_FOLDERS:
            raise ValueError(f"unknown Veda folder: {folder.name}")
        for path in sorted(folder.glob("*.xlsx")):
            copies.setdefault(path.stem, []).append(path)

    for work_id in sorted(copies):
        paths = copies[work_id]
        work_veda: WorkVeda = "multi" if len(paths) > 1 else VEDA_FOLDERS[paths[0].parent.name]
        copies_found = tuple(_relative(path, data_dir) for path in paths)
        files.append(ExcelFile("work", work_id, work_veda, paths[0], copies_found))
    return files


def _relative(path: Path, data_dir: Path) -> str:
    return path.relative_to(data_dir).as_posix()


def cell_str(value: CellValue) -> str:
    """A cell as text. A whole-number float loses its ".0". An empty cell is ""."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def dedupe_headers(header: Sequence[CellValue]) -> list[str]:
    """Column names, stripped. A repeated name gets "__2", "__3". A blank one is "unnamed"."""
    names: list[str] = []
    seen: dict[str, int] = {}
    for cell in header:
        name = cell_str(cell).strip() or "unnamed"
        if name in seen:
            seen[name] += 1
            name = f"{name}__{seen[name]}"
        else:
            seen[name] = 1
        names.append(name)
    return names


def _is_empty(value: CellValue) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def sheet_from_rows(raw: Sequence[Sequence[CellValue]]) -> Sheet:
    """Turn the raw rows of a sheet, header first, into named rows.

    Rows with every cell empty are skipped and counted. A cell beyond the last header column
    must be empty: a filled one would be lost, so it stops the load.
    """
    if not raw or all(_is_empty(value) for value in raw[0]):
        raise ValueError("row 1 is not a header row")
    header = dedupe_headers(raw[0])
    width = len(header)
    rows: list[SheetRow] = []
    empty = 0
    for excel_row, values in enumerate(raw[1:], start=2):
        overflow = [value for value in values[width:] if not _is_empty(value)]
        if overflow:
            raise ValueError(f"row {excel_row} has {len(overflow)} filled cells past the header")
        padded = list(values[:width]) + [None] * (width - len(values))
        if all(_is_empty(value) for value in padded):
            empty += 1
            continue
        cells = {name: cell_str(value) for name, value in zip(header, padded, strict=True)}
        rows.append(SheetRow(excel_row, cells, type(padded[0]).__name__))
    return Sheet(tuple(header), tuple(rows), empty)


def read_sheet(path: Path) -> Sheet:
    """Read the one sheet of an Excel file. A file with more sheets stops the load.

    Blank rows above the header are kept, so every row number is the one Excel shows.
    """
    workbook = CalamineWorkbook.from_path(str(path))
    if len(workbook.sheet_names) != 1:
        raise ValueError(f"{path.name}: expected one sheet, found {len(workbook.sheet_names)}")
    sheet = workbook.get_sheet_by_name(workbook.sheet_names[0])
    try:
        return sheet_from_rows(sheet.to_python(skip_empty_area=False))
    except ValueError as error:
        raise ValueError(f"{path.name}: {error}") from error


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
