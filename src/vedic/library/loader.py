"""The library build: read the export, turn it into rows, write them in one transaction.

uv run vedic lib build      (does nothing when the export and the rules are unchanged)
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine

from vedic.core.config import CONFIG_DIR, Scope
from vedic.core.ids import VEDAS
from vedic.library.build import (
    BUILD_RULES_VERSION,
    Issue,
    MantraRow,
    WorkResult,
    assign_same_text_groups,
    discover_works,
    mantras_from_sheet,
    records_from_sheet,
)
from vedic.library.config import LibraryConfig
from vedic.library.excel import read_sheet
from vedic.library.store import last_fingerprint, write_library

Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class BuildOutcome:
    fingerprint: str
    skipped: bool
    counts: dict[str, int]


def fingerprint(data_dir: Path, config_dir: Path, scope: Scope) -> str:
    """Hash of every Excel file, the library config, the search scope and the build rules."""
    digest = hashlib.sha256(f"rules={BUILD_RULES_VERSION}".encode())
    digest.update((config_dir / "library.yaml").read_bytes())
    digest.update(repr((sorted(scope.searched_languages), sorted(scope.excluded_works))).encode())
    for path in sorted(data_dir.rglob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        digest.update(path.relative_to(data_dir).as_posix().encode("utf-8"))
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:24]


def read_mantras(data_dir: Path, config: LibraryConfig) -> tuple[list[MantraRow], list[Issue]]:
    mantras: list[MantraRow] = []
    issues: list[Issue] = []
    for veda in VEDAS:
        relative = config.samhitas.files[veda]
        sheet = read_sheet(data_dir / relative)
        rows, found = mantras_from_sheet(veda, sheet, config, relative)
        mantras += rows
        issues += found
    return assign_same_text_groups(mantras), issues


def read_works(
    data_dir: Path,
    config: LibraryConfig,
    scope: Scope,
    mantras: list[MantraRow],
    progress: Progress | None = None,
) -> Iterator[WorkResult]:
    """One result per work, read lazily, so each is written before the next is read."""
    refs: dict[str, set[str]] = {veda: set() for veda in VEDAS}
    for mantra in mantras:
        refs[mantra.veda].add(mantra.ref)
    excluded = set(scope.excluded_works)
    searched_languages = set(scope.searched_languages)

    for source in discover_works(data_dir, config):
        if source.work_id in excluded:
            continue
        sheets = [read_sheet(data_dir / relative) for relative in source.files]
        lang = config.language_of(source.work_id)
        issues: list[Issue] = []
        hashes = {sheet.content_hash() for sheet in sheets}
        if len(hashes) > 1:
            issues.append(
                Issue(
                    "copies_differ", source.files[0], source.work_id, detail=", ".join(source.files)
                )
            )
        if lang is None:
            issues.append(Issue("unknown_language", source.files[0], source.work_id))
            lang = "und"
        result = records_from_sheet(
            source,
            sheets[0],
            config=config,
            mantra_refs=refs,
            work_lang=lang,
            searched=lang in searched_languages,
        )
        result.issues[:0] = issues
        if progress:
            progress(f"{source.work_id}: {len(result.records):,} records")
        yield result


def build_library(
    engine: Engine,
    *,
    data_dir: Path,
    config: LibraryConfig,
    scope: Scope,
    force: bool = False,
    config_dir: Path = CONFIG_DIR,
    progress: Progress | None = None,
) -> BuildOutcome:
    current = fingerprint(data_dir, config_dir, scope)
    if not force and last_fingerprint(engine) == current:
        return BuildOutcome(current, skipped=True, counts={})
    mantras, mantra_issues = read_mantras(data_dir, config)
    if progress:
        progress(f"mantras: {len(mantras):,}")
    counts = write_library(
        engine,
        fingerprint=current,
        mantras=mantras,
        mantra_issues=mantra_issues,
        works=read_works(data_dir, config, scope, mantras, progress),
    )
    return BuildOutcome(current, skipped=False, counts=counts)
