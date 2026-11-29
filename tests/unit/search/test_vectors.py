"""The vector archive, with invented keys and small vectors."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from vedic.search.vectors import CallRecord, VectorArchive

DIM = 4


def archive(root: Path) -> VectorArchive:
    return VectorArchive(root, model_id="test-model", dim=DIM)


def test_vectors_come_back_in_the_order_asked(tmp_path: Path) -> None:
    store = archive(tmp_path)
    store.add(["k1", "k2"], ["doc-v1", "doc-v1"], [[1, 0, 0, 0], [0, 1, 0, 0]])
    assert store.get(["k2", "k1"]).tolist() == [[0, 1, 0, 0], [1, 0, 0, 0]]


def test_a_new_archive_object_reads_what_was_written(tmp_path: Path) -> None:
    calls = [CallRecord(call_id="c1", items=1, input_tokens=7, cost_usd=0.0001)]
    archive(tmp_path).add(["k1"], ["query-v1"], [[0, 0, 1, 0]], calls)
    again = archive(tmp_path)
    assert "k1" in again and len(again) == 1
    assert again.format_of("k1") == "query-v1"
    assert again.get(["k1"]).tolist() == [[0, 0, 1, 0]]


def test_keys_already_archived_are_not_written_again(tmp_path: Path) -> None:
    store = archive(tmp_path)
    assert store.add(["k1"], ["doc-v1"], [[1, 0, 0, 0]]) == "00001"
    assert store.add(["k1", "k1"], ["doc-v1", "doc-v1"], [[9, 9, 9, 9], [9, 9, 9, 9]]) is None
    assert store.get(["k1"]).tolist() == [[1, 0, 0, 0]]
    assert store.missing(["k1", "k2", "k2"]) == ["k2"]


def test_each_add_writes_its_own_shard(tmp_path: Path) -> None:
    store = archive(tmp_path)
    store.add(["k1"], ["doc-v1"], [[1, 0, 0, 0]])
    store.add(["k2"], ["doc-v1"], [[0, 1, 0, 0]])
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "00001.json",
        "00001.npy",
        "00002.json",
        "00002.npy",
    ]


def test_a_shard_without_its_list_of_keys_does_not_count(tmp_path: Path) -> None:
    np.save(tmp_path / "00001.npy", np.zeros((1, DIM), dtype=np.float32))
    assert len(archive(tmp_path)) == 0


def test_a_vector_of_the_wrong_size_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="size 4"):
        archive(tmp_path).add(["k1"], ["doc-v1"], [[1, 0, 0]])


def test_an_archive_of_another_model_is_refused(tmp_path: Path) -> None:
    archive(tmp_path).add(["k1"], ["doc-v1"], [[1, 0, 0, 0]])
    with pytest.raises(ValueError, match="test-model"):
        VectorArchive(tmp_path, model_id="other-model", dim=DIM)


def test_an_unknown_key_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        archive(tmp_path).get(["nowhere"])
