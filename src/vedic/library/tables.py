"""The column map in config/tables.yaml: which column of which Excel file holds what.

Ported from the `tables` section of legacy/c2/c2_config.yaml. A work is keyed by its work_id,
the Excel file name without extension. Every column of a work has exactly one role.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vedic.core.config import load_config
from vedic.core.ids import parse_mantra_id

Veda = Literal["rig", "sama", "yajur", "atharva"]
WorkVeda = Literal[
    "rig", "sama", "yajur", "atharva", "multi"
]  # multi: each row's reference decides
Role = Literal["commentary", "details", "excluded"]

REF_COLUMN = "Mantra Ref ID"  # the reference column of every file in the export


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MantraColumns(_Frozen):
    """The four text columns. They carry the same names in all four mantra tables."""

    text: str
    text_accented: str
    pada: str
    pada_accented: str


class MantraTable(_Frozen):
    file: str
    rows: int = Field(ge=0)
    details: tuple[str, ...]
    numbers: tuple[str, ...]


class CellRule(_Frozen):
    """Cells of a commentary column that hold something else and are dropped."""

    drop_if_matches: str
    reason: str

    def drops(self, cleaned_cell: str) -> bool:
        return re.search(self.drop_if_matches, cleaned_cell) is not None


class Work(_Frozen):
    work_id: str
    files: tuple[str, ...] = Field(min_length=1)
    veda: WorkVeda
    lang: str
    rows: int = Field(ge=0)
    commentary: tuple[str, ...]
    column_lang: dict[str, str] = Field(default_factory=dict)
    details: tuple[str, ...] = ()
    excluded: dict[str, str] = Field(default_factory=dict)
    cell_rules: dict[str, CellRule] = Field(default_factory=dict)
    exclude_reason: str | None = None
    twin: str | None = None  # a Sanskrit work's Hindi work by the same author
    series: str | None = None  # works that continue one another
    series_order: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _one_role_per_column(self) -> Work:
        groups = (self.commentary, self.details, tuple(self.excluded))
        seen: set[str] = set()
        for group in groups:
            for column in group:
                if column in seen:
                    raise ValueError(f"{self.work_id}: column {column!r} has more than one role")
                seen.add(column)
        if REF_COLUMN not in self.excluded:
            raise ValueError(f"{self.work_id}: {REF_COLUMN!r} must be listed under excluded")
        if not self.commentary and self.exclude_reason is None:
            raise ValueError(f"{self.work_id}: no commentary column and no exclude_reason")
        for name, mapping in (("column_lang", self.column_lang), ("cell_rules", self.cell_rules)):
            stray = set(mapping) - set(self.commentary)
            if stray:
                raise ValueError(f"{self.work_id}: {name} names non-commentary columns {stray}")
        for column, rule in self.cell_rules.items():
            try:
                re.compile(rule.drop_if_matches)
            except re.error as error:
                raise ValueError(f"{self.work_id}: bad pattern for {column!r}: {error}") from error
        for file in self.files:
            stem = file.rsplit("/", 1)[-1].removesuffix(".xlsx")
            if stem != self.work_id:
                raise ValueError(f"{self.work_id}: file {file!r} does not carry the work_id")
        if (self.series is None) != (self.series_order is None):
            raise ValueError(f"{self.work_id}: series and series_order go together")
        if self.twin == self.work_id:
            raise ValueError(f"{self.work_id}: a work is not its own twin")
        return self

    def role(self, column: str) -> Role | None:
        """The role of a column, or None if the column map does not know it."""
        if column in self.commentary:
            return "commentary"
        if column in self.details:
            return "details"
        if column in self.excluded:
            return "excluded"
        return None

    def columns(self) -> set[str]:
        return {*self.commentary, *self.details, *self.excluded}

    def language_of(self, column: str) -> str:
        return self.column_lang.get(column, self.lang)


class Tables(_Frozen):
    mantra_columns: MantraColumns
    mantra_tables: dict[Veda, MantraTable]
    works: dict[str, Work]
    # The mantras of the mini library (DATA_SCOPE 6): the C2 test corpus. Empty until the list
    # arrives (#34). IDs only.
    mini_library: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _mini_library_ids(self) -> Tables:
        if len(set(self.mini_library)) != len(self.mini_library):
            raise ValueError("mini_library names a mantra twice")
        for mid in self.mini_library:
            parse_mantra_id(mid)  # raises for an ID that is not a mantra_id
        return self

    @model_validator(mode="after")
    def _all_four_vedas(self) -> Tables:
        missing = {"rig", "sama", "yajur", "atharva"} - set(self.mantra_tables)
        if missing:
            raise ValueError(f"mantra_tables lacks {sorted(missing)}")
        return self

    @model_validator(mode="after")
    def _twins_and_series(self) -> Tables:
        for work in self.works.values():
            if work.twin is None:
                continue
            twin = self.works.get(work.twin)
            if twin is None:
                raise ValueError(f"{work.work_id}: twin {work.twin!r} is not a work")
            if twin.lang != "hi" or twin.twin is not None:
                raise ValueError(f"{work.work_id}: twin {work.twin!r} must be a Hindi work")
        places: dict[str, list[int]] = {}
        for work in self.works.values():
            if work.series is not None and work.series_order is not None:
                places.setdefault(work.series, []).append(work.series_order)
        for series, orders in places.items():
            if sorted(orders) != list(range(1, len(orders) + 1)):
                raise ValueError(f"series {series!r} must count 1, 2, 3 ... once each")
        return self

    def works_in_load_order(self) -> list[Work]:
        """Every work, with each twin before the work that points to it."""
        return sorted(self.works.values(), key=lambda work: (work.twin is not None, work.work_id))


def parse_tables(raw: dict[str, Any]) -> Tables:
    """Build the column map from the parsed YAML. Each work learns its own work_id."""
    works = raw.get("works") or {}
    named = {work_id: {**entry, "work_id": work_id} for work_id, entry in works.items()}
    return Tables.model_validate({**raw, "works": named})


@lru_cache(maxsize=1)
def load_tables() -> Tables:
    """The column map from config/tables.yaml."""
    return parse_tables(load_config("tables"))
