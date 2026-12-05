"""6.2, the search half: work done once. The exact index of a scope is built once for the same
rows, and a question is embedded once for every dense arm the build wires, the passage arm's
early start included. Invented rows and vectors; Qdrant in its in-memory mode; no model call."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar

import pytest
from qdrant_client import AsyncQdrantClient

import vedic.search.build as build
from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.core.config import load_config
from vedic.db import lib_read
from vedic.db.lib_read import LookupMantraRow
from vedic.knowledge.for_search import CardForSearch, SetForSearch
from vedic.search.embed import FULL_DIM
from vedic.search.qdrant import (
    DensePassage,
    load_collection,
    load_structs,
    passage_key,
    points_from_archive,
)
from vedic.search.retriever import RetrieverSettings
from vedic.search.sets_cards import card_units, question_units, unit_points
from vedic.search.vectors import VectorArchive

# The exact index, once per scope and identity.

ROWS = [
    LookupMantraRow(mantra_id="rig/1/1/1", text="कखगा चछजा", pada="कखगा । चछजा", group_id="g1"),
    LookupMantraRow(mantra_id="rig/1/1/2", text="पफबा यरला", pada="पफबा । यरला", group_id="g2"),
]


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each build of an exact index, by the first mantra it holds; the reads come from `table`."""
    built: list[str] = []
    real = build.MantraTextIndex

    def counted(rows: Any) -> Any:
        rows = list(rows)
        built.append(rows[0].mantra_id if rows else "")
        return real(rows)

    monkeypatch.setattr(build, "MantraTextIndex", counted)
    monkeypatch.setattr(build, "_EXACT", {}, raising=False)  # a fresh cache for each test
    return built


def test_the_exact_index_is_built_once_for_the_same_scope_and_rows(
    builds: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lib_read, "mantras_for_lookup", lambda scope="full": list(ROWS))
    first = build.exact_index("mini")
    again = build.exact_index("mini")
    assert again is first and builds == ["rig/1/1/1"]
    assert [m.mantra_id for m in first.lookup(["कखगा चछजा"])][:1] == ["rig/1/1/1"]


def test_a_changed_table_builds_the_index_again(
    builds: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    table = list(ROWS)
    monkeypatch.setattr(lib_read, "mantras_for_lookup", lambda scope="full": list(table))
    first = build.exact_index("mini")
    table[1] = table[1].model_copy(update={"text": "पफबा यरला शषसा"})  # a re-ingest changed it
    second = build.exact_index("mini")
    assert second is not first and len(builds) == 2
    assert build.exact_index("mini") is second and len(builds) == 2


def test_each_scope_keeps_its_own_index(builds: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    by_scope = {"mini": ROWS[:1], "full": ROWS}
    monkeypatch.setattr(lib_read, "mantras_for_lookup", lambda scope="full": list(by_scope[scope]))
    mini, full = build.exact_index("mini"), build.exact_index("full")
    assert mini is not full
    assert build.exact_index("mini") is mini and build.exact_index("full") is full
    assert len(builds) == 2


# The shared question vector, through the build's own wiring.

MODEL, DIM = "test-model", 4
QUESTION = "an invented question about the river"


class CountingEmbedder:
    """Stands in for `GeminiEmbedder`: one call per `embed_queries`, the texts it was sent."""

    calls: ClassVar[list[list[str]]] = []

    def __init__(self, dim: int) -> None:
        self.dim = dim

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        CountingEmbedder.calls.append(list(texts))
        await asyncio.sleep(0)
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise AssertionError("search never embeds documents")


def understanding(text: str) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="en",
        user_script="Latn",
        standalone_question=text,
        forms=QuestionForms(original=text, devanagari="गढ़ा प्रश्न", english=text + " again"),
    )


async def loaded_qdrant(tmp_path: Path) -> AsyncQdrantClient:
    """passages_mini, questions_mini and cards_mini, each with an invented point."""
    client = AsyncQdrantClient(location=":memory:")
    archive = VectorArchive(tmp_path / "vectors", model_id=MODEL, dim=FULL_DIM)
    passage = DensePassage("a" * 20, "rig/1/1/1", "WorkA", "en", "rig", "invented passage")
    one = [1.0] + [0.0] * (FULL_DIM - 1)
    archive.add([passage_key(passage, MODEL)], ["doc-v1"], [one])
    await load_collection(
        client,
        "passages_mini",
        list(points_from_archive([passage], archive, model_id=MODEL, dim=DIM)),
        DIM,
    )
    sets = [
        SetForSearch(
            set_id="s1",
            mantra_id="rig/1/1/1",
            passage_id="a" * 20,
            question_hi="गढ़ा प्रश्न",
            question_en="an invented set question",
        )
    ]
    card = CardForSearch(
        card_id="c1",
        mantra_id="rig/1/1/1",
        gist_hi="गढ़ा सार",
        gist_en="an invented gist",
        key_terms=(),
        exact_points=(),
        listed_topics=(),
    )
    for alias, units in (
        ("questions_mini", question_units(sets)),
        ("cards_mini", card_units([card])),
    ):
        archive.add(
            [u.item().key(MODEL) for u in units],
            [u.item().format_id for u in units],
            [one for _ in units],
        )
        points = unit_points(units, archive, model_id=MODEL, dim=DIM)
        await load_structs(client, alias, points, DIM)
    return client


@pytest.mark.parametrize(("forms", "texts"), [("typed", 1), ("all", 3)])
def test_a_question_is_embedded_once_for_every_dense_arm_the_build_wires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, forms: str, texts: int
) -> None:
    config = load_config("pipeline")
    config["embedding"]["query_forms"] = forms
    monkeypatch.setattr(build, "load_config", lambda name: config)
    monkeypatch.setattr(build, "GeminiEmbedder", CountingEmbedder)
    monkeypatch.setattr(build, "pipeline_dim", lambda: DIM)
    CountingEmbedder.calls = []

    async def run() -> dict[str, int]:
        client = await loaded_qdrant(tmp_path)
        arms = await build._dense_arms("mini", client)
        u = understanding(QUESTION)
        for arm in arms:  # the retriever's early start, as the pipeline calls it
            getattr(arm, "prepare", lambda question: None)(u.forms.original)
        found = await asyncio.gather(*(arm.search(u, 5) for arm in arms))
        await client.close()
        return {arm.name: len(hits) for arm, hits in zip(arms, found, strict=True)}

    hits = asyncio.run(run())
    assert sorted(hits) == ["dense_card", "dense_passage", "dense_question"]
    assert all(found >= 1 for found in hits.values())  # each arm searched with the vector
    assert len(CountingEmbedder.calls) == 1  # one call for the three arms
    assert len(CountingEmbedder.calls[0]) == texts


def test_the_card_arms_stay_off_by_default_and_are_never_searched() -> None:
    arms = load_config("pipeline")["arms"]
    assert not arms["dense_card"]["enabled"] and not arms["kw_card"]["enabled"]
    weights = RetrieverSettings.from_pipeline().weights
    assert {"dense_card", "kw_card"}.isdisjoint(weights)


def test_pipeline_version_1_has_the_sets_question_arm_on_at_the_weight_e2_kept() -> None:
    # B2.8, 5 Dec: E2 kept dense_question at 2.0 (#284); D's mini load passed the filter
    config = load_config("pipeline")
    assert config["version"] == 1
    assert config["arms"]["dense_question"]["enabled"]
    assert RetrieverSettings.from_pipeline().weights["dense_question"] == 2.0
