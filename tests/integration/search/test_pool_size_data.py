"""E9, the pool size (#88, C4.1, BUILD_PLAN section 5): how often the right mantra, and the
expected record, are still in the pool at 20 to 120 passages.

The selector's time follows the pool's size, so a smaller pool is faster. This measures the
ceiling the selector can reach at each size: the mini library, each question as typed (no
understand-step forms). The pool is built in order and stops at its limit, so its first N
passages are the pool a limit of N would give. The limit is raised to the largest size for the
run only. Numbers only, to ../vedic-local/reports/b/.

- The right mantra in the pool, 360 regression questions, no model, no dense arm. Same-text
  mantras count. `pool_size_mini.json`.
- The expected record in the pool (`sanskrit100`: the Sanskrit record; `regression360`: its
  record), no model, no dense arm. `pool_size_records_mini.json`.
- The same with the dense arm on the question as typed, as the service searches. One embedding
  per question, under one cent; runs where the vectors are (D-60).
  `pool_size_records_dense_mini.json`.

    uv run pytest tests/integration/search/test_pool_size_data.py -m "data and not paid" -s
    uv run pytest tests/integration/search/test_pool_size_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from qdrant_client import AsyncQdrantClient

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import Candidate, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.search.build import dense_alias, exact_index, indexes_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassageArm, pipeline_dim
from vedic.search.retriever import PipelineRetriever, RetrieverSettings
from vedic.search.store import DbPassageStore

pytestmark = pytest.mark.data

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
SIZES = (20, 40, 50, 60, 80, 120)  # E9 asks 50, 80 or 120


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def first_right(pool: list[Candidate], gold: str, index: MantraTextIndex) -> int | None:
    """The position (from 1) of the first passage of the right mantra, or None."""
    for position, candidate in enumerate(pool, start=1):
        mantra = candidate.passage.mantra_id
        if mantra == gold or index.same_text(mantra, gold):
            return position
    return None


def test_the_pool_at_20_to_120_passages_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    index = exact_index("mini")
    arms: list[SearchArm] = [
        ExactMantraArm(index),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    # The pool's limit is raised for this run only, so its first N passages are the pool a
    # limit of N gives, up to the largest size asked. config/pipeline.yaml is not changed.
    settings = replace(RetrieverSettings.from_pipeline(), max_passages=max(SIZES))
    retriever = PipelineRetriever(arms, DbPassageStore("mini"), settings)
    lines = QUESTIONS.read_text(encoding="utf-8").split("\n")
    questions = [json.loads(line) for line in lines if line.strip()]

    async def run_all() -> list[tuple[str, int | None, int]]:
        found = []
        for question in questions:
            pool = await retriever.retrieve(understanding(question))
            found.append(
                (question["group"], first_right(pool, question["verse_id"], index), len(pool))
            )
        return found

    results = asyncio.run(run_all())
    groups = sorted({group for group, _, _ in results})

    def share(rows: list[tuple[str, int | None, int]], size: int) -> float:
        return round(sum(1 for _, at, _ in rows if at is not None and at <= size) / len(rows), 3)

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(results),
        "arms": [arm.name for arm in arms],
        "twins_per_hit": settings.twins_per_hit,
        "right_mantra_in_pool": {
            "all": {str(size): share(results, size) for size in SIZES},
            **{
                group: {
                    str(size): share([r for r in results if r[0] == group], size) for size in SIZES
                }
                for group in groups
            },
        },
        "pool_size_median": sorted(n for _, _, n in results)[len(results) // 2],
        "first_right_position_median": sorted(at for _, at, _ in results if at is not None)[
            len([r for r in results if r[1] is not None]) // 2
        ],
    }
    out = get_settings().local_dir / "reports" / "b" / "pool_size_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def record_cases() -> dict[str, list[dict[str, str]]]:
    """The expected record of each question, as E4's second part reads it."""
    sets = REPO_ROOT / "evals" / "sets"

    def read(name: str) -> list[dict[str, Any]]:
        lines = (sets / name).read_text(encoding="utf-8").split("\n")
        return [json.loads(line) for line in lines if line.strip()]

    regression = [
        {"text": r["question"], "language": r["q_lang"], "record": r["record_id"]}
        for r in read("regression360.jsonl")
    ]
    sanskrit = [
        {
            "text": r["question"],
            "language": r["language"],
            "record": f"{r['work_ids'][0]}|{r['mantra_keys'][0]}|1",
        }
        for r in read("sanskrit100.jsonl")
    ]
    return {"sanskrit100": sanskrit, "regression360": regression}


def test_the_expected_record_in_the_pool_at_20_to_120_passages() -> None:
    """E9's record half: the selector can pick only a record that is in the pool, and the pool
    stayed at 80 because records fell at 40 (#102). Does 120 add records? Same arms and kept
    twin setting (`pool.twins_per_hit`) as config/pipeline.yaml, no model."""
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword or not (REPO_ROOT / "evals" / "sets" / "sanskrit100.jsonl").exists():
        pytest.skip("needs the Roman copy and sanskrit100")
    arms: list[SearchArm] = [
        ExactMantraArm(exact_index("mini")),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    settings = replace(RetrieverSettings.from_pipeline(), max_passages=max(SIZES))
    retriever = PipelineRetriever(arms, DbPassageStore("mini"), settings)

    async def run(items: list[dict[str, str]]) -> dict[str, float]:
        positions: list[int | None] = []
        for case in items:
            language = case["language"]
            u = Understanding(
                route=Route.SPECIFIC,
                user_language="hi" if language.startswith("hi") else "en",
                user_script="Deva" if language == "hi" else "Latn",
                standalone_question=case["text"],
                forms=QuestionForms(original=case["text"]),
            )
            pool = await retriever.retrieve(u)
            at = next(
                (n for n, c in enumerate(pool, start=1) if c.passage.record_id == case["record"]),
                None,
            )
            positions.append(at)
        return {
            str(size): round(
                sum(1 for at in positions if at is not None and at <= size) / len(items), 3
            )
            for size in SIZES
        }

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "arms": [arm.name for arm in arms],
        "twins_per_hit": settings.twins_per_hit,
        "record_in_pool": {name: asyncio.run(run(items)) for name, items in record_cases().items()},
    }
    out = get_settings().local_dir / "reports" / "b" / "pool_size_records_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


class Precomputed:
    """Question vectors made once, in one call, and handed to the dense arm."""

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self._vectors = vectors

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vectors[text] for text in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


@pytest.mark.paid
def test_the_expected_record_in_the_pool_at_20_to_120_passages_with_the_dense_arm() -> None:
    """E9 as the service searches: the same measure with the dense arm on the question as typed
    (`embedding.query_forms: typed`) and today's weights. Runs where the vectors are (D-60).
    One embedding of each question, under one cent in all; no other model call."""
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword or not (REPO_ROOT / "evals" / "sets" / "sanskrit100.jsonl").exists():
        pytest.skip("needs the Roman copy and sanskrit100")
    settings = replace(RetrieverSettings.from_pipeline(), max_passages=max(SIZES))
    cases = record_cases()

    async def run() -> dict[str, Any]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        try:
            return await measure(client)
        finally:
            await client.close()  # on a skip or a failed embedding call too (A on #233)

    async def measure(client: AsyncQdrantClient) -> dict[str, Any]:
        alias = dense_alias("mini")
        if not await client.collection_exists(alias):
            pytest.skip(f"no {alias} collection: run uv run vedic index load --scope mini")
        texts = list(dict.fromkeys(case["text"] for items in cases.values() for case in items))
        made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # paid, under a cent
        dense = DensePassageArm(
            client, Precomputed(dict(zip(texts, made, strict=True))), alias, "typed"
        )
        arms: list[SearchArm] = [
            ExactMantraArm(exact_index("mini")),
            KeywordPassageArm(keyword),
            KeywordRomanArm(keyword["roman"]),
            dense,
        ]
        retriever = PipelineRetriever(arms, DbPassageStore("mini"), settings)
        found: dict[str, Any] = {}
        for name, items in cases.items():
            positions: list[int | None] = []
            for case in items:
                language = case["language"]
                u = Understanding(
                    route=Route.SPECIFIC,
                    user_language="hi" if language.startswith("hi") else "en",
                    user_script="Deva" if language == "hi" else "Latn",
                    standalone_question=case["text"],
                    forms=QuestionForms(original=case["text"]),
                )
                pool = await retriever.retrieve(u)
                positions.append(
                    next(
                        (n for n, c in enumerate(pool, 1) if c.passage.record_id == case["record"]),
                        None,
                    )
                )
            found[name] = {
                str(size): round(
                    sum(1 for at in positions if at is not None and at <= size) / len(items), 3
                )
                for size in SIZES
            }
        return {"arms": [arm.name for arm in arms], "record_in_pool": found}

    measured = asyncio.run(run())
    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "twins_per_hit": settings.twins_per_hit,
        **measured,
    }
    out = get_settings().local_dir / "reports" / "b" / "pool_size_records_dense_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
