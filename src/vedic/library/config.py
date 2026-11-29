"""Typed view of ``config/library.yaml``: how the Excel export maps to the library tables."""

from __future__ import annotations

import re
from functools import cached_property, lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vedic.contracts import Role
from vedic.core.config import CONFIG_DIR, load_yaml
from vedic.core.ids import VEDAS

SKIP = "skip"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SamhitaColumns(_Strict):
    ref: str
    text: str
    text_accented: str
    pada: str
    pada_accented: str
    devata: str
    rishi: str
    chhanda: str
    swara: str


class Samhitas(_Strict):
    files: dict[str, str]
    columns: SamhitaColumns

    @model_validator(mode="after")
    def _every_veda(self) -> Samhitas:
        if set(self.files) != set(VEDAS):
            raise ValueError(f"samhitas.files must name exactly {VEDAS}")
        return self


class Commentary(_Strict):
    folders: dict[str, str]
    ref_column: str
    language_suffixes: dict[str, str]


class ColumnOverride(_Strict):
    role: str | None = None
    lang: str | None = None
    why: str | None = None


class CellRule(_Strict):
    drop_if_matches: str
    why: str


class LibraryConfig(_Strict):
    samhitas: Samhitas
    commentary: Commentary
    column_roles: dict[str, list[str]]
    column_overrides: dict[str, dict[str, ColumnOverride]] = Field(default_factory=dict)
    cell_rules: dict[str, dict[str, CellRule]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _roles_are_known(self) -> LibraryConfig:
        allowed = {role.value for role in Role} | {SKIP}
        for role in self.column_roles:
            if role not in allowed:
                raise ValueError(f"unknown column role {role!r}")
        seen: dict[str, str] = {}
        for role, headers in self.column_roles.items():
            for header in headers:
                if header in seen:
                    raise ValueError(f"header {header!r} is under {seen[header]!r} and {role!r}")
                seen[header] = role
        for work, columns in self.column_overrides.items():
            for column, override in columns.items():
                if override.role is not None and override.role not in allowed:
                    raise ValueError(f"{work}/{column}: unknown role {override.role!r}")
        return self

    @cached_property
    def role_by_header(self) -> dict[str, str]:
        return {header: role for role, headers in self.column_roles.items() for header in headers}

    @cached_property
    def compiled_cell_rules(self) -> dict[tuple[str, str], re.Pattern[str]]:
        return {
            (work, column): re.compile(rule.drop_if_matches)
            for work, columns in self.cell_rules.items()
            for column, rule in columns.items()
        }

    def language_of(self, work_id: str) -> str | None:
        """The language named at the end of a work's file name, longest suffix first."""
        stem = re.sub(r"\s*\(\d+\)$", "", work_id)
        for suffix in sorted(self.commentary.language_suffixes, key=len, reverse=True):
            if stem.endswith(suffix):
                return self.commentary.language_suffixes[suffix]
        return None


def load_library_config(config_dir: Path = CONFIG_DIR) -> LibraryConfig:
    return LibraryConfig.model_validate(load_yaml("library", config_dir))


@lru_cache(maxsize=1)
def library_config() -> LibraryConfig:
    return load_library_config()
