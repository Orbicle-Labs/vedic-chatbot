"""B3.3 / C on #156: does the dense arm need the understand step's forms, or is the question as
typed enough? Runs where the vectors are (D-60).

The question as typed is known before the understand step runs. If its vector alone ranks about
as well as the vectors of all three forms, the dense arm could embed it while understand runs,
in parallel, and save about 0.9 s of the time to the first sentence (#156).

For 100 regression questions (the first 25 of each group by question ID), this runs session C's
understand step once each (one Haiku call, about $0.003, so about $0.30 in all). It embeds every
distinct form once (a few calls, under one cent), then fuses with today's weights twice: the
keyword arms on all forms in both, and the dense arm either on all forms (today) or on the typed
question only. Mantra recall at 10, same-text mantras count. Numbers only, to
../vedic-local/reports/b/typed_form_mini.json.

    uv run pytest tests/integration/search/test_typed_form_data.py -m "data and paid" -s
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from qdrant_client import AsyncQdrantClient

from vedic.answer.understand import understand
from vedic.contracts.models import Hit, QuestionForms, Understanding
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
PER_GROUP = 25
TOP = 10


class Precomputed:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self._vectors = vectors

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vectors[text] for text in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


def chosen(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    picked: list[dict[str, Any]] = []
    for group in sorted({q["group"] for q in questions}):
        picked += sorted((q for q in questions if q["group"] == group), key=lambda q: q["qid"])[
            :PER_GROUP
        ]
    return picked


def typed_only(u: Understanding) -> Understanding:
    return u.model_copy(update={"forms": QuestionForms(original=u.forms.original)})


def right(hits: list[Hit], weights: dict[str, float], gold: str, index: MantraTextIndex) -> bool:
    ranked = [m.mantra_id for m in fuse_mantras(hits, weights, top=TOP)]
    return any(m == gold or index.same_text(m, gold) for m in ranked)


def test_the_dense_arm_on_the_typed_question_only_against_all_forms() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = chosen([json.loads(line) for line in lines if line.strip()])
    settings = RetrieverSettings.from_pipeline()
    index = exact_index("mini")

    async def run() -> list[tuple[str, str, list[Hit], list[Hit], list[Hit]]]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        alias = dense_alias("mini")
        if not await client.collection_exists(alias):
            pytest.skip(f"no {alias} collection: run uv run vedic index load --scope mini")
        understood = [(await understand(q["question"])).understanding for q in questions]  # paid
        texts = list(dict.fromkeys(form for u in understood for form in u.forms.all()))
        made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # paid, under a cent
        dense = DensePassageArm(client, Precomputed(dict(zip(texts, made, strict=True))), alias)
        exact, kw = ExactMantraArm(index), KeywordPassageArm(keyword)
        roman = KeywordRomanArm(keyword["roman"])
        k = settings.k
        rows = []
        for q, u in zip(questions, understood, strict=True):
            unpaid = await asyncio.gather(
                exact.search(u, k["exact_mantra"]),
                kw.search(u, k["kw_passage"]),
                roman.search(u, k["kw_roman"]),
            )
            all_forms = await dense.search(u, k["dense_passage"])
            typed = await dense.search(typed_only(u), k["dense_passage"])
            rows.append(
                (q["group"], q["verse_id"], [h for arm in unpaid for h in arm], all_forms, typed)
            )
        await client.close()
        return rows

    rows = asyncio.run(run())
    weights = settings.weights
    groups = sorted({group for group, *_ in rows})

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3) if values else 0.0

    def measure(pick: int) -> dict[str, Any]:
        results = [(g, right(u + (a if pick == 0 else t), weights, gold, index))
                   for g, gold, u, a, t in rows]  # fmt: skip
        return {
            "all": share([r for _, r in results]),
            "by_group": {g: share([r for gg, r in results if gg == g]) for g in groups},
        }

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(rows),
        "dense_on_all_forms": measure(0),
        "dense_on_typed_question_only": measure(1),
    }
    out = get_settings().local_dir / "reports" / "b" / "typed_form_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
