"""Keyword search with BM25 (``bm25s``) and the C2 tokenizer (`vedic.core.text.words`).

An index is built once from the library, saved under ``vedic-local/work/index/`` and loaded
read-only by every worker.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import bm25s

from vedic.core.text import words


@dataclass(frozen=True, slots=True)
class KeywordHit:
    item_id: str
    score: float
    rank: int


class KeywordIndex:
    def __init__(self, retriever: bm25s.BM25, ids: list[str]) -> None:
        self._retriever = retriever
        self.ids = ids

    @classmethod
    def build(cls, ids: Sequence[str], texts: Sequence[str]) -> KeywordIndex:
        if len(ids) != len(texts):
            raise ValueError("ids and texts differ in length")
        retriever = bm25s.BM25()
        retriever.index([words(text) for text in texts], show_progress=False)
        return cls(retriever, list(ids))

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self._retriever.save(str(folder))
        (folder / "ids.json").write_text(json.dumps(self.ids), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path, *, mmap: bool = True) -> KeywordIndex:
        retriever = bm25s.BM25.load(str(folder), mmap=mmap)
        ids = json.loads((folder / "ids.json").read_text(encoding="utf-8"))
        return cls(retriever, ids)

    def search(self, query: str, k: int) -> list[KeywordHit]:
        tokens = words(query)
        if not tokens or not self.ids:
            return []
        k = min(k, len(self.ids))
        found, scores = self._retriever.retrieve([tokens], k=k, show_progress=False)
        hits: list[KeywordHit] = []
        for rank, (position, score) in enumerate(zip(found[0], scores[0], strict=True), start=1):
            if float(score) <= 0:
                break
            hits.append(KeywordHit(self.ids[int(position)], float(score), rank))
        return hits
