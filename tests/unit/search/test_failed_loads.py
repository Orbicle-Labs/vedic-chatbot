"""A load that stops leaves no half-built collection, so `--keep` never counts one (B on 7765c19).
Qdrant in its in-memory mode, invented points only."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator

import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qm

from vedic.search.qdrant import create_collection, load_structs

DIM = 4
ALIAS = "passages_mini"


def points(count: int) -> list[qm.PointStruct]:
    return [
        qm.PointStruct(
            id=str(uuid.UUID(int=i + 1)),
            vector=[1.0, float(i), 0.0, 0.0],
            payload={"passage_id": f"{i:020x}", "mantra_id": "rig/1/1/1"},
        )
        for i in range(count)
    ]


def stops_after(count: int) -> Iterator[qm.PointStruct]:
    yield from points(count)
    raise ConnectionError("invented: the load stops here")


async def builds(client: AsyncQdrantClient) -> list[str]:
    found = (await client.get_collections()).collections
    return sorted(c.name for c in found if c.name.startswith(f"{ALIAS}__"))


async def target(client: AsyncQdrantClient) -> str:
    (alias,) = [a for a in (await client.get_aliases()).aliases if a.alias_name == ALIAS]
    return str(alias.collection_name)


def test_a_load_that_stops_removes_its_own_build_and_keeps_the_live_one() -> None:
    async def run() -> tuple[str, str, list[str]]:
        client = AsyncQdrantClient(location=":memory:")
        live = await load_structs(client, ALIAS, points(3), DIM)
        with pytest.raises(ConnectionError):
            await load_structs(client, ALIAS, stops_after(300), DIM)  # past one batch of 256
        result = (live, await target(client), await builds(client))
        await client.close()
        return result

    live, aliased, left = asyncio.run(run())
    assert aliased == live  # search still reads the build before
    assert left == [live]  # and the stopped build is gone


def test_a_build_left_by_a_killed_load_is_dropped_and_keep_2_keeps_the_last_live_one() -> None:
    async def run() -> tuple[str, str, list[str]]:
        client = AsyncQdrantClient(location=":memory:")
        first = await load_structs(client, ALIAS, points(3), DIM)
        # A load killed before its own clean-up: newer than the live build, never aliased.
        await create_collection(client, f"{ALIAS}__99991231T000000000000", DIM)
        second = await load_structs(client, ALIAS, points(3), DIM, keep=2)
        result = (first, second, await builds(client))
        await client.close()
        return result

    first, second, left = asyncio.run(run())
    assert left == sorted([first, second])  # the build before is the last live one


def test_without_an_alias_no_build_is_dropped_before_the_load() -> None:
    async def run() -> list[str]:
        client = AsyncQdrantClient(location=":memory:")
        await create_collection(client, f"{ALIAS}__20260101T000000000000", DIM)
        await load_structs(client, ALIAS, points(3), DIM, keep=2)
        result = await builds(client)
        await client.close()
        return result

    left = asyncio.run(run())
    assert len(left) == 2 and left[0] == f"{ALIAS}__20260101T000000000000"


class LostReply:
    """Qdrant in memory, except that the alias move is applied and its reply is lost."""

    def __init__(self, client: AsyncQdrantClient) -> None:
        self._client = client

    def __getattr__(self, name: str) -> object:
        return getattr(self._client, name)

    async def update_collection_aliases(self, **kwargs: object) -> bool:
        await self._client.update_collection_aliases(**kwargs)  # type: ignore[arg-type]
        raise TimeoutError("invented: the move was applied, its reply never came")


def test_a_lost_reply_to_the_alias_move_never_deletes_the_build_now_live() -> None:
    """A on #268: the alias moved, so the new build is live and must stay."""

    async def run() -> tuple[str, list[str]]:
        client = AsyncQdrantClient(location=":memory:")
        first = await load_structs(client, ALIAS, points(3), DIM)
        with pytest.raises(TimeoutError):
            await load_structs(LostReply(client), ALIAS, points(3), DIM)  # type: ignore[arg-type]
        live = await target(client)
        result = (live, await builds(client))
        await client.close()
        assert live != first
        return result

    live, left = asyncio.run(run())
    assert live in left  # the dense arm still has its collection
