"""Experiment E4: do twins and same-text mantras in the pool help Sanskrit?

BUILD_PLAN section 5: "Keep if Sanskrit recall rises and nothing else falls." Measured on the
pool, with no model: is the expected record in the pool (and its mantra), for four settings,
`pool.add_twins` and `pool.add_group_mantras` off and on (B2.3).

- `sanskrit100` (session D and X, #100): each question's expected record is one Sanskrit
  record, `<work>|<mantra>|1`. This is the "Sanskrit recall". Skipped until the set is here.
- `regression360`: the expected record of each question, for "nothing else falls". The two
  switches change only the pool, not the fused mantras, so mantra recall at 10 cannot move.
  What can move is which records the pool still holds when twins take places.

The mini library, the arms of `config/pipeline.yaml` that run here (exact, keyword, Roman),
each question only as typed. Numbers only, to ../vedic-local/reports/b/e04_pool_mini.json.

    uv run pytest tests/integration/search/test_e04_pool_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.search.build import exact_index, indexes_root
from vedic.search.exact import ExactMantraArm
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.retriever import PipelineRetriever, RetrieverSettings
from vedic.search.store import DbPassageStore

pytestmark = pytest.mark.data

SETS = REPO_ROOT / "evals" / "sets"
# Both switches are set in every variant, so the measure never depends on config/pipeline.yaml,
# where E4 has since turned the twins on.
VARIANTS = {
    "off": {"add_twins": False, "add_group_mantras": False},
    "twins": {"add_twins": True, "add_group_mantras": False},
    "groups": {"add_twins": False, "add_group_mantras": True},
    "both": {"add_twins": True, "add_group_mantras": True},
}


def understanding(text: str, language: str) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if language.startswith("hi") else "en",
        user_script="Latn" if language != "hi" else "Deva",
        standalone_question=text,
        forms=QuestionForms(original=text),
    )


def regression_cases(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    return [
        {"text": r["question"], "language": r["q_lang"], "group": r["group"],
         "record": r["record_id"], "mantra": r["mantra_id"]}
        for r in rows
    ]  # fmt: skip


def sanskrit_cases(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    cases = []
    for r in rows:
        mantra, work = r["mantra_keys"][0], r["work_ids"][0]
        cases.append(
            {"text": r["question"], "language": r["language"], "group": r["language"],
             "record": f"{work}|{mantra}|1", "mantra": mantra}
        )  # fmt: skip
    return cases


def measure(
    retrievers: dict[str, PipelineRetriever], cases: list[dict[str, str]]
) -> dict[str, Any]:
    async def run() -> dict[str, list[tuple[str, bool, bool]]]:
        found: dict[str, list[tuple[str, bool, bool]]] = {name: [] for name in retrievers}
        for case in cases:
            u = understanding(case["text"], case["language"])
            for name, retriever in retrievers.items():
                pool = await retriever.retrieve(u)
                records = {c.passage.record_id for c in pool}
                mantras = {c.passage.mantra_id for c in pool}
                found[name].append(
                    (case["group"], case["record"] in records, case["mantra"] in mantras)
                )
        return found

    results = asyncio.run(run())
    groups = sorted({group for group, _, _ in results["off"]})

    def share(rows: list[tuple[str, bool, bool]], at: int) -> float:
        return round(sum(1 for row in rows if row[at]) / len(rows), 3) if rows else 0.0

    report: dict[str, Any] = {}
    for name, rows in results.items():
        off = results["off"]
        report[name] = {
            "record_in_pool": share(rows, 1),
            "mantra_in_pool": share(rows, 2),
            "record_won": sum(1 for a, b in zip(rows, off, strict=True) if a[1] and not b[1]),
            "record_lost": sum(1 for a, b in zip(rows, off, strict=True) if b[1] and not a[1]),
            "by_group": {g: share([row for row in rows if row[0] == g], 1) for g in groups},
        }
    return report


def test_e04_twins_and_same_text_mantras_in_the_pool() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    index = exact_index("mini")
    arms: list[SearchArm] = [
        ExactMantraArm(index),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    base = PipelineRetriever(arms, DbPassageStore("mini"), RetrieverSettings.from_pipeline())
    retrievers = {
        name: base.with_settings(replace(base.settings, **switches))  # type: ignore[arg-type]
        for name, switches in VARIANTS.items()
    }
    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "arms": [arm.name for arm in arms],
        "regression360": measure(retrievers, regression_cases(SETS / "regression360.jsonl")),
    }
    sanskrit = SETS / "sanskrit100.jsonl"
    report["sanskrit100"] = (
        measure(retrievers, sanskrit_cases(sanskrit)) if sanskrit.exists() else "not here yet"
    )
    out = get_settings().local_dir / "reports" / "b" / "e04_pool_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
