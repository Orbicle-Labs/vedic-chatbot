"""The real Qdrant server: payload indexes, 8-bit quantization and rescored search.

In-memory Qdrant ignores both, so this runs against the local server, with invented vectors
under its own alias, and removes what it made. Needs `uv run poe up`.
"""

from __future__ import annotations

import asyncio

import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qm

from vedic.core.config import get_settings
from vedic.search.qdrant import (
    PAYLOAD_INDEXES,
    DensePassage,
    DensePoint,
    load_collection,
    search,
)

pytestmark = pytest.mark.data

ALIAS = "b_test_passages"
DIM = 4


def points() -> list[DensePoint]:
    vectors = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]]
    return [
        DensePoint(
            DensePassage(f"{n:020x}", f"rig/1/1/{n}", "WorkA", "hi", "rig", "invented"), vector
        )
        for n, vector in enumerate(vectors, 1)
    ]


def test_the_server_keeps_payload_indexes_and_quantization() -> None:
    async def check() -> None:
        client = AsyncQdrantClient(url=get_settings().qdrant_url)
        try:
            await client.get_collections()
        except Exception:
            pytest.skip("Qdrant is not running")
        try:
            name = await load_collection(client, ALIAS, points(), DIM)
            info = await client.get_collection(name)
            assert set(PAYLOAD_INDEXES) <= set(info.payload_schema)
            quantization = info.config.quantization_config
            assert isinstance(quantization, qm.ScalarQuantization)
            assert quantization.scalar.type == qm.ScalarType.INT8
            hits = await search(client, ALIAS, [0.0, 0.9, 0.1, 0.0], k=2)
            assert [h.mantra_id for h in hits] == ["rig/1/1/2", "rig/1/1/3"]
        finally:
            for collection in (await client.get_collections()).collections:
                if collection.name.startswith(f"{ALIAS}__"):
                    await client.delete_collection(collection.name)
            await client.close()

    asyncio.run(check())
