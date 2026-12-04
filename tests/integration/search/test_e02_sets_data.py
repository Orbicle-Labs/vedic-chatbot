"""Experiment E2: do the question-and-answer sets help search on the mini library, and with
which setting? (B2.1, #38, #283)

BUILD_PLAN section 5 keeps the `dense_question` arm if mantra-level recall rises by 0.03 or
more. The lead approved two runs of the mini library's sets, with thinking and without (#38).
Session A keeps an experiment's sets apart under `sets-experiments/<name>/`. This test measures
every store it finds, the product's and each experiment's, side by side, and the better one
picks the setting of the full run.

Runs where the vectors are (D-60). First each store's questions are embedded. The two lines
below print the estimate; the embedding itself is the same line with the ceiling it prints:

    uv run vedic embed questions --scope mini --max-usd 0
    uv run vedic embed questions --scope mini --experiment <name> --max-usd 0

Then:

    uv run pytest tests/integration/search/test_e02_sets_data.py -m "data and paid" -s

Built like E3. The 360 regression questions are embedded once as queries (under one cent).
Today's arms are collected once per question, and `dense_question` is an exact cosine search
over each store's archived question vectors, with the hit naming the set's passage and mantra.
The `dense_question` weight is tuned on one half of the questions and confirmed on the other,
with the halves of E8. A store whose questions are not all embedded is reported and left out.
Mantra recall at 10, same-text mantras count. Numbers only, to
../vedic-local/reports/b/e02_sets_mini.json.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from qdrant_client import AsyncQdrantClient

from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings, load_config
from vedic.knowledge import sets_run
from vedic.knowledge.for_search import sets_for_search
from vedic.llm.config import model_book
from vedic.search.build import dense_alias, exact_index, indexes_root, vectors_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassageArm, pipeline_dim
from vedic.search.retriever import RetrieverSettings
from vedic.search.sets_cards import SearchUnit, question_units
from vedic.search.vectors import VectorArchive

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10
BASE = ("exact_mantra", "kw_passage", "kw_roman", "dense_passage")
WEIGHTS = (0.5, 1.0, 2.0, 3.0)  # of `dense_question`
CHUNK = 20_000  # unit vectors scored at a time, so memory stays small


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
    """`tune` or `confirm`, fixed by a hash of the question's ID, as in E8."""
    return "tune" if hashlib.sha256(qid.encode()).digest()[0] % 2 == 0 else "confirm"


def right(hits: list[Hit], weights: dict[str, float], gold: str, index: MantraTextIndex) -> bool:
    ranked = [m.mantra_id for m in fuse_mantras(hits, weights, top=TOP)]
    return any(m == gold or index.same_text(m, gold) for m in ranked)


def set_stores() -> dict[str, Path]:
    """Every sets store with a sets file: the product's, then each experiment's by name."""
    found: dict[str, Path] = {}
    product = sets_run.store_dir()
    if (product / "sets.jsonl").is_file():
        found["product"] = product
    experiments = product.parent / "sets-experiments"
    if experiments.is_dir():
        for folder in sorted(experiments.iterdir()):
            if (folder / "sets.jsonl").is_file():
                found[folder.name] = folder
    return found


def nearest(
    units: Sequence[SearchUnit],
    archive: VectorArchive,
    model_id: str,
    queries: NDArray[np.float32],
    k: int,
) -> list[list[int]]:
    """For each query row, the indexes of its `k` nearest units by cosine, best first."""
    dim = queries.shape[1]
    keys = [unit.item().key(model_id) for unit in units]
    best_scores = np.full((len(queries), 0), -np.inf, dtype=np.float32)
    best_ids = np.zeros((len(queries), 0), dtype=np.int64)
    for start in range(0, len(keys), CHUNK):
        block = archive.get(keys[start : start + CHUNK])[:, :dim]
        block /= np.linalg.norm(block, axis=1, keepdims=True)  # as `shorten` does
        block_ids = np.broadcast_to(
            np.arange(start, start + len(block)), (len(queries), len(block))
        )
        scores = np.concatenate([best_scores, queries @ block.T], axis=1)
        ids = np.concatenate([best_ids, block_ids], axis=1)
        keep = np.argsort(-scores, axis=1)[:, :k]
        best_scores = np.take_along_axis(scores, keep, axis=1)
        best_ids = np.take_along_axis(ids, keep, axis=1)
    return [list(map(int, row)) for row in best_ids]


def question_hits(units: Sequence[SearchUnit], picks: list[int]) -> list[Hit]:
    return [
        Hit(
            arm="dense_question",
            unit="question",
            unit_id=units[i].unit_id,
            mantra_id=units[i].mantra_id,
            passage_id=units[i].passage_id,
            rank=rank,
            score=0.0,
        )
        for rank, i in enumerate(picks, 1)
    ]


def test_e02_each_sets_store_tuned_on_one_half_confirmed_on_the_other() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    stores = set_stores()
    if not stores:
        pytest.skip("no sets yet (#38)")
    model_id = model_book().embedding.id
    archive = VectorArchive(vectors_root(model_id), model_id=model_id)
    measurable: dict[str, list[SearchUnit]] = {}
    not_embedded: dict[str, int] = {}
    for name, root in stores.items():
        units = question_units(sets_for_search("mini", root=root))
        gaps = sum(1 for u in units if u.item().key(model_id) not in archive)
        if gaps or not units:
            not_embedded[name] = gaps
        else:
            measurable[name] = units
    if not measurable:
        pytest.skip(f"no sets store is fully embedded yet: {not_embedded}")
    arms_config = load_config("pipeline")["arms"]
    k = {name: int(arms_config[name]["k"]) for name in (*BASE, "dense_question")}
    settings = RetrieverSettings.from_pipeline()
    lines = QUESTIONS.read_text(encoding="utf-8").split("\n")
    questions = [json.loads(line) for line in lines if line.strip()]
    texts = list(dict.fromkeys(q["question"] for q in questions))
    index = exact_index("mini")

    async def collect() -> tuple[list[list[Hit]], dict[str, list[float]]]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        try:
            alias = dense_alias("mini")
            if not await client.collection_exists(alias):
                pytest.skip(f"no {alias} collection: run uv run vedic index load --scope mini")
            made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # the paid part
            vectors = dict(zip(texts, made, strict=True))
            dense = DensePassageArm(client, Precomputed(vectors), alias)
            arms = [
                (ExactMantraArm(index), "exact_mantra"),
                (KeywordPassageArm(keyword), "kw_passage"),
                (KeywordRomanArm(keyword["roman"]), "kw_roman"),
                (dense, "dense_passage"),
            ]
            found = []
            for question in questions:
                u = understanding(question)
                per_arm = await asyncio.gather(*(arm.search(u, k[name]) for arm, name in arms))
                found.append([hit for hits in per_arm for hit in hits])
            return found, vectors
        finally:
            await client.close()

    base_hits, vectors = asyncio.run(collect())
    queries = np.array([vectors[q["question"]] for q in questions], dtype=np.float32)
    queries /= np.linalg.norm(queries, axis=1, keepdims=True)
    halves = [half_of(q["qid"]) for q in questions]
    confirm = [i for i, hf in enumerate(halves) if hf == "confirm"]
    groups = sorted({q["group"] for q in questions})
    base = {name: settings.weights[name] for name in BASE}

    def outcome(hits: list[list[Hit]], weights: dict[str, float]) -> list[bool]:
        golds = (q["verse_id"] for q in questions)
        return [right(h, weights, gold, index) for h, gold in zip(hits, golds, strict=True)]

    def share(results: list[bool], half: str, group: str | None = None) -> float:
        chosen = [
            r
            for r, q, hf in zip(results, questions, halves, strict=True)
            if hf == half and (group is None or q["group"] == group)
        ]
        return round(sum(chosen) / len(chosen), 3) if chosen else 0.0

    today = outcome(base_hits, {**base, "dense_question": 0.0})

    def row(weight: float, results: list[bool]) -> dict[str, Any]:
        return {
            "dense_question": weight,
            "tune": share(results, "tune"),
            "confirm": share(results, "confirm"),
            "confirm_by_group": {g: share(results, "confirm", g) for g in groups},
            "confirm_won": sum(1 for i in confirm if results[i] and not today[i]),
            "confirm_lost": sum(1 for i in confirm if today[i] and not results[i]),
        }

    by_store: dict[str, Any] = {}
    for name, units in measurable.items():
        picks = nearest(units, archive, model_id, queries, k["dense_question"])
        hits = [
            [*h, *question_hits(units, chosen)] for h, chosen in zip(base_hits, picks, strict=True)
        ]
        rows = [row(w, outcome(hits, {**base, "dense_question": w})) for w in WEIGHTS]
        by_store[name] = {
            "sets": len({u.unit_id for u in units}),
            "questions_embedded": len(units),
            "passages_with_a_set": len({u.passage_id for u in units}),
            "best_on_tune": sorted(rows, key=lambda r: (-r["tune"], r["dense_question"]))[0],
            "every_weight": rows,
        }
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": {"tune": halves.count("tune"), "confirm": halves.count("confirm")},
        "today": row(0.0, today),
        "stores": by_store,
        "not_embedded": not_embedded,
        "rule": "keep dense_question if recall on the confirming half rises by 0.03 or more",
    }
    out = get_settings().local_dir / "reports" / "b" / "e02_sets_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
