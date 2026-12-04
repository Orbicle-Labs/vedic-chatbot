"""Passages and mantra keys on the real export. Needs ../vedic-local, so it never runs in CI.

    uv run pytest -m data tests/integration/library -s

Prints counts only, never text. Takes about two minutes.
"""

from __future__ import annotations

import collections
import statistics
from pathlib import Path

import pytest

from vedic.core.config import get_settings
from vedic.library.clean import clean_cell
from vedic.library.excel import list_files, read_sheet
from vedic.library.mantras import mantra_key
from vedic.library.passages import TAIL_MAX, TARGET_CHARS, cut_passages
from vedic.library.records import record_text
from vedic.library.refs import parse_ref, ref_text
from vedic.library.tables import REF_COLUMN, load_tables

pytestmark = pytest.mark.data

SAME_TEXT_MANTRAS = 2755  # mantras that share their text with another mantra, as C2 found


@pytest.fixture(scope="module")
def data_dir() -> Path:
    path = get_settings().data_dir
    if not path.is_dir():
        pytest.skip(f"no export at {path}")
    return path


def test_the_mantra_key_finds_the_same_text_groups_c2_found(data_dir: Path) -> None:
    tables = load_tables()
    keys: dict[str, str] = {}
    for found in list_files(data_dir):
        if found.kind != "mantra":
            continue
        for row in read_sheet(found.path).rows:
            parts = parse_ref(row.cells[REF_COLUMN])
            if parts is not None:
                keys[f"{found.name}/{ref_text(parts)}"] = mantra_key(
                    clean_cell(row.cells[tables.mantra_columns.text], plain=True)  # as ingest
                )
    sizes = collections.Counter(key for key in keys.values() if key)
    in_group = sum(1 for key in keys.values() if key and sizes[key] > 1)
    print(f"\nmantras {len(keys):,}, in a same-text group {in_group:,}")
    assert in_group == SAME_TEXT_MANTRAS


def test_every_record_gives_the_same_exact_passages_twice(data_dir: Path) -> None:
    tables = load_tables()
    problems: list[str] = []
    ids: set[str] = set()
    sizes: list[int] = []
    for found in list_files(data_dir):
        if found.kind != "work" or tables.works[found.name].exclude_reason:
            continue
        work = tables.works[found.name]
        for row in read_sheet(found.path).rows:
            record = record_text(row.cells, work)
            if record is None:
                continue
            record_id = f"{work.work_id}|row{row.excel_row}"  # a stand-in until task A1.3
            passages = cut_passages(record_id, record)
            if cut_passages(record_id, record) != passages:
                problems.append(f"{record_id}: a second cut differs")
            for passage in passages:
                if record.text[passage.start : passage.end] != passage.text:
                    problems.append(f"{record_id}: {passage.passage_id} is not at its position")
                if len(passage.text) > TAIL_MAX * TARGET_CHARS:
                    problems.append(f"{record_id}: {passage.passage_id} has {len(passage.text)}")
                if passage.passage_id in ids:
                    problems.append(f"{record_id}: {passage.passage_id} is not unique")
                ids.add(passage.passage_id)
                sizes.append(len(passage.text))
    print(
        f"\npassages {len(sizes):,}, mean {statistics.mean(sizes):.0f} characters, "
        f"median {statistics.median(sizes):.0f}, longest {max(sizes)}"
    )
    assert problems[:20] == []
