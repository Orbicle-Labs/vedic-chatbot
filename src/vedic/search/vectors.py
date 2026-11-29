"""The vector archive: every document vector at full size, paid for once.

One folder per model under `../vedic-local/work/vectors/<model>/`. A shard is two files:

    00001.npy    the vectors, float32, one row per key, at full size (3,072)
    00001.json   the keys in row order, their format IDs, the date, and the calls that paid

The JSON file is written last, so a shard counts only when it is complete. A key is the hash of
the exact text sent, its format and the model (`vedic.search.embed.archive_key`), so a key that
is already here is never paid for again (CLAUDE.md rule 10). Session B is the only writer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

FULL_DIM = 3072


@dataclass(frozen=True)
class CallRecord:
    """One paid call, kept with the shard its vectors went into."""

    call_id: str
    items: int
    input_tokens: int | None
    cost_usd: float


class VectorArchive:
    def __init__(self, root: Path, *, model_id: str, dim: int = FULL_DIM) -> None:
        self.root = root
        self.model_id = model_id
        self.dim = dim
        self._where: dict[str, tuple[str, int]] = {}
        self._format: dict[str, str] = {}
        self._arrays: dict[str, NDArray[np.float32]] = {}
        root.mkdir(parents=True, exist_ok=True)
        for meta_path in sorted(root.glob("*.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("model") != model_id or meta.get("dim") != dim:
                raise ValueError(f"{meta_path} holds {meta.get('model')} at {meta.get('dim')}")
            for row, (key, format_id) in enumerate(zip(meta["keys"], meta["formats"], strict=True)):
                self._where.setdefault(key, (meta_path.stem, row))
                self._format.setdefault(key, format_id)

    def __len__(self) -> int:
        return len(self._where)

    def __contains__(self, key: object) -> bool:
        return key in self._where

    def missing(self, keys: Sequence[str]) -> list[str]:
        """The keys not yet archived, each once, in the order given."""
        return [key for key in dict.fromkeys(keys) if key not in self._where]

    def format_of(self, key: str) -> str:
        return self._format[key]

    def add(
        self,
        keys: Sequence[str],
        formats: Sequence[str],
        vectors: Sequence[Sequence[float]],
        calls: Sequence[CallRecord] = (),
    ) -> str | None:
        """Write the new vectors as one shard. Keys already archived are left out.

        Returns the shard name, or None when nothing was new.
        """
        if not len(keys) == len(formats) == len(vectors):
            raise ValueError("keys, formats and vectors differ in length")
        rows: dict[str, tuple[str, Sequence[float]]] = {}
        for key, format_id, vector in zip(keys, formats, vectors, strict=True):
            if key not in self._where and key not in rows:
                rows[key] = (format_id, vector)
        if not rows:
            return None
        array = np.asarray([vector for _, vector in rows.values()], dtype=np.float32)
        if array.shape != (len(rows), self.dim):
            raise ValueError(f"expected vectors of size {self.dim}, got shape {array.shape}")
        name = self._next_name()
        self._write(name, array, rows, calls)
        for row, (key, (format_id, _)) in enumerate(rows.items()):
            self._where[key] = (name, row)
            self._format[key] = format_id
        return name

    def get(self, keys: Sequence[str]) -> NDArray[np.float32]:
        """The vectors of the keys, one row each, in the order given."""
        out = np.empty((len(keys), self.dim), dtype=np.float32)
        for index, key in enumerate(keys):
            shard, row = self._where[key]
            out[index] = self._array(shard)[row]
        return out

    def _array(self, shard: str) -> NDArray[np.float32]:
        if shard not in self._arrays:
            loaded: NDArray[np.float32] = np.load(self.root / f"{shard}.npy", mmap_mode="r")
            self._arrays[shard] = loaded
        return self._arrays[shard]

    def _next_name(self) -> str:
        numbers = [int(path.stem) for path in self.root.glob("*.json") if path.stem.isdigit()]
        return f"{max(numbers, default=0) + 1:05d}"

    def _write(
        self,
        name: str,
        array: NDArray[np.float32],
        rows: dict[str, tuple[str, Sequence[float]]],
        calls: Sequence[CallRecord],
    ) -> None:
        vectors_path = self.root / f"{name}.npy"
        meta_path = self.root / f"{name}.json"
        temporary = self.root / f"{name}.npy.part"
        with temporary.open("wb") as handle:
            np.save(handle, array)
        os.replace(temporary, vectors_path)
        meta = {
            "model": self.model_id,
            "dim": self.dim,
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "keys": list(rows),
            "formats": [format_id for format_id, _ in rows.values()],
            "calls": [asdict(call) for call in calls],
        }
        temporary_meta = self.root / f"{name}.json.part"
        temporary_meta.write_text(json.dumps(meta), encoding="utf-8")
        os.replace(temporary_meta, meta_path)
