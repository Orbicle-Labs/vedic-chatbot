"""Experiment E7 (task B2.6): do search-only translations add anything? Runs where the vectors are.

BUILD_PLAN section 5: "Cross-language recall rises by 0.03 or more. Otherwise dropped." The
sets and cards are not in yet, so this measures the translations on top of today's four arms.
B2.7 measures them again on top of sets and cards.

The arms' hits are collected once per question. The 360 regression questions are embedded once
as queries, in four calls, under one US cent, and the same vectors serve both dense arms. Then
these are fused at no cost: the four arms of `config/pipeline.yaml` (exact, keyword, Roman,
dense), against the same plus `dense_translation` at three weights.

Cross-language: a question whose language (en, or hi for Hindi and Roman Hindi) differs from
its gold passage's language (`chunk_lang`). Mantra recall at 10, same-text mantras count.
Numbers only, to ../vedic-local/reports/b/e07_translations_mini.json.

Needs `passages_mini` and `translations_mini` (`vedic embed translations`, then
`vedic index load --collection translations`).

    uv run pytest tests/integration/search/test_e07_translations_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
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
from vedic.search.translations import COLLECTION, DenseTranslationArm

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10
TRANSLATION_WEIGHTS = (0.5, 1.0, 2.0)
K_TRANSLATION = 50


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


def cross_language(question: dict[str, Any]) -> bool:
    asked = "hi" if question["q_lang"].startswith("hi") else "en"
    return asked != question["chunk_lang"]


def right(hits: list[Hit], weights: dict[str, float], gold: str, index: MantraTextIndex) -> bool:
    ranked = [m.mantra_id for m in fuse_mantras(hits, weights, top=TOP)]
    return any(m == gold or index.same_text(m, gold) for m in ranked)


def test_e07_search_only_translations_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    texts = list(dict.fromkeys(q["question"] for q in questions))
    settings = RetrieverSettings.from_pipeline()
    index = exact_index("mini")

    async def collect() -> tuple[list[list[Hit]], list[list[Hit]]]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        passages, copies = dense_alias("mini"), dense_alias("mini", COLLECTION)
        for alias in (passages, copies):
            if not await client.collection_exists(alias):
                pytest.skip(f"no {alias} collection: run uv run vedic index load")
        made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # the paid part
        shared = Precomputed(dict(zip(texts, made, strict=True)))
        four = [
            (ExactMantraArm(index), settings.k["exact_mantra"]),
            (KeywordPassageArm(keyword), settings.k["kw_passage"]),
            (KeywordRomanArm(keyword["roman"]), settings.k["kw_roman"]),
            (DensePassageArm(client, shared, passages), settings.k["dense_passage"]),
        ]
        translation = DenseTranslationArm(client, shared, copies)
        base_hits, translation_hits = [], []
        for question in questions:
            u = understanding(question)
            found = await asyncio.gather(*(arm.search(u, k) for arm, k in four))
            base_hits.append([hit for arm_hits in found for hit in arm_hits])
            translation_hits.append(await translation.search(u, K_TRANSLATION))
        await client.close()
        return base_hits, translation_hits

    base_hits, translation_hits = asyncio.run(collect())
    setups: dict[str, tuple[dict[str, float], bool]] = {"four_arms": (settings.weights, False)}
    for weight in TRANSLATION_WEIGHTS:
        setups[f"with_translations_{weight}"] = (
            {**settings.weights, "dense_translation": weight},
            True,
        )
    groups = sorted({q["group"] for q in questions})

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3) if values else 0.0

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(questions),
        "cross_language_questions": sum(cross_language(q) for q in questions),
        "setups": {},
    }
    for name, (weights, with_copies) in setups.items():
        results = [
            right(b + (t if with_copies else []), weights, q["verse_id"], index)
            for b, t, q in zip(base_hits, translation_hits, questions, strict=True)
        ]
        report["setups"][name] = {
            "all": share(results),
            "cross_language": share(
                [r for r, q in zip(results, questions, strict=True) if cross_language(q)]
            ),
            "same_language": share(
                [r for r, q in zip(results, questions, strict=True) if not cross_language(q)]
            ),
            "by_group": {
                g: share([r for r, q in zip(results, questions, strict=True) if q["group"] == g])
                for g in groups
            },
        }
    out = get_settings().local_dir / "reports" / "b" / "e07_translations_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
