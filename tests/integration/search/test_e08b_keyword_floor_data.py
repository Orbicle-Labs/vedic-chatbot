"""Experiment E8b: a floor for the keyword arms in the top mantras (#363).

With E8's weights (keyword 0.25, Roman 1.0, dense 2.0, RRF k 60), a mantra that only a keyword
arm finds, even at rank 1, ranks below every mantra in the dense arm's top 50. In G2's full run
two of the selector's wrong declines (q1005, q1084) had their gold mantra at keyword rank 3 and
1 and were absent or low in the pool. `fusion.with_floor` lifts each named arm's best `n`
mantras into the top 12, at most 2 of them, so the first 10 never move. This measures it.

Runs where the vectors are (D-60), built like E3 on top of the sets: the 360 regression
questions are embedded once as queries (under one cent), the hits of today's arms and of
`dense_question` (at the weight E2 kept, from the archived set-question vectors) are collected
once per question, and every floor setting is computed from them at no cost.

Two measures, each question as typed, same-text mantras count:
- `pool12`: the gold mantra is among the top 12 mantras, which fill the selector's pool;
- `recall10`: it is among the first 10, as E8 measures.

The line, written before the run (docs/experiments/E08b-keyword-floor.md): the setting with the
best `pool12` on the tuning half, ties to fewer arms and then the smaller `n`, is kept if on the
confirming half `pool12` rises by 0.03 or more, `recall10` does not fall, and no question group
loses more than one question.
Numbers only, to ../vedic-local/reports/b/e08b_keyword_floor_mini.json.

    uv run pytest tests/integration/search/test_e08b_keyword_floor_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from qdrant_client import AsyncQdrantClient

from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings, load_config
from vedic.knowledge.for_search import sets_for_search
from vedic.llm.config import model_book
from vedic.search.build import dense_alias, exact_index, indexes_root, vectors_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import MantraScore, fuse_mantras, with_floor
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassageArm, pipeline_dim
from vedic.search.retriever import RetrieverSettings
from vedic.search.sets_cards import SearchUnit, question_units
from vedic.search.vectors import VectorArchive

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
BASE = ("exact_mantra", "kw_passage", "kw_roman", "dense_passage")
E2_KEPT = 2.0  # `dense_question`'s weight, kept by E2 on 4 Dec (#284)
FLOOR_ARMS = (
    ("kw_passage",),
    ("kw_passage", "kw_roman"),
    ("kw_passage", "kw_roman", "exact_mantra"),
)
FLOOR_N = (1, 2)
RESERVED = 2
RECALL_AT = 10
KEYWORD_TOP = 3  # "found by a keyword arm": at its rank 3 or better
CHUNK = 20_000
ALL = 100_000  # fuse_mantras' `top` that keeps the whole order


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


def nearest(
    units: Sequence[SearchUnit],
    archive: VectorArchive,
    model_id: str,
    queries: NDArray[np.float32],
    k: int,
) -> list[list[int]]:
    """For each query row, the indexes of its `k` nearest units by cosine, best first (E3)."""
    dim = queries.shape[1]
    keys = [unit.item().key(model_id) for unit in units]
    best_scores = np.full((len(queries), 0), -np.inf, dtype=np.float32)
    best_ids = np.zeros((len(queries), 0), dtype=np.int64)
    for start in range(0, len(keys), CHUNK):
        block = archive.get(keys[start : start + CHUNK])[:, :dim]
        block /= np.linalg.norm(block, axis=1, keepdims=True)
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


def is_gold(mantra_id: str, gold: str, index: MantraTextIndex) -> bool:
    return mantra_id == gold or index.same_text(mantra_id, gold)


def test_e08b_a_keyword_floor_tuned_on_one_half_confirmed_on_the_other() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    model_id = model_book().embedding.id
    archive = VectorArchive(vectors_root(model_id), model_id=model_id)
    try:
        asked_units = question_units(sets_for_search("mini"))
    except FileNotFoundError as missing:
        pytest.skip(f"no sets yet (#38): {missing}")
    gaps = sum(1 for u in asked_units if u.item().key(model_id) not in archive)
    if gaps or not asked_units:
        pytest.skip(f"{gaps} of {len(asked_units)} set questions are not embedded yet")
    arms_config = load_config("pipeline")["arms"]
    k = {name: int(arms_config[name]["k"]) for name in (*BASE, "dense_question")}
    settings = RetrieverSettings.from_pipeline()
    top = settings.top_mantras
    weights = {**{name: settings.weights[name] for name in BASE}, "dense_question": E2_KEPT}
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
            arms = [
                (ExactMantraArm(index), "exact_mantra"),
                (KeywordPassageArm(keyword), "kw_passage"),
                (KeywordRomanArm(keyword["roman"]), "kw_roman"),
                (DensePassageArm(client, Precomputed(vectors), alias), "dense_passage"),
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
    asked = nearest(asked_units, archive, model_id, queries, k["dense_question"])
    for found, chosen in zip(hits, asked, strict=True):
        found.extend(question_hits(asked_units, chosen))
    orders: list[list[MantraScore]] = [fuse_mantras(h, weights, top=ALL) for h in hits]
    golds = [q["verse_id"] for q in questions]
    halves = [half_of(q["qid"]) for q in questions]
    groups = sorted({q["group"] for q in questions})

    def outcome(arms: Sequence[str], n: int) -> list[tuple[bool, bool]]:
        """(pool12, recall10) for each question."""
        rows = []
        for order, gold in zip(orders, golds, strict=True):
            chosen = [m.mantra_id for m in with_floor(order, arms, n, top, RESERVED if arms else 0)]
            rows.append(
                (
                    any(is_gold(m, gold, index) for m in chosen),
                    any(is_gold(m, gold, index) for m in chosen[:RECALL_AT]),
                )
            )
        return rows

    def share(
        rows: list[tuple[bool, bool]], which: int, half: str, group: str | None = None
    ) -> float:
        chosen = [
            r[which]
            for r, q, hf in zip(rows, questions, halves, strict=True)
            if hf == half and (group is None or q["group"] == group)
        ]
        return round(sum(chosen) / len(chosen), 3) if chosen else 0.0

    today = outcome((), 0)
    settings_grid = [(arms, n) for arms in FLOOR_ARMS for n in FLOOR_N]
    results = {(arms, n): outcome(arms, n) for arms, n in settings_grid}
    confirm = [i for i, hf in enumerate(halves) if hf == "confirm"]

    def row(arms: Sequence[str], n: int, rows: list[tuple[bool, bool]]) -> dict[str, Any]:
        return {
            "floor_arms": list(arms),
            "n": n,
            "tune_pool12": share(rows, 0, "tune"),
            "confirm_pool12": share(rows, 0, "confirm"),
            "confirm_recall10": share(rows, 1, "confirm"),
            "confirm_pool12_by_group": {g: share(rows, 0, "confirm", g) for g in groups},
            "confirm_won": sum(1 for i in confirm if rows[i][0] and not today[i][0]),
            "confirm_lost": sum(1 for i in confirm if today[i][0] and not rows[i][0]),
            "confirm_lost_by_group": {
                g: sum(
                    1
                    for i in confirm
                    if questions[i]["group"] == g and today[i][0] and not rows[i][0]
                )
                for g in groups
            },
        }

    def keyword_only_lost(half: str) -> int:
        """Questions whose gold a keyword arm has at rank 3 or better, outside today's top 12."""
        count = 0
        for order, gold, hf in zip(orders, golds, halves, strict=True):
            if hf != half:
                continue
            ids = [m.mantra_id for m in order[:top]]
            if any(is_gold(m, gold, index) for m in ids):
                continue
            count += any(
                is_gold(m.mantra_id, gold, index)
                and min(m.best_ranks.get(a, KEYWORD_TOP + 1) for a in ("kw_passage", "kw_roman"))
                <= KEYWORD_TOP
                for m in order
            )
        return count

    tuned = sorted(
        settings_grid,
        key=lambda s: (-share(results[s], 0, "tune"), len(s[0]), s[1]),
    )
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": {"tune": halves.count("tune"), "confirm": halves.count("confirm")},
        "weights": weights,
        "top_mantras": top,
        "reserved": RESERVED,
        "keyword_only_lost": {h: keyword_only_lost(h) for h in ("tune", "confirm")},
        "today": row((), 0, today),
        "settings_by_tune": [row(arms, n, results[(arms, n)]) for arms, n in tuned],
        "rule": (
            "keep the best setting on the tuning half if, on the confirming half, pool12 rises"
            " by 0.03 or more, recall10 does not fall, and no group loses more than one question"
        ),
    }
    out = get_settings().local_dir / "reports" / "b" / "e08b_keyword_floor_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
