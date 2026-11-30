"""E4, second part (#129, #102): caps on the twins, at a pool of 40 and of 80 passages.

C saw twins take up to 36 of 80 places for Devanagari questions, with none picked (#129). D's
run at 40 lost the expected record in the pool on 3 of 30 questions with the twins on (#102). A
twin record is in the pool if one of its passages is, so one twin passage per hit may be enough.

No model: the mini library, each question as typed, the exact, keyword and Roman arms. For each
pool size and twin setting: the expected record in the pool (`sanskrit100`: the Sanskrit record;
`regression360`: its record), the mantra in the pool, and how many places the twins take.
Numbers only, to ../vedic-local/reports/b/e04b_twin_caps_mini.json.

    uv run pytest tests/integration/search/test_e04b_twin_caps_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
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
TWINS: dict[str, dict[str, Any]] = {
    "off": {"add_twins": False},
    "all": {"add_twins": True, "twins_per_hit": None, "max_twins": None},
    "one_per_hit": {"add_twins": True, "twins_per_hit": 1, "max_twins": None},
    "max_8": {"add_twins": True, "twins_per_hit": None, "max_twins": 8},
    "one_per_hit_max_8": {"add_twins": True, "twins_per_hit": 1, "max_twins": 8},
}
POOLS = (40, 80)


def understanding(text: str, language: str) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if language.startswith("hi") else "en",
        user_script="Deva" if language == "hi" else "Latn",
        standalone_question=text,
        forms=QuestionForms(original=text),
    )


def cases() -> dict[str, list[dict[str, str]]]:
    def read(name: str) -> list[dict[str, Any]]:
        lines = (SETS / name).read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    regression = [
        {"text": r["question"], "language": r["q_lang"], "record": r["record_id"],
         "mantra": r["mantra_id"]}
        for r in read("regression360.jsonl")
    ]  # fmt: skip
    sanskrit = [
        {"text": r["question"], "language": r["language"],
         "record": f"{r['work_ids'][0]}|{r['mantra_keys'][0]}|1", "mantra": r["mantra_keys"][0]}
        for r in read("sanskrit100.jsonl")
    ]  # fmt: skip
    return {"sanskrit100": sanskrit, "regression360": regression}


def test_twin_caps_at_a_pool_of_40_and_80() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword or not (SETS / "sanskrit100.jsonl").exists():
        pytest.skip("needs the Roman copy and sanskrit100")
    arms: list[SearchArm] = [
        ExactMantraArm(exact_index("mini")),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    base = PipelineRetriever(arms, DbPassageStore("mini"), RetrieverSettings.from_pipeline())
    variants = {
        f"pool{size}_{name}": base.with_settings(
            replace(base.settings, max_passages=size, add_group_mantras=False, **switches)
        )
        for size in POOLS
        for name, switches in TWINS.items()
    }

    async def run(items: list[dict[str, str]]) -> dict[str, dict[str, float]]:
        totals: dict[str, list[tuple[bool, bool, int]]] = {name: [] for name in variants}
        for case in items:
            u = understanding(case["text"], case["language"])
            for name, retriever in variants.items():
                pool = await retriever.retrieve(u)
                totals[name].append(
                    (
                        case["record"] in {c.passage.record_id for c in pool},
                        case["mantra"] in {c.passage.mantra_id for c in pool},
                        sum(1 for c in pool if c.reason == "twin"),
                    )
                )
        return {
            name: {
                "record_in_pool": round(sum(r for r, _, _ in rows) / len(rows), 3),
                "mantra_in_pool": round(sum(m for _, m, _ in rows) / len(rows), 3),
                "twins_mean": round(sum(t for _, _, t in rows) / len(rows), 1),
                "twins_most": max(t for _, _, t in rows),
            }
            for name, rows in totals.items()
        }

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "arms": [arm.name for arm in arms],
    }
    for set_name, items in cases().items():
        report[set_name] = asyncio.run(run(items))
    out = get_settings().local_dir / "reports" / "b" / "e04b_twin_caps_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
