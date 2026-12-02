"""Embeddings for search: the texts sent to Gemini Embedding 2, and how they are paid for once.

docs/experiments/embedding-plan.md has the facts. In short:

- Gemini Embedding 2 takes no task type. The task goes into the text, so every text is sent in
  one of the formats below. A format has an ID, and the ID is part of the archive key, so a
  changed format is embedded again and never mixed with the old one.
- Every document vector is requested at full size (3,072) and kept in the archive
  (`vedic.search.vectors`). Qdrant loads a shorter prefix, rescaled to unit length (`shorten`).
- All calls go through the gateway, `vedic.llm.embed`: at most 100 texts a call, and at most 4
  calls at a time (session D on #5).
"""

from __future__ import annotations

import asyncio
import math
import unicodedata
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from vedic.contracts.interfaces import Embedder
from vedic.core.ids import content_hash, parse_mantra_id
from vedic.llm import embed
from vedic.llm.config import EmbeddingModel
from vedic.search.vectors import FULL_DIM, CallRecord, VectorArchive

FORMATS: dict[str, str] = {
    "doc-v1": "title: {title} | text: {text}",
    "query-v1": "task: search result | query: {text}",
    "sym-v1": "task: sentence similarity | query: {text}",
}
VEDA_NAMES = {"rig": "Rigveda", "sama": "Samaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"}
TEXTS_PER_CALL = 100  # the gateway's limit
CALLS_AT_ONCE = 4  # session D on #5, until the pilot measures the real rate
VECTORS_PER_SHARD = 1000  # written to the archive in waves; a wave keeps its paid calls (#97)


def format_text(format_id: str, text: str, title: str | None = None) -> str:
    """The exact text sent for a format. A document with no title gets `title: none`."""
    template = FORMATS[format_id]
    if "{title}" in template:
        return template.format(title=title or "none", text=text)
    return template.format(text=text)


def passage_title(mantra_id: str, work_id: str) -> str:
    """`Rigveda 1.1.1, <work_id>`: the C2 header, with a comma where C2 had a bar.

    The work is named by its work_id, which never changes, so the text sent never changes
    either (phase log, "Decided without the lead").
    """
    veda, parts = parse_mantra_id(mantra_id)
    reference = ".".join(str(part) for part in parts)
    return f"{VEDA_NAMES[veda]} {reference}, {work_id}"


def archive_key(model_id: str, format_id: str, sent: str) -> str:
    """The key of a full-size vector: the text sent, its format and the model (rule 10)."""
    return content_hash(sent, format_id, model_id, str(FULL_DIM), length=32)


def shorten(vector: Sequence[float], dim: int) -> list[float]:
    """The first `dim` values, divided by their length, so the result is a unit vector."""
    if not 0 < dim <= len(vector):
        raise ValueError(f"cannot shorten a vector of size {len(vector)} to {dim}")
    head = [float(value) for value in vector[:dim]]
    length = math.sqrt(sum(value * value for value in head))
    if length == 0:
        raise ValueError("cannot shorten a zero vector")
    return [value / length for value in head]


@dataclass(frozen=True)
class EmbedItem:
    """One text to embed: the exact text sent and its format."""

    format_id: str
    sent: str

    def key(self, model_id: str) -> str:
        return archive_key(model_id, self.format_id, self.sent)


def document_item(text: str, title: str | None) -> EmbedItem:
    return EmbedItem("doc-v1", format_text("doc-v1", text, title))


@dataclass(frozen=True)
class Estimate:
    """What a run would embed and its highest possible cost.

    Without a token count before the call, one token per character is the bound, as the
    gateway uses it. The pilot measures the real ratio.
    """

    items: int  # texts not in the archive yet
    already_archived: int
    chars: int
    usd_upper: float
    usd_batch_upper: float | None


def estimate(items: Sequence[EmbedItem], archive: VectorArchive, model: EmbeddingModel) -> Estimate:
    keyed = {item.key(model.id): item for item in items}
    missing = archive.missing(list(keyed))
    chars = sum(len(keyed[key].sent) for key in missing)
    batch = None if model.usd_in_batch is None else chars * model.usd_in_batch / 1_000_000
    return Estimate(
        items=len(missing),
        already_archived=len(keyed) - len(missing),
        chars=chars,
        usd_upper=chars * model.usd_in / 1_000_000,
        usd_batch_upper=batch,
    )


@dataclass(frozen=True)
class RunResult:
    embedded: int
    already_archived: int
    calls: int
    input_tokens: int | None  # None when a call did not report its tokens
    cost_usd: float


async def embed_into_archive(
    items: Sequence[EmbedItem], archive: VectorArchive, *, model_id: str
) -> RunResult:
    """Embed every item that is not archived yet, at full size, and archive the vectors.

    Keys already in the archive cost nothing. Vectors are written in waves. When a call fails
    for good, the calls of its wave that came back are archived first, so no paid vector is
    thrown away (#97). Then the error is raised: a batch job fails loudly, and a second run
    pays only for the rest.
    """
    keyed = {item.key(model_id): item for item in items}
    missing = archive.missing(list(keyed))
    gate = asyncio.Semaphore(CALLS_AT_ONCE)
    calls: list[CallRecord] = []

    async def one_call(keys: list[str]) -> tuple[list[str], list[list[float]], CallRecord]:
        async with gate:
            result = await embed([keyed[key].sent for key in keys], dim=FULL_DIM)
        record = CallRecord(result.call_id, len(keys), result.input_tokens, result.cost_usd)
        return keys, result.vectors, record

    for start in range(0, len(missing), VECTORS_PER_SHARD):
        wave = missing[start : start + VECTORS_PER_SHARD]
        chunks = [wave[i : i + TEXTS_PER_CALL] for i in range(0, len(wave), TEXTS_PER_CALL)]
        results = await asyncio.gather(
            *(one_call(chunk) for chunk in chunks), return_exceptions=True
        )
        done = [result for result in results if not isinstance(result, BaseException)]
        failed = [result for result in results if isinstance(result, BaseException)]
        if done:
            wave_keys = [key for keys, _, _ in done for key in keys]
            wave_vectors = [vector for _, vectors, _ in done for vector in vectors]
            wave_calls = [record for _, _, record in done]
            formats = [keyed[key].format_id for key in wave_keys]
            archive.add(wave_keys, formats, wave_vectors, wave_calls)
            calls.extend(wave_calls)
        if failed:
            raise failed[0]

    tokens = [call.input_tokens for call in calls]
    return RunResult(
        embedded=len(missing),
        already_archived=len(keyed) - len(missing),
        calls=len(calls),
        input_tokens=None if None in tokens else sum(t for t in tokens if t is not None),
        cost_usd=sum(call.cost_usd for call in calls),
    )


class GeminiEmbedder:
    """The `Embedder` contract, for search time: vectors at the size Qdrant holds.

    Queries go in `query-v1`. Documents without a title go in `doc-v1` with `title: none`;
    passages, which have titles, are embedded through `embed_into_archive` instead.
    """

    def __init__(self, dim: int) -> None:
        self.dim = dim

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embed([format_text("query-v1", text) for text in texts])

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embed([format_text("doc-v1", text) for text in texts])

    async def _embed(self, sent: list[str]) -> list[list[float]]:
        gate = asyncio.Semaphore(CALLS_AT_ONCE)

        async def one_call(chunk: list[str]) -> list[list[float]]:
            async with gate:
                return (await embed(chunk, dim=self.dim)).vectors

        chunks = [sent[i : i + TEXTS_PER_CALL] for i in range(0, len(sent), TEXTS_PER_CALL)]
        parts = await asyncio.gather(*(one_call(chunk) for chunk in chunks))
        return [vector for part in parts for vector in part]


SHARED_KEEP = 256  # question vectors kept at once by `SharedQueries`; the oldest goes first


class SharedQueries:
    """One query embedding per text for every dense arm (A on #149, B2.1, B2.2).

    The passage, question and card arms all compare a `query-v1` vector of the question, so
    they share it: the first arm that asks for a text starts the call, and every later arm
    awaits the same result. A failed call is forgotten, so the next ask makes it again. Texts
    are keyed in NFC with outer spaces taken off, and sent that way.
    """

    def __init__(self, embedder: Embedder, keep: int = SHARED_KEEP) -> None:
        self._embedder = embedder
        self._keep = keep
        self._futures: OrderedDict[str, asyncio.Future[list[float]]] = OrderedDict()

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        keys = [unicodedata.normalize("NFC", text).strip() for text in texts]
        new = [
            key
            for key in dict.fromkeys(keys)
            if key not in self._futures or self._futures[key].cancelled()
        ]
        if new:
            call = asyncio.ensure_future(self._embedder.embed_queries(new))
            for position, key in enumerate(new):
                self._futures[key] = asyncio.ensure_future(_nth(call, position))
        futures = [self._futures[key] for key in keys]
        while len(self._futures) > max(self._keep, len(new)):
            self._futures.popitem(last=False)
        # Shielded: one arm's cancelled wait must not cancel the call the other arms await.
        waits = (asyncio.shield(future) for future in futures)
        results = await asyncio.gather(*waits, return_exceptions=True)
        failed = [result for result in results if isinstance(result, BaseException)]
        if failed:
            for key, future in zip(keys, futures, strict=True):
                if self._futures.get(key) is future:
                    del self._futures[key]
            raise failed[0]
        return [list(cast(list[float], result)) for result in results]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embedder.embed_documents(texts)


async def _nth(call: asyncio.Future[list[list[float]]], position: int) -> list[float]:
    return (await call)[position]
