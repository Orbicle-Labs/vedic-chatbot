"""Experiment E8, interim: fusion weights, tuned on one half of `regression360`, confirmed on
the other. Runs where the vectors are (D-60).

BUILD_PLAN section 5 tunes the weights on half the scholars' set and confirms them on the other
half. That set does not exist yet (#61), and the baseline (#124) shows that today's weights cost
English 0.145 against the dense arm alone. So this tunes on `regression360` the same way, as an
interim decision that the scholars' set checks again later.

The arms' hits are collected once per question (the 360 questions are embedded once as queries,
in four calls: about 7,000 tokens, under one US cent), then every weight setting of the grid is
fused from them, which costs nothing. The halves are fixed by a hash of each question's ID.

Mantra recall at 10, each question as typed, same-text mantras count. Numbers only, to
../vedic-local/reports/b/e08_fusion_weights_mini.json.

    uv run pytest tests/integration/search/test_e08_fusion_weights_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from qdrant_client import AsyncQdrantClient

from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.search.build import dense_alias, exact_index, indexes_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassageArm, pipeline_dim
from vedic.search.retriever import RetrieverSettings

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10
GRID = {
    "exact_mantra": (1.0, 2.0),
    "kw_passage": (0.25, 0.5, 1.0),
    "kw_roman": (0.25, 0.5, 1.0),
    "dense_passage": (1.0, 1.5, 2.0, 3.0),
}


class Precomputed:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self._vectors = vectors

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vectors[text] for text in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def half_of(qid: str) -> str:
    """`tune` or `confirm`, fixed by a hash of the question's ID."""
    return "tune" if hashlib.sha256(qid.encode()).digest()[0] % 2 == 0 else "confirm"


def right(hits: list[Hit], weights: dict[str, float], gold: str, index: MantraTextIndex) -> bool:
    ranked = [m.mantra_id for m in fuse_mantras(hits, weights, top=TOP)]
    return any(m == gold or index.same_text(m, gold) for m in ranked)


def test_e08_fusion_weights_tuned_on_one_half_confirmed_on_the_other() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    texts = list(dict.fromkeys(q["question"] for q in questions))
    settings = RetrieverSettings.from_pipeline()
    index = exact_index("mini")

    async def collect() -> list[list[Hit]]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        alias = dense_alias("mini")
        if not await client.collection_exists(alias):
            pytest.skip(f"no {alias} collection: run uv run vedic index load --scope mini")
        made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # the paid part
        dense = DensePassageArm(client, Precomputed(dict(zip(texts, made, strict=True))), alias)
        arms = [
            (ExactMantraArm(index), "exact_mantra"),
            (KeywordPassageArm(keyword), "kw_passage"),
            (KeywordRomanArm(keyword["roman"]), "kw_roman"),
            (dense, "dense_passage"),
        ]
        found = []
        for question in questions:
            u = understanding(question)
            per_arm = await asyncio.gather(*(arm.search(u, settings.k[name]) for arm, name in arms))
            found.append([hit for hits in per_arm for hit in hits])
        await client.close()
        return found

    hits = asyncio.run(collect())
    halves = [half_of(q["qid"]) for q in questions]

    def score(weights: dict[str, float], half: str, group: str | None = None) -> float:
        chosen = [
            right(h, weights, q["verse_id"], index)
            for h, q, hf in zip(hits, questions, halves, strict=True)
            if hf == half and (group is None or q["group"] == group)
        ]
        return round(sum(chosen) / len(chosen), 3) if chosen else 0.0

    names = list(GRID)
    grid = [dict(zip(names, values, strict=True)) for values in itertools.product(*GRID.values())]
    tuned = sorted(grid, key=lambda w: (-score(w, "tune"), -w["dense_passage"]))
    current = {name: settings.weights[name] for name in names}
    dense_only = {"exact_mantra": 0.0, "kw_passage": 0.0, "kw_roman": 0.0, "dense_passage": 1.0}
    groups = sorted({q["group"] for q in questions})

    def row(weights: dict[str, float]) -> dict[str, Any]:
        return {
            "weights": weights,
            "tune": score(weights, "tune"),
            "confirm": score(weights, "confirm"),
            "confirm_by_group": {g: score(weights, "confirm", g) for g in groups},
        }

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": {"tune": halves.count("tune"), "confirm": halves.count("confirm")},
        "grid_size": len(grid),
        "current": row(current),
        "dense_alone": row(dense_only),
        "best_on_tune": [row(w) for w in tuned[:5]],
    }
    out = get_settings().local_dir / "reports" / "b" / "e08_fusion_weights_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
