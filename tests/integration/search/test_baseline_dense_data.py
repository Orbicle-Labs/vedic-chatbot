"""B1.6: the baseline with the dense arm, on the mini library and on the full library. Runs
where the vectors are.

Under D-60 the vectors are on the Answer laptop (#97). The full library's collection is there
too since D-71 point 9, as a stopgap until the server (#300, preflight DENSE). So session D runs
this there. Each scope embeds the 360 regression questions once, as queries (`query-v1`), in
four calls of at most 100 texts: about 7,000 tokens, well under one US cent a scope. Then it
searches the scope's collection. Nothing is kept but the numbers.

Mantra recall at 10, each question only as typed (no understand-step forms), same-text mantras
count. It compares the unpaid baseline (`exact_mantra` + `kw_passage` + `kw_roman`), the dense
arm alone, and all four fused with today's weights from `config/pipeline.yaml`, which the report
records. The C2 figures for bge-m3 are 0.74 on the test corpus and 0.50 to 0.52 on the full
library. Numbers only, to ../vedic-local/reports/b/baseline_dense_<scope>.json.

    uv run pytest tests/integration/search/test_baseline_dense_data.py -m "data and paid" -s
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
from vedic.db.lib_read import Scope
from vedic.llm import ledger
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


class Precomputed:
    """An embedder that answers from vectors made once for the whole set."""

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


def right(ranked: list[str], gold: str, index: MantraTextIndex) -> bool:
    return any(m == gold or index.same_text(m, gold) for m in ranked[:TOP])


@pytest.mark.parametrize("scope", ["mini", "full"])
def test_the_baseline_with_the_dense_arm(scope: Scope) -> None:
    keyword = load_indexes(indexes_root(scope))
    if "roman" not in keyword:
        pytest.skip(f"no Roman copy: run uv run vedic index keyword --scope {scope}")
    lines = QUESTIONS.read_text(encoding="utf-8").split("\n")
    questions = [json.loads(line) for line in lines if line.strip()]
    texts = list(dict.fromkeys(q["question"] for q in questions))
    settings = RetrieverSettings.from_pipeline()
    index = exact_index(scope)

    async def run() -> list[tuple[str, list[Hit], list[Hit], list[Hit], list[Hit], str]]:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        alias = dense_alias(scope)
        if not await client.collection_exists(alias):
            pytest.skip(f"no {alias} collection: run uv run vedic index load --scope {scope}")
        with ledger.tagged(f"test-baseline-dense-{scope}"):  # every paid call names its job (#271)
            made = await GeminiEmbedder(pipeline_dim()).embed_queries(texts)  # the paid part
        dense = DensePassageArm(client, Precomputed(dict(zip(texts, made, strict=True))), alias)
        exact, kw = ExactMantraArm(index), KeywordPassageArm(keyword)
        roman = KeywordRomanArm(keyword["roman"])
        k = settings.k
        found = []
        for question in questions:
            u = understanding(question)
            e, w, r, d = await asyncio.gather(
                exact.search(u, k["exact_mantra"]),
                kw.search(u, k["kw_passage"]),
                roman.search(u, k["kw_roman"]),
                dense.search(u, k["dense_passage"]),
            )
            found.append((question["group"], e, w, r, d, question["verse_id"]))
        await client.close()
        return found

    results = asyncio.run(run())
    rows: dict[str, dict[str, list[bool]]] = {}
    for group, e, w, r, d, gold in results:
        setups = {
            "unpaid": fuse_mantras(e + w + r, settings.weights, top=TOP),
            "dense_alone": fuse_mantras(d, settings.weights, top=TOP),
            "all_four": fuse_mantras(e + w + r + d, settings.weights, top=TOP),
        }
        g = rows.setdefault(group, {name: [] for name in setups})
        for name, ranked in setups.items():
            g[name].append(right([m.mantra_id for m in ranked], gold, index))

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3)

    names = ("unpaid", "dense_alone", "all_four")
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": scope,
        "questions": len(results),
        "embedding_dim": pipeline_dim(),
        "weights": dict(settings.weights),
        "k": dict(settings.k),
        "by_group": {g: {n: share(r_[n]) for n in names} for g, r_ in sorted(rows.items())},
        "all": {n: share([x for r_ in rows.values() for x in r_[n]]) for n in names},
    }
    out = get_settings().local_dir / "reports" / "b" / f"baseline_dense_{scope}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
