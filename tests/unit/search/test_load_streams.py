"""4.4 and the gate "Full-library vectors": `vedic index load` streams its points into Qdrant,
checks every vector before it touches Qdrant, can keep the original vectors on disk, and can
keep fewer old builds. Invented passages and vectors; a recording fake client; no model call."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from qdrant_client import models as qm
from typer.testing import CliRunner

import vedic.search.index_cli as cli
from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow
from vedic.llm.config import model_book
from vedic.search.qdrant import UPSERT_BATCH, DensePassage, passage_key
from vedic.search.vectors import FULL_DIM, VectorArchive

runner = CliRunner()
DIM = 4
COUNT = 2 * UPSERT_BATCH + 50  # three batches


def rows(count: int = COUNT) -> list[IndexPassageRow]:
    return [
        IndexPassageRow(
            passage_id=f"{n:020x}",
            record_id=f"W|rig/1/1/{n + 1}|1",
            mantra_id=f"rig/1/1/{n + 1}",
            work_id="W",
            lang="hi",
            sections=[],
            text=f"invented passage {n}",
            veda="rig",
        )
        for n in range(count)
    ]


def archive(root: Path, passages: list[IndexPassageRow]) -> None:
    model_id = model_book().embedding.id
    store = VectorArchive(root / model_id, model_id=model_id)
    keys = [
        passage_key(
            DensePassage(r.passage_id, r.mantra_id, r.work_id, r.lang, r.veda, r.text), model_id
        )
        for r in passages
    ]
    one = [1.0] + [0.0] * (FULL_DIM - 1)
    store.add(keys, ["doc-v1"] * len(keys), [one] * len(keys))


class Recorder:
    """A fake AsyncQdrantClient: it records every call, in order, and holds the collections."""

    def __init__(self, live: dict[str, int], collections: list[str] | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.live = live  # points made so far by the stream, read at each upsert
        self.collections = list(collections or [])
        self.aliases: dict[str, str] = {}

    async def create_collection(self, name: str, **kwargs: Any) -> None:
        self.calls.append(("create", kwargs))
        self.collections.append(name)

    async def create_payload_index(self, name: str, field: str, schema: Any) -> None:
        self.calls.append(("index", field))

    async def upsert(self, name: str, points: list[Any]) -> None:
        self.calls.append(("upsert", (len(points), self.live["made"])))

    async def update_collection(self, name: str, **kwargs: Any) -> None:
        self.calls.append(("indexing_on", kwargs["optimizers_config"].indexing_threshold))

    async def get_collection(self, name: str) -> Any:
        return SimpleNamespace(status=qm.CollectionStatus.GREEN)

    async def get_optimizations(self, name: str) -> Any:
        return SimpleNamespace(running=[], summary=SimpleNamespace(queued_optimizations=0))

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

    async def close(self) -> None:
        self.calls.append(("close", None))


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The searched passages, an archive for them, and a recording client in place of Qdrant."""
    state: dict[str, Any] = {"rows": rows(), "live": {"made": 0}, "clients": []}

    def searched(scope: str = "full", batch_size: int = 2000) -> Iterator[list[IndexPassageRow]]:
        yield state["rows"]

    real = cli.points_from_archive

    def counted(*args: Any, **kwargs: Any) -> Iterator[Any]:
        for point in real(*args, **kwargs):
            state["live"]["made"] += 1
            yield point

    def client(**kwargs: Any) -> Recorder:
        made = Recorder(state["live"], state.get("existing"))
        state["clients"].append(made)
        return made

    monkeypatch.setattr(lib_read, "searched_passages", searched)
    monkeypatch.setattr(cli, "points_from_archive", counted)
    monkeypatch.setattr(cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    monkeypatch.setattr(cli, "pipeline_dim", lambda: DIM)
    monkeypatch.setattr(cli, "AsyncQdrantClient", client)
    archive(tmp_path / "vectors", state["rows"])
    return state


def load(*extra: str) -> Any:
    return runner.invoke(cli.app, ["load", "--collection", "passages", "--scope", "full", *extra])


def test_the_load_streams_its_points_and_never_holds_them_all(library: dict[str, Any]) -> None:
    result = load()
    assert result.exit_code == 0, result.output
    [client] = library["clients"]
    upserts = [args for name, args in client.calls if name == "upsert"]
    assert [size for size, _ in upserts] == [UPSERT_BATCH, UPSERT_BATCH, 50]
    # At the first upsert only its own batch had been made: the stream is not read ahead.
    assert upserts[0][1] == UPSERT_BATCH and upserts[0][1] < COUNT
    assert f"Loaded {COUNT} passages" in result.output


def test_a_missing_vector_is_refused_before_qdrant_is_touched(
    library: dict[str, Any], tmp_path: Path
) -> None:
    library["rows"] = rows() + rows(COUNT + 1)[COUNT:]  # one more passage, with no vector
    result = load()
    assert result.exit_code == 1
    assert f"1 of {COUNT + 1} passages have no archived vector" in result.output
    assert library["clients"] == []  # no client was made, so no collection was created
    assert library["live"]["made"] == 0


def test_today_the_original_vectors_are_held_as_qdrant_s_default(library: dict[str, Any]) -> None:
    load()
    [client] = library["clients"]
    [(_, created)] = [call for call in client.calls if call[0] == "create"]
    assert created["vectors_config"].memory is None
    assert created["vectors_config"].on_disk is None


def test_vectors_on_disk_keeps_the_originals_cold_and_the_int8_copy_in_ram(
    library: dict[str, Any],
) -> None:
    result = load("--vectors-on-disk")
    assert result.exit_code == 0, result.output
    [client] = library["clients"]
    [(_, created)] = [call for call in client.calls if call[0] == "create"]
    assert created["vectors_config"].memory == qm.Memory.COLD
    assert created["quantization_config"].scalar.always_ram is True


def test_keep_1_drops_the_old_build_only_after_the_alias_has_moved(
    library: dict[str, Any],
) -> None:
    library["existing"] = ["passages_full__20261201T000000000000"]
    result = load("--keep", "1")
    assert result.exit_code == 0, result.output
    [client] = library["clients"]
    order = [name for name, _ in client.calls]
    assert order.index("alias") < order.index("drop")
    assert client.calls[order.index("drop")][1] == "passages_full__20261201T000000000000"
    assert len(client.collections) == 1 and client.aliases["passages_full"] == client.collections[0]


def test_by_default_the_build_before_is_kept(library: dict[str, Any]) -> None:
    library["existing"] = ["passages_full__20261201T000000000000"]
    load()
    [client] = library["clients"]
    assert not any(name == "drop" for name, _ in client.calls)
    assert len(client.collections) == 2


def test_keep_0_is_refused(library: dict[str, Any]) -> None:
    assert load("--keep", "0").exit_code != 0
    assert library["clients"] == []


def test_translations_stream_with_their_own_point_ids(
    library: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    copies = [
        DensePassage(r.passage_id, r.mantra_id, r.work_id, r.lang, r.veda, r.text)
        for r in library["rows"]
    ]
    monkeypatch.setattr(cli, "read_copies", lambda scope: copies)
    result = runner.invoke(cli.app, ["load", "--collection", "translations", "--scope", "full"])
    assert result.exit_code == 0, result.output
    [client] = library["clients"]
    upserts = [args for name, args in client.calls if name == "upsert"]
    assert upserts[0][1] == UPSERT_BATCH  # streamed, as the passages are
