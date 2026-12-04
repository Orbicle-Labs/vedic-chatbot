"""Mantra recall of the exact_mantra arm on the regression questions that quote Sanskrit.

Reads the four mantra tables from ../vedic-local through session A's loader and writes numbers
only to ../vedic-local/reports/b/exact_lookup.json. No question or mantra text is printed.

    uv run pytest tests/integration/search/test_exact_data.py -m data -s
"""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import mantra_id
from vedic.library.clean import clean_cell
from vedic.library.excel import read_sheet
from vedic.library.refs import parse_ref
from vedic.library.tables import REF_COLUMN, load_tables
from vedic.search.exact import MantraText, MantraTextIndex, Match

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
EXPECTED_MANTRAS = 20_380  # docs/DATA_SCOPE.md


def load_mantras() -> tuple[list[MantraText], Counter[str]]:
    """The mantra rows, and the rows left out by reason.

    Some Atharvaveda references carry a paryaya of 0, as in 1/16/0/3. `vedic.core.ids` keeps
    the 0 in their mantra_id (session A, aa288b4), so they come in like every other row.
    """
    settings = get_settings()
    tables = load_tables()
    columns = tables.mantra_columns
    rows: list[MantraText] = []
    left_out: Counter[str] = Counter()
    for veda, table in tables.mantra_tables.items():
        sheet = read_sheet(settings.data_dir / table.file)
        for row in sheet.rows:
            parts = parse_ref(row.cells.get(REF_COLUMN, ""))
            if parts is None:
                left_out["no_reference"] += 1
                continue
            # As ingest stores them since D-72, and as `build.exact_index` reads them: the plain
            # columns without accent marks, no fallback to the accented ones (A on #298).
            text = clean_cell(row.cells.get(columns.text, ""), plain=True)
            pada = clean_cell(row.cells.get(columns.pada, ""), plain=True)
            accented = clean_cell(row.cells.get(columns.text_accented, ""))
            rows.append(MantraText(mantra_id(veda, parts), text, pada, accented))
    return rows, left_out


def is_right(index: MantraTextIndex, found: str, gold: str) -> bool:
    return found == gold or index.same_text(found, gold)


def measure(index: MantraTextIndex, questions: list[dict[str, Any]]) -> dict[str, Any]:
    first_right = top10_right = any_hit = 0
    top_tiers: Counter[str] = Counter()
    right_tiers: Counter[str] = Counter()
    times_ms: list[float] = []
    for question in questions:
        started = time.perf_counter()
        matches: list[Match] = index.lookup([question["question"]])
        times_ms.append((time.perf_counter() - started) * 1000)
        top = matches[:10]
        gold = question["verse_id"]
        if top:
            any_hit += 1
            top_tiers[top[0].tier] += 1
        if top and is_right(index, top[0].mantra_id, gold):
            first_right += 1
        right = next((m for m in top if is_right(index, m.mantra_id, gold)), None)
        if right is not None:
            top10_right += 1
            right_tiers[right.tier] += 1
    count = len(questions)
    return {
        "questions": count,
        "any_hit": round(any_hit / count, 3),
        "mantra_recall_at_1": round(first_right / count, 3),
        "mantra_recall_at_10": round(top10_right / count, 3),
        "precision_at_1_when_hit": round(first_right / any_hit, 3) if any_hit else None,
        "tier_of_top_hit": dict(top_tiers),
        "tier_of_right_hit": dict(right_tiers),
        "ms_median": round(statistics.median(times_ms), 1),
        "ms_p95": round(sorted(times_ms)[int(0.95 * (count - 1))], 1),
    }


@pytest.mark.data
def test_exact_lookup_recall_on_questions_that_quote_sanskrit() -> None:
    started = time.perf_counter()
    rows, left_out = load_mantras()
    loaded = time.perf_counter()
    index = MantraTextIndex(rows)
    built = time.perf_counter()
    assert len(index) == EXPECTED_MANTRAS
    assert not left_out

    lines = QUESTIONS.read_text(encoding="utf-8").split("\n")
    questions = [json.loads(line) for line in lines if line.strip()]
    gold_missing = sum(1 for q in questions if q["verse_id"] not in index)
    groups = sorted({q["group"] for q in questions})
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "mantras": len(index),
        "rows_left_out": dict(left_out),
        "seconds_to_read_excel": round(loaded - started, 1),
        "seconds_to_build_index": round(built - loaded, 1),
        "gold_mantras_not_in_index": gold_missing,
        "by_group": {g: measure(index, [q for q in questions if q["group"] == g]) for g in groups},
        "all": measure(index, questions),
    }
    out_dir: Path = get_settings().local_dir / "reports" / "b"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "exact_lookup.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
