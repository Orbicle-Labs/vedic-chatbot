"""Mantra recall of the keyword and exact arms on the mini library: the unpaid part of B1.6.

The dense arm waits for the embedding run that issue #12 holds, so this is not the baseline of
B1.6. It measures what runs without a paid call: `exact_mantra` and `kw_passage`, alone and
fused at mantra level, on the 360 regression questions, each only as typed (the understand
step's Devanagari and English forms are not used). A same-text mantra counts as right.

Numbers only, to ../vedic-local/reports/b/baseline_kw_exact_mini.json. Needs session A's
mini library and `uv run vedic index keyword --scope mini`.

    uv run pytest tests/integration/search/test_baseline_kw_exact_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.search.build import exact_index, indexes_root
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, load_indexes
from vedic.search.retriever import RetrieverSettings

pytestmark = pytest.mark.data

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10
SA_QUOTE_FLOOR = 0.95
ALL_FLOOR = 0.45


def understanding(question: dict[str, Any]) -> Understanding:
    script = "Deva" if any("ऀ" <= c <= "ॿ" for c in question["question"]) else "Latn"
    language = "hi" if question["q_lang"].startswith("hi") else "en"
    return Understanding(
        route=Route.SPECIFIC,
        user_language=language,
        user_script=script,
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def recall(ranked: list[str], gold: str, index: MantraTextIndex) -> bool:
    return any(m == gold or index.same_text(m, gold) for m in ranked[:TOP])


def test_keyword_and_exact_arms_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if not keyword:
        pytest.skip("no mini keyword indexes: run uv run vedic index keyword --scope mini")
    index = exact_index("mini")
    if len(index) == 0:
        pytest.skip("the mini library is not marked yet (A1.6)")
    settings = RetrieverSettings.from_pipeline()
    arms: list[SearchArm] = [ExactMantraArm(index), KeywordPassageArm(keyword)]

    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    rows: dict[str, dict[str, list[bool]]] = {}
    times: list[float] = []

    async def hits_of(arm: SearchArm, u: Understanding) -> list[Hit]:
        return await arm.search(u, settings.k[arm.name])

    for question in questions:
        u = understanding(question)
        started = time.perf_counter()
        per_arm = asyncio.run(_gather(arms, u, hits_of))
        times.append((time.perf_counter() - started) * 1000)
        group = rows.setdefault(question["group"], {"exact": [], "keyword": [], "fused": []})
        for name, hits in (("exact", per_arm[0]), ("keyword", per_arm[1])):
            fused_one = fuse_mantras(hits, settings.weights, k=settings.rrf_k, top=TOP)
            group[name].append(
                recall([m.mantra_id for m in fused_one], question["verse_id"], index)
            )
        fused = fuse_mantras(per_arm[0] + per_arm[1], settings.weights, k=settings.rrf_k, top=TOP)
        group["fused"].append(recall([m.mantra_id for m in fused], question["verse_id"], index))

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3)

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "mantras": len(index),
        "keyword_documents": {s: i.manifest["documents"] for s, i in keyword.items()},
        "measure": f"mantra recall at {TOP}, a same-text mantra counts, questions as typed",
        "by_group": {g: {arm: share(v) for arm, v in r.items()} for g, r in sorted(rows.items())},
        "all": {
            arm: share([x for r in rows.values() for x in r[arm]])
            for arm in ("exact", "keyword", "fused")
        },
        "ms_median": round(statistics.median(times), 1),
        "ms_p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 1),
    }
    out = get_settings().local_dir / "reports" / "b" / "baseline_kw_exact_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    # Floors below the first measurement (29 November: 0.989 and 0.497), with room for a fresh
    # export, so a change that breaks quoting or keyword search fails here (A on #53).
    assert report["by_group"]["sa_quote"]["fused"] >= SA_QUOTE_FLOOR
    assert report["all"]["fused"] >= ALL_FLOOR


async def _gather(arms: list[SearchArm], u: Understanding, hits_of: Any) -> list[list[Hit]]:
    return list(await asyncio.gather(*(hits_of(arm, u) for arm in arms)))
