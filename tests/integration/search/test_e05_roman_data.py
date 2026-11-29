"""Experiment E5: does the Roman copy help questions typed in Roman letters?

BUILD_PLAN section 5: "Does the Roman copy help typed Sanskrit terms? Keep if those questions
improve and nothing else falls." Measured on the mini library, the 360 regression questions,
each only as typed (no understand-step forms, no dense arm). Mantra recall at 10, same-text
counts. Base: `exact_mantra` and `kw_passage` fused. With: the same plus `kw_roman` at its
weight in config/pipeline.yaml. Numbers only, to ../vedic-local/reports/b/e05_roman_mini.json.

    uv run pytest tests/integration/search/test_e05_roman_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings, load_config
from vedic.search.build import exact_index, indexes_root
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes

pytestmark = pytest.mark.data

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def right(ranked: list[str], gold: str, index: MantraTextIndex) -> bool:
    return any(m == gold or index.same_text(m, gold) for m in ranked[:TOP])


async def _hits(arms: list[SearchArm], u: Understanding, k: dict[str, int]) -> list[list[Hit]]:
    return list(await asyncio.gather(*(arm.search(u, k[arm.name]) for arm in arms)))


def test_e05_the_roman_copy_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    index = exact_index("mini")
    arms_config = load_config("pipeline")["arms"]
    weights = {name: float(spec["weight"]) for name, spec in arms_config.items()}
    k = {name: int(spec["k"]) for name, spec in arms_config.items()}
    arms: list[SearchArm] = [
        ExactMantraArm(index),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    hits = [(q, *asyncio.run(_hits(arms, understanding(q), k))) for q in questions]

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3)

    def measure(roman_weight: float) -> dict[str, Any]:
        w8 = {**weights, "kw_roman": roman_weight}
        rows: dict[str, dict[str, list[bool]]] = {}
        won: dict[str, int] = {}
        lost: dict[str, int] = {}
        for question, exact, kw, roman in hits:
            gold, g = question["verse_id"], question["group"]
            base = right([m.mantra_id for m in fuse_mantras(exact + kw, w8, top=TOP)], gold, index)
            ranked = fuse_mantras(exact + kw + roman, w8, top=TOP)
            with_roman = right([m.mantra_id for m in ranked], gold, index)
            alone = right([m.mantra_id for m in fuse_mantras(roman, w8, top=TOP)], gold, index)
            group = rows.setdefault(g, {"base": [], "with_roman": [], "roman_alone": []})
            group["base"].append(base)
            group["with_roman"].append(with_roman)
            group["roman_alone"].append(alone)
            won[g] = won.get(g, 0) + (with_roman and not base)
            lost[g] = lost.get(g, 0) + (base and not with_roman)
        return {
            "by_group": {
                g: {**{arm: share(v) for arm, v in r.items()}, "won": won[g], "lost": lost[g]}
                for g, r in sorted(rows.items())
            },
            "all": {
                arm: share([x for r in rows.values() for x in r[arm]])
                for arm in ("base", "with_roman", "roman_alone")
            },
            "won": sum(won.values()),
            "lost": sum(lost.values()),
        }

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(questions),
        "roman_documents": keyword["roman"].manifest["documents"],
        "config_kw_roman_weight": weights["kw_roman"],
        "by_kw_roman_weight": {str(w): measure(w) for w in (0.5, 1.0, 1.5, 2.0)},
    }
    out = get_settings().local_dir / "reports" / "b" / "e05_roman_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
