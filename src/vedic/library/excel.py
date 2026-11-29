"""Reading the Excel export. Every file has one sheet with a header row."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from python_calamine import CalamineWorkbook

Cell = object


@dataclass(frozen=True, slots=True)
class Sheet:
    path: Path
    header: list[str]  # repeated headers carry a suffix: "Notes", "Notes__2"
    rows: list[list[Cell]]  # data rows; row i is Excel row i + 2

    def column(self, name: str) -> int:
        return self.header.index(name)

    def content_hash(self) -> str:
        """Hash of the header and every cell, so copies of one work can be recognised."""
        digest = hashlib.sha256("\x1f".join(self.header).encode("utf-8"))
        for row in self.rows:
            digest.update(b"\x1e")
            digest.update("\x1f".join(cell_str(cell) for cell in row).encode("utf-8"))
        return digest.hexdigest()


def cell_str(value: Cell) -> str:
    """A cell as a string. Whole-number floats lose their ``.0``. Empty cells become ``""``."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def base_header(name: str) -> str:
    """A header without the suffix that marks a repeat."""
    return name.split("__", 1)[0]


def dedupe_headers(header: list[Cell]) -> list[str]:
    out: list[str] = []
    seen: dict[str, int] = {}
    for cell in header:
        name = cell_str(cell).strip() or "unnamed"
        if name in seen:
            seen[name] += 1
            name = f"{name}__{seen[name]}"
        else:
            seen[name] = 1
        out.append(name)
    return out


def _is_blank(row: list[Cell]) -> bool:
    return all(cell is None or (isinstance(cell, str) and not cell.strip()) for cell in row)


def read_sheet(path: Path) -> Sheet:
    workbook = CalamineWorkbook.from_path(str(path))
    if len(workbook.sheet_names) != 1:
        raise ValueError(f"{path.name}: expected one sheet, found {len(workbook.sheet_names)}")
    values = workbook.get_sheet_by_index(0).to_python()
    if not values:
        raise ValueError(f"{path.name}: the sheet is empty")
    header = dedupe_headers(list(values[0]))
    width = len(header)
    rows: list[list[Cell]] = []
    for raw in values[1:]:
        row: list[Cell] = [*raw[:width], *([None] * (width - len(raw)))]
        rows.append(row)
    # Trailing blank rows are formatting, not data.
    while rows and _is_blank(rows[-1]):
        rows.pop()
    return Sheet(path=path, header=header, rows=rows)
