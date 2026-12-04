"""Experiment E3: do the study cards help search on the mini library? (B2.2, #139, #283)

BUILD_PLAN section 5 keeps the card arms if mantra-level recall rises by 0.03 or more. Runs
where the vectors are (D-60), once the mini library's cards are made (#139) and embedded:

    uv run vedic embed cards --scope mini --max-usd 0

The line above prints the estimate. The embedding itself is the same line with the ceiling it
prints. Then:

    uv run pytest tests/integration/search/test_e03_cards_data.py -m "data and paid" -s

Built like E8. The 360 regression questions are embedded once as queries (under one cent).
The hits of today's arms (exact, keyword, Roman and the dense passage arm, through
`passages_mini`) and of the two card arms are collected once per question. Then every setting
of the card weights is fused from them, at no cost. `dense_card` is an exact cosine search over
the archived card vectors, shortened as a load stores them. `kw_card` is BM25 over the card
documents, built in a temporary folder. So E3 needs no `cards_mini` collection and leaves no
index behind.

The card weights are tuned on one half of the questions and confirmed on the other, with the
halves of E8. Today's weights stay as E8 set them. Mantra recall at 10, same-text mantras
count. Numbers only, to ../vedic-local/reports/b/e03_cards_mini.json.

The second test measures the cards again on top of the sets (E03's "what would change it"):
today's arms plus `dense_question` at the weight E2 kept, from the archived question vectors,
as E2 measures it. The same grid, the same halves and the same tie-break, all written before
the run. It needs the mini library's set questions embedded (#38, #284). Numbers only, to
../vedic-local/reports/b/e03_cards_on_sets_mini.json. To run one of the two, add
`-k on_top_of_the_sets` or `-k one_half`.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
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
from vedic.knowledge.for_search import cards_for_search, sets_for_search
from vedic.llm.config import model_book
from vedic.search.build import dense_alias, exact_index, indexes_root, vectors_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, build_indexes, load_indexes
from vedic.search.qdrant import DensePassageArm, pipeline_dim
from vedic.search.retriever import RetrieverSettings
from vedic.search.sets_cards import (
    KeywordCardArm,
    SearchUnit,
    card_rows,
    card_units,
    question_units,
)
from vedic.search.vectors import VectorArchive

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10
BASE = ("exact_mantra", "kw_passage", "kw_roman", "dense_passage")
GRID = {"dense_card": (0.5, 1.0, 2.0, 3.0), "kw_card": (0.0, 0.25, 0.5, 1.0)}
CHUNK = 20_000  # unit vectors scored at a time, so memory stays small
E2_KEPT = 2.0  # `dense_question`'s weight, kept by E2 on 4 Dec (#284, docs/experiments/E02-sets.md)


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
        scores = np.concatenate([best_scores, queries @ block.T], axis=1)
        ids = np.concatenate(
            [
                best_ids,
                np.broadcast_to(
                    np.arange(start, start + len(block)), scores[:, -len(block) :].shape
                ),
            ],
            axis=1,
        )
        keep = np.argsort(-scores, axis=1)[:, :k]
        best_scores = np.take_along_axis(scores, keep, axis=1)
        best_ids = np.take_along_axis(ids, keep, axis=1)
    return [list(map(int, row)) for row in best_ids]


def card_hits(units: Sequence[SearchUnit], picks: list[int], scores_k: int) -> list[Hit]:
    return [
        Hit(
            arm="dense_card",
            unit="card",
            unit_id=units[i].unit_id,
            mantra_id=units[i].mantra_id,
            rank=rank,
            score=0.0,
        )
        for rank, i in enumerate(picks[:scores_k], 1)
    ]


def question_hits(units: Sequence[SearchUnit], picks: list[int]) -> list[Hit]:
    """As E2 makes them: each picked set question names its mantra and its passage."""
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


def test_e03_the_card_arms_tuned_on_one_half_confirmed_on_the_other(tmp_path: Path) -> None:
    measure(tmp_path, on_sets=False)


def test_e03_again_on_top_of_the_sets_kept_by_e2(tmp_path: Path) -> None:
    measure(tmp_path, on_sets=True)


def measure(tmp_path: Path, *, on_sets: bool) -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    try:
        units = card_units(cards_for_search("mini"))
    except FileNotFoundError as missing:
        pytest.skip(f"no cards yet (#139): {missing}")
    model_id = model_book().embedding.id
    archive = VectorArchive(vectors_root(model_id), model_id=model_id)
    unembedded = [u for u in units if u.item().key(model_id) not in archive]
    if unembedded:
        pytest.skip(f"{len(unembedded)} of {len(units)} card documents are not embedded yet")
    asked_units: list[SearchUnit] = []
    if on_sets:
        try:
            asked_units = question_units(sets_for_search("mini"))
        except FileNotFoundError as missing:
            pytest.skip(f"no sets yet (#38): {missing}")
        gaps = sum(1 for u in asked_units if u.item().key(model_id) not in archive)
        if gaps or not asked_units:
            pytest.skip(f"{gaps} of {len(asked_units)} set questions are not embedded yet")
    build_indexes(card_rows(units), tmp_path / "cards")
    kw_card = KeywordCardArm(load_indexes(tmp_path / "cards"))
    arms_config = load_config("pipeline")["arms"]
    k = {name: int(arms_config[name]["k"]) for name in (*BASE, *GRID, "dense_question")}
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
                (kw_card, "kw_card"),
            ]
            found = []
            for question in questions:
                u = understanding(question)
                per_arm = await asyncio.gather(*(arm.search(u, k[name]) for arm, name in arms))
                found.append([hit for hits in per_arm for hit in hits])
            return found, vectors
        finally:
            await client.close()

    hits, vectors = asyncio.run(collect())
    queries = np.array([vectors[q["question"]] for q in questions], dtype=np.float32)
    queries /= np.linalg.norm(queries, axis=1, keepdims=True)
    picks = nearest(units, archive, model_id, queries, k["dense_card"])
    for found, chosen in zip(hits, picks, strict=True):
        found.extend(card_hits(units, chosen, k["dense_card"]))
    if on_sets:
        asked = nearest(asked_units, archive, model_id, queries, k["dense_question"])
        for found, chosen in zip(hits, asked, strict=True):
            found.extend(question_hits(asked_units, chosen))

    halves = [half_of(q["qid"]) for q in questions]
    groups = sorted({q["group"] for q in questions})
    base = {name: settings.weights[name] for name in BASE}
    if on_sets:
        base["dense_question"] = E2_KEPT

    def outcome(weights: dict[str, float]) -> list[bool]:
        return [
            right(h, weights, q["verse_id"], index) for h, q in zip(hits, questions, strict=True)
        ]

    def share(results: list[bool], half: str, group: str | None = None) -> float:
        chosen = [
            r
            for r, q, hf in zip(results, questions, halves, strict=True)
            if hf == half and (group is None or q["group"] == group)
        ]
        return round(sum(chosen) / len(chosen), 3) if chosen else 0.0

    current = {**base, "dense_card": 0.0, "kw_card": 0.0}
    grid = [
        {**base, **dict(zip(GRID, values, strict=True))}
        for values in itertools.product(*GRID.values())
    ]
    results = {json.dumps(w, sort_keys=True): outcome(w) for w in [current, *grid]}

    def row(weights: dict[str, float]) -> dict[str, Any]:
        r = results[json.dumps(weights, sort_keys=True)]
        now = results[json.dumps(current, sort_keys=True)]
        confirm = [i for i, hf in enumerate(halves) if hf == "confirm"]
        return {
            "card_weights": {name: weights[name] for name in GRID},
            "tune": share(r, "tune"),
            "confirm": share(r, "confirm"),
            "confirm_by_group": {g: share(r, "confirm", g) for g in groups},
            "confirm_won": sum(1 for i in confirm if r[i] and not now[i]),
            "confirm_lost": sum(1 for i in confirm if now[i] and not r[i]),
        }

    tuned = sorted(
        grid,
        key=lambda w: (
            -share(results[json.dumps(w, sort_keys=True)], "tune"),
            w["dense_card"] + w["kw_card"],
        ),
    )
    carded = {u.mantra_id for u in units}
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "cards": len({u.unit_id for u in units}),
        "card_documents": len(units),
        "gold_mantras_with_a_card": round(
            sum(1 for q in questions if q["verse_id"] in carded) / len(questions), 3
        ),
        "questions": {"tune": halves.count("tune"), "confirm": halves.count("confirm")},
        "on_top_of": base,
        "today": row(current),
        "best_on_tune": [row(w) for w in tuned[:5]],
        "rule": "keep the card arms if recall on the confirming half rises by 0.03 or more",
    }
    name = "e03_cards_on_sets_mini.json" if on_sets else "e03_cards_mini.json"
    out = get_settings().local_dir / "reports" / "b" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
