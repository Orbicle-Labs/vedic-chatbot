"""Qdrant collections, aliases and the dense arm, on Qdrant's in-memory mode. Invented data."""

from __future__ import annotations

import asyncio
import math
import uuid
from collections.abc import Sequence
from pathlib import Path

import pytest
from qdrant_client import AsyncQdrantClient

from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.search.qdrant import (
    DensePassage,
    DensePassageArm,
    MissingVectors,
    load_collection,
    passage_key,
    pipeline_dim,
    point_id,
    points_from_archive,
    search,
)
from vedic.search.vectors import VectorArchive

MODEL = "test-model"
FULL, DIM = 8, 4

PASSAGES = [
    DensePassage("a" * 20, "rig/1/1/1", "WorkA", "hi", "rig", "invented passage one"),
    DensePassage("b" * 20, "rig/1/1/2", "WorkA", "en", "rig", "invented passage two"),
    DensePassage("c" * 20, "yajur/40/1", "WorkB", "sa", "yajur", "invented passage three"),
]
VECTORS = [
    [1.0, 0.0, 0.0, 0.0, 9.0, 9.0, 9.0, 9.0],
    [0.0, 1.0, 0.0, 0.0, 9.0, 9.0, 9.0, 9.0],
    [0.0, 0.0, 1.0, 0.0, 9.0, 9.0, 9.0, 9.0],
]


def filled_archive(tmp_path: Path, count: int = 3) -> VectorArchive:
    archive = VectorArchive(tmp_path / "vectors", model_id=MODEL, dim=FULL)
    keys = [passage_key(p, MODEL) for p in PASSAGES[:count]]
    archive.add(keys, ["doc-v1"] * count, VECTORS[:count])
    return archive


async def loaded_client(tmp_path: Path) -> tuple[AsyncQdrantClient, str]:
    client = AsyncQdrantClient(location=":memory:")
    points = list(points_from_archive(PASSAGES, filled_archive(tmp_path), model_id=MODEL, dim=DIM))
    name = await load_collection(client, "passages", points, DIM)
    return client, name


def test_a_point_id_is_the_passage_id_padded_into_a_uuid() -> None:
    assert point_id("a1b2c3d4e5f60718293a") == "a1b2c3d4-e5f6-0718-293a-000000000000"
    assert uuid.UUID(point_id("f" * 20)).hex.startswith("f" * 20)


def test_the_size_comes_from_the_pipeline_config() -> None:
    assert pipeline_dim() == 1536


def test_archived_vectors_are_shortened_to_unit_length(tmp_path: Path) -> None:
    points = list(points_from_archive(PASSAGES, filled_archive(tmp_path), model_id=MODEL, dim=DIM))
    assert [p.passage.passage_id for p in points] == [p.passage_id for p in PASSAGES]
    assert points[0].vector == [1.0, 0.0, 0.0, 0.0]
    assert all(math.isclose(sum(v * v for v in p.vector), 1.0) for p in points)


def test_a_missing_vector_stops_the_load_before_anything_is_sent(tmp_path: Path) -> None:
    archive = filled_archive(tmp_path, count=2)
    with pytest.raises(MissingVectors) as caught:
        next(points_from_archive(PASSAGES, archive, model_id=MODEL, dim=DIM))
    assert caught.value.passage_ids == ["c" * 20]


def test_a_load_builds_a_collection_behind_the_alias(tmp_path: Path) -> None:
    async def check() -> None:
        client, name = await loaded_client(tmp_path)
        aliases = (await client.get_aliases()).aliases
        assert [(a.alias_name, a.collection_name) for a in aliases] == [("passages", name)]
        info = await client.get_collection(name)
        assert info.points_count == 3
        assert info.config.params.vectors.size == DIM  # type: ignore[union-attr]

    asyncio.run(check())


def test_a_reload_moves_the_alias_and_keeps_one_build_before_it(tmp_path: Path) -> None:
    async def check() -> None:
        client, first = await loaded_client(tmp_path)
        points = list(
            points_from_archive(PASSAGES, filled_archive(tmp_path), model_id=MODEL, dim=DIM)
        )
        second = await load_collection(client, "passages", points, DIM)
        third = await load_collection(client, "passages", points, DIM)
        names = sorted(c.name for c in (await client.get_collections()).collections)
        assert names == sorted([second, third]) and first not in names
        aliases = (await client.get_aliases()).aliases
        assert [(a.alias_name, a.collection_name) for a in aliases] == [("passages", third)]

    asyncio.run(check())


def test_search_through_the_alias_finds_the_nearest_passage(tmp_path: Path) -> None:
    async def check() -> None:
        client, _ = await loaded_client(tmp_path)
        hits = await search(client, "passages", [0.1, 0.9, 0.0, 0.0], k=2)
        assert [(h.passage_id, h.mantra_id) for h in hits] == [
            ("b" * 20, "rig/1/1/2"),
            ("a" * 20, "rig/1/1/1"),
        ]
        assert hits[0].score > hits[1].score

    asyncio.run(check())


class FakeEmbedder:
    def __init__(self, vectors: Sequence[list[float]]) -> None:
        self.vectors = list(vectors)
        self.asked: list[list[str]] = []

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        self.asked.append(list(texts))
        return self.vectors[: len(texts)]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise AssertionError("search time embeds queries only")


def test_the_arm_embeds_every_form_and_returns_ranked_passage_hits(tmp_path: Path) -> None:
    async def check() -> None:
        client, _ = await loaded_client(tmp_path)
        embedder = FakeEmbedder([[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0]])
        arm = DensePassageArm(client, embedder)
        understanding = Understanding(
            route=Route.SPECIFIC,
            user_language="en",
            user_script="Latn",
            standalone_question="an invented question",
            forms=QuestionForms(original="an invented question", devanagari="एक प्रश्न"),
        )
        hits = await arm.search(understanding, k=1)
        assert embedder.asked == [["an invented question", "एक प्रश्न"]]
        assert [(h.passage_id, h.rank, h.arm, h.unit) for h in hits] == [
            ("c" * 20, 1, "dense_passage", "passage"),
            ("a" * 20, 1, "dense_passage", "passage"),
        ]

    asyncio.run(check())
