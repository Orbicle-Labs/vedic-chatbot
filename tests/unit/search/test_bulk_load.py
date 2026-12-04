"""#300: a vector load of the full library timed out on Qdrant's 5 s default while the optimizer
indexed. A load now uploads with indexing off, sends a timed-out batch again, turns indexing on
after the points and waits for the index before the alias moves. Invented points only."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import Headers
from qdrant_client import models as qm
from qdrant_client.http.exceptions import UnexpectedResponse

from vedic.search import qdrant
from vedic.search.qdrant import cannot_pass_again, index_after_bulk, load_structs, upsert_batch

DIM = 4
ALIAS = "passages_full"


def points(count: int) -> list[qm.PointStruct]:
    return [
        qm.PointStruct(id=str(uuid.UUID(int=i + 1)), vector=[1.0, 0.0, 0.0, float(i)], payload={})
        for i in range(count)
    ]


def refused(status: int) -> UnexpectedResponse:
    return UnexpectedResponse(status, "invented", b"", Headers())


class Fake:
    """A fake AsyncQdrantClient that records its calls in order."""

    def __init__(
        self,
        *,
        fail_upserts: int = 0,
        error: Exception | None = None,
        fail_updates: int = 0,
        statuses: list[str] | None = None,
        optimizing: list[bool] | None = None,
    ) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.fail_upserts = fail_upserts
        self.error = error or TimeoutError("invented: the read timed out")
        self.fail_updates = fail_updates
        self.statuses = list(statuses or ["green"])
        self.optimizing = list(optimizing or [False])
        self.collections: list[str] = []
        self.aliases: dict[str, str] = {}

    async def create_collection(self, name: str, **kwargs: Any) -> None:
        threshold = kwargs["optimizers_config"].indexing_threshold
        self.calls.append(("create", threshold))
        self.collections.append(name)

    async def create_payload_index(self, name: str, field: str, schema: Any) -> None:
        pass

    async def upsert(self, name: str, points: list[Any]) -> None:
        if self.fail_upserts:
            self.fail_upserts -= 1
            self.calls.append(("upsert_failed", len(points)))
            raise self.error
        self.calls.append(("upsert", len(points)))

    async def update_collection(self, name: str, **kwargs: Any) -> None:
        threshold = kwargs["optimizers_config"].indexing_threshold
        if self.fail_updates:
            self.fail_updates -= 1
            self.calls.append(("indexing_on_failed", threshold))
            raise TimeoutError("invented: held while the optimizer ran")
        self.calls.append(("indexing_on", threshold))

    async def get_collection(self, name: str) -> Any:
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return SimpleNamespace(status=qm.CollectionStatus(status), optimizer_status="ok")

    async def get_optimizations(self, name: str) -> Any:
        busy = self.optimizing.pop(0) if len(self.optimizing) > 1 else self.optimizing[0]
        self.calls.append(("optimizations", busy))
        return SimpleNamespace(running=[], summary=SimpleNamespace(queued_optimizations=int(busy)))

    async def get_aliases(self) -> Any:
        return SimpleNamespace(
            aliases=[
                SimpleNamespace(alias_name=a, collection_name=c) for a, c in self.aliases.items()
            ]
        )

    async def update_collection_aliases(self, change_aliases_operations: list[Any]) -> None:
        for op in change_aliases_operations:
            if isinstance(op, qm.CreateAliasOperation):
                self.aliases[op.create_alias.alias_name] = op.create_alias.collection_name
        self.calls.append(("alias", None))

    async def get_collections(self) -> Any:
        return SimpleNamespace(collections=[SimpleNamespace(name=n) for n in self.collections])

    async def delete_collection(self, name: str) -> None:
        self.collections.remove(name)
        self.calls.append(("drop", name))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(seconds: float) -> None:
        return None

    monkeypatch.setattr(qdrant.asyncio, "sleep", instant)


def test_a_load_uploads_with_indexing_off_and_turns_it_on_before_the_alias_moves() -> None:
    fake = Fake()
    asyncio.run(load_structs(fake, ALIAS, points(300), DIM))  # type: ignore[arg-type]
    names = [call for call, _ in fake.calls]
    assert fake.calls[0] == ("create", 0)
    assert names.index("indexing_on") > max(i for i, n in enumerate(names) if n == "upsert")
    assert names.index("alias") > names.index("indexing_on")
    assert ("indexing_on", qdrant.INDEXING_THRESHOLD_KB) in fake.calls


def test_a_batch_that_timed_out_is_sent_again() -> None:
    fake = Fake(fail_upserts=1)
    asyncio.run(upsert_batch(fake, "build", points(3)))  # type: ignore[arg-type]
    assert fake.calls == [("upsert_failed", 3), ("upsert", 3)]


def test_a_batch_that_keeps_failing_stops_the_load_and_leaves_no_build() -> None:
    fake = Fake(fail_upserts=qdrant.UPSERT_TRIES)
    with pytest.raises(TimeoutError):
        asyncio.run(load_structs(fake, ALIAS, points(3), DIM))  # type: ignore[arg-type]
    assert fake.collections == []  # the half-built collection was dropped
    assert "alias" not in [call for call, _ in fake.calls]


def test_the_load_waits_for_the_index_to_be_green() -> None:
    fake = Fake(statuses=["yellow", "yellow", "green"])
    assert asyncio.run(index_after_bulk(fake, "build"))  # type: ignore[arg-type]


def test_an_index_still_building_after_the_wait_does_not_stop_the_alias() -> None:
    fake = Fake(statuses=["yellow"])
    done = asyncio.run(index_after_bulk(fake, "build", wait_s=4, poll_s=2))  # type: ignore[arg-type]
    assert not done
    fake = Fake(statuses=["yellow"])  # never green: the whole wait passes, at once with no sleep
    name = asyncio.run(load_structs(fake, ALIAS, points(3), DIM))  # type: ignore[arg-type]
    assert fake.aliases[ALIAS] == name  # search is right either way; only slower


@pytest.mark.parametrize(
    ("error", "final"),
    [
        (refused(400), True),
        (refused(404), True),
        (refused(408), False),
        (refused(429), False),
        (refused(500), False),
        (refused(503), False),
        (TimeoutError("invented"), False),
        (ConnectionError("invented"), False),
    ],
)
def test_only_a_refusal_of_the_request_itself_is_final(error: Exception, final: bool) -> None:
    assert cannot_pass_again(error) is final


def test_a_batch_qdrant_refuses_is_not_sent_again() -> None:
    fake = Fake(fail_upserts=1, error=refused(400))
    with pytest.raises(UnexpectedResponse):
        asyncio.run(upsert_batch(fake, "build", points(3)))  # type: ignore[arg-type]
    assert fake.calls == [("upsert_failed", 3)]


def test_the_index_setting_held_past_the_timeout_is_sent_again() -> None:
    # Qdrant may hold a collection update until its running optimizers finish.
    fake = Fake(fail_updates=1)
    assert asyncio.run(index_after_bulk(fake, "build"))  # type: ignore[arg-type]
    threshold = qdrant.INDEXING_THRESHOLD_KB
    assert fake.calls[:2] == [("indexing_on_failed", threshold), ("indexing_on", threshold)]


def test_green_is_not_done_while_optimizations_are_queued() -> None:
    fake = Fake(statuses=["green"], optimizing=[True, True, False])
    assert asyncio.run(index_after_bulk(fake, "build"))  # type: ignore[arg-type]
    assert [busy for call, busy in fake.calls if call == "optimizations"] == [True, True, False]


def test_grey_sends_the_index_setting_once_more() -> None:
    # Grey: optimizations paused; Qdrant's docs say any update starts them again.
    fake = Fake(statuses=["grey", "grey", "yellow", "green"])
    assert asyncio.run(index_after_bulk(fake, "build"))  # type: ignore[arg-type]
    assert [call for call, _ in fake.calls].count("indexing_on") == 2  # once, then one nudge


def test_a_build_qdrant_reports_red_never_goes_live_and_the_live_one_stays() -> None:
    fake = Fake(statuses=["yellow", "red"])
    live = "passages_full__20261201T000000000000"
    fake.collections.append(live)
    fake.aliases[ALIAS] = live
    with pytest.raises(RuntimeError, match="red"):
        asyncio.run(load_structs(fake, ALIAS, points(3), DIM, keep=1))  # type: ignore[arg-type]
    assert fake.collections == [live]  # the red build was dropped, the live one kept
    assert fake.aliases[ALIAS] == live
    assert "alias" not in [call for call, _ in fake.calls]


def test_where_optimizations_are_not_reported_green_decides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def not_served(name: str) -> Any:
        raise NotImplementedError("invented: the in-memory Qdrant")

    fake = Fake(statuses=["yellow", "green"])
    monkeypatch.setattr(fake, "get_optimizations", not_served)
    assert asyncio.run(index_after_bulk(fake, "build"))  # type: ignore[arg-type]


def test_the_load_command_gives_its_client_a_long_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import vedic.search.index_cli as index_cli

    made: list[dict[str, Any]] = []

    class Client(Fake):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__()
            made.append(kwargs)

        async def close(self) -> None:
            pass

    monkeypatch.setattr(index_cli, "AsyncQdrantClient", Client)
    asyncio.run(index_cli._load_points(ALIAS, iter(points(3)), on_disk=False, keep=1))
    assert made and made[0]["timeout"] == qdrant.LOAD_TIMEOUT_S >= 60
