"""Experiment E1: vector size, 768, 1,536 or 3,072. Runs where the vectors are (D-60).

BUILD_PLAN section 5: "The smallest size within 0.01 of the best." The archive holds every
passage at the full 3,072 (vedic.search.vectors), so each size is the prefix of the same vector
at unit length (`shorten`, checked against the API on #97). This reads the mini library's vectors
from the archive and searches them exactly (brute-force cosine) at each size, so no extra
collection is built and quantization plays no part. It embeds the 360 regression questions once
at 3,072, in four calls: about 7,000 tokens, well under one US cent.

Mantra recall at 10, each question only as typed, same-text mantras count:
- the dense arm alone, at each size;
- all four arms fused (exact, keyword, Roman, dense), at each size.

Numbers only, to ../vedic-local/reports/b/e01_vector_size_mini.json.

    uv run pytest tests/integration/search/test_e01_vector_size_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.db import lib_read
from vedic.llm.config import model_book
from vedic.search.build import exact_index, indexes_root, vectors_root
from vedic.search.embed import GeminiEmbedder
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassage, passage_key
from vedic.search.retriever import RetrieverSettings
from vedic.search.vectors import FULL_DIM, VectorArchive

pytestmark = [pytest.mark.data, pytest.mark.paid]

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
SIZES = (768, 1536, 3072)
TOP = 10


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def unit_prefix(matrix: NDArray[np.float32], dim: int) -> NDArray[np.float32]:
    """The first `dim` columns of each row, each row at unit length (as `shorten` does)."""
    head = matrix[:, :dim]
    norms = np.linalg.norm(head, axis=1, keepdims=True)
    return (head / norms).astype(np.float32)


def right(ranked: list[str], gold: str, index: MantraTextIndex) -> bool:
    return any(m == gold or index.same_text(m, gold) for m in ranked[:TOP])


def test_e01_vector_size_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    model = model_book().embedding
    archive = VectorArchive(vectors_root(model.id), model_id=model.id)
    passages = [
        DensePassage(r.passage_id, r.mantra_id, r.work_id, r.lang, r.veda, r.text)
        for batch in lib_read.searched_passages("mini")
        for r in batch
    ]
    keys = [passage_key(p, model.id) for p in passages]
    if any(key not in archive for key in keys):
        pytest.skip("the mini library is not fully in this laptop's archive (#97)")
    documents = archive.get(keys)
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    texts = list(dict.fromkeys(q["question"] for q in questions))
    made = asyncio.run(GeminiEmbedder(FULL_DIM).embed_queries(texts))  # the paid part
    queries = np.asarray(made, dtype=np.float32)
    row_of = {text: i for i, text in enumerate(texts)}
    settings = RetrieverSettings.from_pipeline()
    k = settings.k
    index = exact_index("mini")
    exact, kw = ExactMantraArm(index), KeywordPassageArm(keyword)
    roman = KeywordRomanArm(keyword["roman"])

    async def unpaid(u: Understanding) -> list[Hit]:
        found = await asyncio.gather(
            exact.search(u, k["exact_mantra"]),
            kw.search(u, k["kw_passage"]),
            roman.search(u, k["kw_roman"]),
        )
        return [hit for arm in found for hit in arm]

    base = [asyncio.run(unpaid(understanding(q))) for q in questions]
    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(questions),
        "passages": len(passages),
        "by_size": {},
    }
    for dim in SIZES:
        docs, qs = unit_prefix(documents, dim), unit_prefix(queries, dim)
        alone: list[bool] = []
        fused: list[bool] = []
        by_group: dict[str, list[bool]] = {}
        for question, unpaid_hits in zip(questions, base, strict=True):
            scores = docs @ qs[row_of[question["question"]]]
            best = np.argsort(-scores)[: k["dense_passage"]]
            dense = [
                Hit(arm="dense_passage", unit="passage", unit_id=passages[i].passage_id,
                    mantra_id=passages[i].mantra_id, passage_id=passages[i].passage_id,
                    rank=rank, score=float(scores[i]))
                for rank, i in enumerate(best, 1)
            ]  # fmt: skip
            gold = question["verse_id"]
            a = right(
                [m.mantra_id for m in fuse_mantras(dense, settings.weights, top=TOP)], gold, index
            )
            f = right(
                [m.mantra_id for m in fuse_mantras(unpaid_hits + dense, settings.weights, top=TOP)],
                gold,
                index,
            )
            alone.append(a)
            fused.append(f)
            by_group.setdefault(question["group"], []).append(f)
        report["by_size"][str(dim)] = {
            "dense_alone": round(sum(alone) / len(alone), 3),
            "all_four": round(sum(fused) / len(fused), 3),
            "all_four_by_group": {
                g: round(sum(v) / len(v), 3) for g, v in sorted(by_group.items())
            },
        }
    out = get_settings().local_dir / "reports" / "b" / "e01_vector_size_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
