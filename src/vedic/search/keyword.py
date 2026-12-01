"""Keyword search: two BM25 indexes, routed by the script of each word. Arm `kw_passage`.

- The `deva` index holds the Hindi and Sanskrit passages, the `en` index the English ones.
  Passages in other languages are not searched in the prototype. A passage never covers two
  languages (session A, A0.3), so its language decides its index.
- Each question form is split by script (`split_by_script`): Devanagari words search `deva`,
  Latin words search `en`, and digit-only tokens join every side that has words. So a
  Devanagari form never searches the English index. Mixing them lowered scores in C2.
- BM25 is bm25s with Lucene's k1 = 1.5 and b = 0.75, as measured in C2, over the passage text
  only, tokenized by `vedic.search.tokens`. bm25s returns zero-score documents for words it
  does not know, so only hits above 0 count. Ties keep passage order.

A build is a folder with the bm25s files, the passage and mantra IDs in index order, and a
manifest. `current.json` names the build in use and is replaced in one step.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import bm25s  # type: ignore[import-untyped]  # ships no types
import numpy as np
from bm25s.tokenization import Tokenized  # type: ignore[import-untyped]
from numpy.typing import NDArray

from vedic.contracts.models import Hit, Understanding
from vedic.search.roman import latin_roman_keys, roman_keys
from vedic.search.stem import TOKENIZER as STEM_TOKENIZER
from vedic.search.stem import hindi_stem, stem_tokens
from vedic.search.tokens import tokens

Script = Literal["deva", "latn", "roman", "deva_stem"]
# Every index that is built. `roman` is the Roman copy (B2.4): the Hindi and Sanskrit passages
# again, each word as its loose Roman key (vedic.search.roman), for the `kw_roman` arm.
# `deva_stem` (B2.5, experiment E6) holds the same passages with each word lightly stemmed
# (vedic.search.stem). It is built only when asked for, until E6 decides.
SCRIPTS: tuple[Script, ...] = ("deva", "latn", "roman")
INDEX_LANGS: dict[Script, tuple[str, ...]] = {
    "deva": ("hi", "sa"),
    "latn": ("en",),
    "roman": ("hi", "sa"),
    "deva_stem": ("hi", "sa"),
}
TOKENIZERS: dict[Script, str] = {
    "deva": "tokens-v1",
    "latn": "tokens-v1",
    "roman": "roman-v1",
    "deva_stem": STEM_TOKENIZER,
}
_WORDS: dict[Script, Callable[[str], list[str]]] = {
    "deva": tokens,
    "latn": tokens,
    "roman": roman_keys,
    "deva_stem": stem_tokens,
}
BM25_PARAMS = {"k1": 1.5, "b": 0.75, "method": "lucene"}
_EMPTY = "\x00empty"  # stands in for a passage with no tokens; the tokenizer never makes it


def script_of(token: str) -> Script | None:
    """`deva` for a token with a Devanagari letter, `latn` for one with a Latin letter."""
    if any("ऀ" <= char <= "ॿ" for char in token):
        return "deva"
    if any((char.isalpha() and char.isascii()) or "À" <= char <= "ɏ" for char in token):
        return "latn"
    if any("Ḁ" <= char <= "ỿ" for char in token):
        return "latn"  # Latin with diacritics, as in IAST
    return None


def split_by_script(text: str) -> dict[Script, list[str]]:
    """The keyword tokens of a text, by the index they search. Sides with no words are left out."""
    words: dict[Script, list[str]] = {"deva": [], "latn": []}
    neutral: list[str] = []
    for token in tokens(text):
        script = script_of(token)
        if script is not None:
            words[script].append(token)
        elif not any(char.isalpha() for char in token):
            neutral.append(token)  # digits: they belong to whichever side has words
        # A word in another script, such as Gujarati, has no index here and is left out.
    return {script: found + neutral for script, found in words.items() if found}


@dataclass(frozen=True)
class PassageRow:
    """What a keyword index needs from one passage."""

    passage_id: str
    mantra_id: str
    lang: str
    text: str


@dataclass(frozen=True)
class KeywordHit:
    passage_id: str
    mantra_id: str
    score: float


def fingerprint(passage_ids: Iterable[str]) -> str:
    """One short hash of a set of passages, to tell builds apart."""
    joined = "\n".join(sorted(passage_ids))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


class KeywordIndex:
    def __init__(
        self,
        retriever: bm25s.BM25,
        passage_ids: Sequence[str],
        mantra_ids: Sequence[str],
        manifest: Mapping[str, object],
    ) -> None:
        self._retriever = retriever
        self.passage_ids = list(passage_ids)
        self.mantra_ids = list(mantra_ids)
        self.manifest = dict(manifest)

    def __len__(self) -> int:
        return len(self.passage_ids)

    @classmethod
    def build(cls, rows: Iterable[PassageRow], script: Script) -> KeywordIndex:
        """Index the passages whose language belongs to this script's index, in the order given."""
        builder = _Builder(script)
        for row in rows:
            builder.add(row)
        return builder.finish()

    def search(self, query_tokens: Sequence[str], k: int) -> list[KeywordHit]:
        """The best passages for the tokens, best first. Only scores above 0 count."""
        if not query_tokens or k < 1:
            return []
        documents, scores = self._retriever.retrieve(
            [list(query_tokens)], k=min(k, len(self)), show_progress=False, n_threads=1
        )
        found = [
            (int(doc), float(score))
            for doc, score in zip(np.asarray(documents)[0], np.asarray(scores)[0], strict=True)
            if score > 0
        ]
        found.sort(key=lambda pair: (-pair[1], pair[0]))
        return [KeywordHit(self.passage_ids[d], self.mantra_ids[d], s) for d, s in found]

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self._retriever.save(str(folder), show_progress=False)
        ids = {"passage_ids": self.passage_ids, "mantra_ids": self.mantra_ids}
        (folder / "ids.json").write_text(json.dumps(ids), encoding="utf-8")
        (folder / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> KeywordIndex:
        retriever = bm25s.BM25.load(str(folder), mmap=True, show_progress=False)
        ids = json.loads((folder / "ids.json").read_text(encoding="utf-8"))
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        return cls(retriever, ids["passage_ids"], ids["mantra_ids"], manifest)


class _Builder:
    """Collects one index's passages as token IDs: one small int32 array per passage, so the
    300,000 passages of the full library fit in memory without their text."""

    def __init__(self, script: Script) -> None:
        self.script = script
        self.vocab: dict[str, int] = {}
        self.documents: list[NDArray[np.int32]] = []
        self.passage_ids: list[str] = []
        self.mantra_ids: list[str] = []

    def add(self, row: PassageRow) -> None:
        if row.lang not in INDEX_LANGS[self.script]:
            return
        words = _WORDS[self.script](row.text) or [_EMPTY]
        vocab = self.vocab
        ids = np.fromiter((vocab.setdefault(word, len(vocab)) for word in words), dtype=np.int32)
        self.documents.append(ids)
        self.passage_ids.append(row.passage_id)
        self.mantra_ids.append(row.mantra_id)

    def finish(self) -> KeywordIndex:
        if not self.documents:
            raise ValueError(f"no passages for the {self.script} index")
        retriever = bm25s.BM25(**BM25_PARAMS)
        retriever.index(Tokenized(ids=self.documents, vocab=self.vocab), show_progress=False)
        manifest = {
            "script": self.script,
            "langs": list(INDEX_LANGS[self.script]),
            "tokenizer": TOKENIZERS[self.script],
            "bm25": BM25_PARAMS,
            "documents": len(self.documents),
            "fingerprint": fingerprint(self.passage_ids),
            "built": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        return KeywordIndex(retriever, self.passage_ids, self.mantra_ids, manifest)


def build_indexes(rows: Iterable[PassageRow], root: Path) -> dict[Script, str]:
    """Build both indexes in one pass over the passages, under `root/kw_<script>/<build>/`,
    and make them current. The rows may be a stream: they are read once.

    Returns the build name of each index. A script with no passages keeps its old build.
    """
    builders = {script: _Builder(script) for script in SCRIPTS}
    for row in rows:
        for builder in builders.values():
            builder.add(row)
    built: dict[Script, str] = {}
    for script, builder in builders.items():
        if not builder.documents:
            continue
        index = builder.finish()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        name = f"{stamp}-{index.manifest['fingerprint']}"
        home = root / f"kw_{script}"
        index.save(home / name)
        temporary = home / "current.json.part"
        temporary.write_text(json.dumps({"build": name}), encoding="utf-8")
        os.replace(temporary, home / "current.json")
        built[script] = name
    return built


def load_indexes(root: Path) -> dict[Script, KeywordIndex]:
    """The current build of each index that exists under `root`."""
    loaded: dict[Script, KeywordIndex] = {}
    for script in SCRIPTS:
        pointer = root / f"kw_{script}" / "current.json"
        if pointer.exists():
            name = json.loads(pointer.read_text(encoding="utf-8"))["build"]
            loaded[script] = KeywordIndex.load(root / f"kw_{script}" / name)
    return loaded


class KeywordPassageArm:
    """The `kw_passage` arm: each form searched in the index of each script it holds."""

    name = "kw_passage"

    def __init__(self, indexes: Mapping[Script, KeywordIndex], *, stem: bool = False) -> None:
        """With `stem` (E6), Devanagari words are stemmed and search `deva_stem` in place of
        `deva`. It needs that index; without it the arm searches `deva` as before."""
        self._indexes = dict(indexes)
        self._stem = stem and "deva_stem" in self._indexes

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        hits: list[Hit] = []
        done: set[tuple[Script, tuple[str, ...]]] = set()
        for form in understanding.forms.all():
            for side, side_words in split_by_script(form).items():
                script, words = side, side_words
                if side == "deva" and self._stem:
                    script, words = "deva_stem", [hindi_stem(word) for word in side_words]
                query = (script, tuple(words))
                if query in done or script not in self._indexes:
                    continue
                done.add(query)
                found = self._indexes[script].search(words, k)
                hits.extend(self._hit(hit, rank) for rank, hit in enumerate(found, 1))
        return hits

    def _hit(self, hit: KeywordHit, rank: int) -> Hit:
        """A passage hit. The card arm (`vedic.search.sets_cards`) makes card hits instead."""
        return Hit(
            arm=self.name,
            unit="passage",
            unit_id=hit.passage_id,
            mantra_id=hit.mantra_id,
            passage_id=hit.passage_id,
            rank=rank,
            score=hit.score,
        )


class KeywordRomanArm:
    """The `kw_roman` arm (B2.4, experiment E5): the Latin words of each form, as loose Roman
    keys, against the Roman copy of the Hindi and Sanskrit passages. So "devrikama" typed in
    Roman letters can meet the Devanagari word."""

    name = "kw_roman"

    def __init__(self, index: KeywordIndex) -> None:
        self._index = index

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        hits: list[Hit] = []
        done: set[tuple[str, ...]] = set()
        for form in understanding.forms.all():
            keys = tuple(latin_roman_keys(form))
            if not keys or keys in done:
                continue
            done.add(keys)
            found = self._index.search(keys, k)
            hits.extend(
                Hit(
                    arm=self.name,
                    unit="passage",
                    unit_id=hit.passage_id,
                    mantra_id=hit.mantra_id,
                    passage_id=hit.passage_id,
                    rank=rank,
                    score=hit.score,
                )
                for rank, hit in enumerate(found, 1)
            )
        return hits
