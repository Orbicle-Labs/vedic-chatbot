"""Qdrant for the dense arms. Arm `dense_passage`.

- A collection is built under its own name, `<alias>__<time>`, and goes live by moving the
  alias (`passages`) to it in one call. Search always goes through the alias, so a reload never
  leaves the arm half empty. The build before the live one is kept, older ones are dropped.
- Cosine distance. 8-bit scalar quantization kept in memory, and search rescores the best
  candidates with the full vectors (oversampling 2).
- Payload indexes on `mantra_id`, `work_id`, `lang` and `veda`, for filters without joins.
- Vectors come from the archive only (`vedic.search.vectors`), shortened to the size in
  `config/pipeline.yaml`. A load never makes a paid call: a passage whose vector is missing
  stops the load and is reported.

A point's ID is the passage ID padded into a UUID; the passage ID is also in the payload.
"""

from __future__ import annotations

import asyncio
import contextlib
import unicodedata
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import structlog
from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qm
from qdrant_client.http.exceptions import UnexpectedResponse

from vedic.contracts.interfaces import Embedder
from vedic.contracts.models import Hit, Understanding
from vedic.core.config import load_config
from vedic.search.embed import archive_key, format_text, passage_title, shorten
from vedic.search.vectors import VectorArchive

PAYLOAD_INDEXES = ("mantra_id", "work_id", "lang", "veda")
QUANTILE = 0.99
OVERSAMPLING = 2.0
UPSERT_BATCH = 256
LOAD_TIMEOUT_S = 120  # a load's client: an upsert of 256 points can pass httpx's 5 s (#300)
UPSERT_TRIES = 3  # a batch that timed out is sent again: its point IDs are fixed
INDEXING_THRESHOLD_KB = 20_000  # Qdrant's default, set back once the points are in
GREEN_WAIT_S = 1800  # how long a load waits for the new build's index before the alias moves


def pipeline_dim() -> int:
    """The vector size Qdrant holds, from config/pipeline.yaml."""
    return int(load_config("pipeline")["embedding"]["dim"])


def point_id(passage_id: str) -> str:
    """The passage ID (20 hex characters) padded into a UUID, so Qdrant can take it."""
    return str(uuid.UUID(hex=passage_id.ljust(32, "0")))


@dataclass(frozen=True)
class DensePassage:
    """What a dense point needs from one passage."""

    passage_id: str
    mantra_id: str
    work_id: str
    lang: str
    veda: str
    text: str


@dataclass(frozen=True)
class DensePoint:
    passage: DensePassage
    vector: list[float]
    point: str | None = None  # the Qdrant point ID; the passage's own when None


class MissingVectors(Exception):
    """Passages with no vector in the archive. Embed them first; a load never pays."""

    def __init__(self, passage_ids: Sequence[str]) -> None:
        self.passage_ids = list(passage_ids)
        shown = ", ".join(self.passage_ids[:5])
        super().__init__(f"{len(self.passage_ids)} passages have no archived vector: {shown}")


def passage_key(passage: DensePassage, model_id: str) -> str:
    """The archive key of a passage: its text in `doc-v1` with its title (vedic.search.embed)."""
    sent = format_text("doc-v1", passage.text, passage_title(passage.mantra_id, passage.work_id))
    return archive_key(model_id, "doc-v1", sent)


def missing_vectors(
    passages: Sequence[DensePassage], archive: VectorArchive, *, model_id: str
) -> list[str]:
    """The passages with no archived vector. A load calls this before it touches Qdrant: the
    points are a stream, so a missing vector found while loading would leave a half-built
    collection behind."""
    return [p.passage_id for p in passages if passage_key(p, model_id) not in archive]


def points_from_archive(
    passages: Sequence[DensePassage], archive: VectorArchive, *, model_id: str, dim: int
) -> Iterator[DensePoint]:
    """Each passage with its archived vector, shortened to `dim`, a batch at a time, so a load
    never holds them all (4.4: 300,822 points of 1,536 floats are about 15 GB in Python).
    Raises before yielding anything if one vector is missing."""
    keys = [passage_key(passage, model_id) for passage in passages]
    missing = [p.passage_id for p, key in zip(passages, keys, strict=True) if key not in archive]
    if missing:
        raise MissingVectors(missing)
    for start in range(0, len(passages), UPSERT_BATCH):
        chunk = passages[start : start + UPSERT_BATCH]
        vectors = archive.get(keys[start : start + UPSERT_BATCH])
        for passage, vector in zip(chunk, vectors, strict=True):
            yield DensePoint(passage, shorten(vector.tolist(), dim))


async def create_collection(
    client: AsyncQdrantClient, name: str, dim: int, *, on_disk: bool = False, bulk: bool = False
) -> None:
    """A collection of `dim` vectors, cosine, with an INT8 copy kept in RAM. With `on_disk`
    the original vectors are `cold` (qdrant-client 1.20: `memory`, which replaces the
    deprecated `on_disk` flag): kept on disk and read on use, for a library larger than the
    RAM to spare. Search runs on the INT8 copy either way and rescores from the originals, so
    the results are the same; a rescore may read from disk.

    With `bulk` the vector index is off (`indexing_threshold: 0`), as Qdrant advises for a bulk
    upload: the optimizer then does not index while points still arrive, which made an upsert
    of the full library time out (#300). `index_after_bulk` turns it back on."""
    memory = qm.Memory.COLD if on_disk else None
    optimizers = qm.OptimizersConfigDiff(indexing_threshold=0) if bulk else None
    await client.create_collection(
        name,
        vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE, memory=memory),
        optimizers_config=optimizers,
        quantization_config=qm.ScalarQuantization(
            scalar=qm.ScalarQuantizationConfig(
                type=qm.ScalarType.INT8, quantile=QUANTILE, always_ram=True
            )
        ),
    )
    for field in PAYLOAD_INDEXES:
        await client.create_payload_index(name, field, qm.PayloadSchemaType.KEYWORD)


RETRIED_4XX = (408, 429)  # a timeout and "too many requests" may pass on a second try


def cannot_pass_again(error: Exception) -> bool:
    """Whether Qdrant refused the request itself (a 4xx answer), so sending it again cannot
    pass (A on #301). A timeout or a dropped connection may pass."""
    status = error.status_code if isinstance(error, UnexpectedResponse) else None
    return status is not None and 400 <= status < 500 and status not in RETRIED_4XX


async def _with_retries(event: str, name: str, send: Callable[[], Awaitable[object]]) -> None:
    """Send a request that is safe to repeat, up to `UPSERT_TRIES` times, 2 s then 4 s apart.
    The last failure, or a refusal that cannot pass, is raised."""
    for attempt in range(1, UPSERT_TRIES + 1):
        try:
            await send()
            return
        except Exception as error:
            if attempt == UPSERT_TRIES or cannot_pass_again(error):
                raise
            log.warning(event, collection=name, attempt=attempt, error=type(error).__name__)
            await asyncio.sleep(2 * attempt)


async def upsert_batch(client: AsyncQdrantClient, name: str, batch: list[qm.PointStruct]) -> None:
    """One batch, sent again on a failure up to `UPSERT_TRIES` times. Safe, since an upsert of
    the same point IDs writes the same points (#300)."""
    await _with_retries("upsert_retry", name, lambda: client.upsert(name, points=batch))


async def _indexing_on(client: AsyncQdrantClient, name: str) -> None:
    """Set the index threshold back. Qdrant may hold this call until its running optimizers
    finish, so it is sent again on a timeout; the same setting twice is the same setting."""
    config = qm.OptimizersConfigDiff(indexing_threshold=INDEXING_THRESHOLD_KB)
    await _with_retries(
        "indexing_on_retry", name, lambda: client.update_collection(name, optimizers_config=config)
    )


async def _optimizing(client: AsyncQdrantClient, name: str) -> bool:
    """Whether Qdrant reports optimizations running or queued for the build (its
    `/optimizations` endpoint, Qdrant 1.17 and later). Where it is not served, the in-memory
    Qdrant or an older server, this reads False and the status alone decides."""
    try:
        found = await client.get_optimizations(name)
    except (NotImplementedError, UnexpectedResponse):
        return False
    return bool(found.running) or found.summary.queued_optimizations > 0


async def index_after_bulk(
    client: AsyncQdrantClient, name: str, wait_s: float = GREEN_WAIT_S, poll_s: float = 2.0
) -> bool:
    """Turn the vector index back on and wait until the build is indexed: status green, and no
    optimization running or queued. Green alone could be read before the optimizer has taken up
    the new setting (A on #301). Grey means paused optimizations, which any update starts
    again (Qdrant's docs), so the setting is sent once more. Red, an error Qdrant could not
    recover from, is raised: the load then drops the build and the alias stays where it was.
    Returns False if `wait_s` passed first. Search is right either way; an unindexed build is
    only slower, so the load still moves the alias and logs it."""
    await _indexing_on(client, name)
    waited = 0.0
    nudged = False
    while True:
        info = await client.get_collection(name)
        status = info.status
        if status == qm.CollectionStatus.RED:  # an error Qdrant could not recover from (A on #304)
            raise RuntimeError(f"Qdrant reports the build {name} red: {info.optimizer_status}")
        if status == qm.CollectionStatus.GREEN and not await _optimizing(client, name):
            return True
        if status == qm.CollectionStatus.GREY and not nudged:
            log.info("indexing_nudged", collection=name, waited_s=waited)
            await _indexing_on(client, name)
            nudged = True
        if waited >= wait_s:
            log.warning("index_not_finished", collection=name, status=str(status), waited_s=waited)
            return False
        await asyncio.sleep(poll_s)
        waited += poll_s


KEEP_BUILDS = 2  # the live build and the one before it, for a quick way back


async def load_collection(
    client: AsyncQdrantClient,
    alias: str,
    points: Iterable[DensePoint],
    dim: int,
    *,
    on_disk: bool = False,
    keep: int = KEEP_BUILDS,
) -> str:
    """Build a new collection from the points, a batch at a time, move the alias to it, and
    drop old builds but the `keep` newest. Returns the name of the new collection.
    """
    points_made = (_point(point) for point in points)
    return await load_structs(client, alias, points_made, dim, on_disk=on_disk, keep=keep)


async def load_structs(
    client: AsyncQdrantClient,
    alias: str,
    structs: Iterable[qm.PointStruct],
    dim: int,
    *,
    on_disk: bool = False,
    keep: int = KEEP_BUILDS,
) -> str:
    """`load_collection` for points already made: the sets and cards (`vedic.search.sets_cards`)
    carry a payload of their own. The points are read as a stream, never held all at once.
    An old build goes only after the alias has moved to the new one. Returns the name of the
    new collection."""
    if keep < 1:
        raise ValueError("keep must be at least 1: the live build")
    await _drop_failed_builds(client, alias)
    name = f"{alias}__{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
    await create_collection(client, name, dim, on_disk=on_disk, bulk=True)
    try:
        batch: list[qm.PointStruct] = []
        for struct in structs:
            batch.append(struct)
            if len(batch) == UPSERT_BATCH:
                await upsert_batch(client, name, batch)
                batch = []
        if batch:
            await upsert_batch(client, name, batch)
        await index_after_bulk(client, name)
        await _move_alias(client, alias, name)
    except BaseException:
        # A load that stops leaves no half-built collection: the alias still points to the
        # build before, and this one goes at once, so `keep` never counts it (B on 7765c19).
        # But if Qdrant moved the alias and only its reply was lost, this build is live and
        # stays (A on #268). If even that cannot be read, nothing is deleted: a build left
        # behind is dropped by the next load, a deleted live one takes the dense arm away.
        with contextlib.suppress(Exception):
            if await _alias_target(client, alias) != name:
                await client.delete_collection(name)
        raise
    await _drop_old_builds(client, alias, keep=keep)
    return name


def _point(point: DensePoint) -> qm.PointStruct:
    passage = point.passage
    payload = {
        "passage_id": passage.passage_id,
        "mantra_id": passage.mantra_id,
        "work_id": passage.work_id,
        "lang": passage.lang,
        "veda": passage.veda,
    }
    return qm.PointStruct(
        id=point.point or point_id(passage.passage_id), vector=point.vector, payload=payload
    )


async def _move_alias(client: AsyncQdrantClient, alias: str, name: str) -> None:
    current = {a.alias_name for a in (await client.get_aliases()).aliases}
    operations: list[qm.CreateAliasOperation | qm.DeleteAliasOperation] = []
    if alias in current:
        operations.append(qm.DeleteAliasOperation(delete_alias=qm.DeleteAlias(alias_name=alias)))
    operations.append(
        qm.CreateAliasOperation(create_alias=qm.CreateAlias(collection_name=name, alias_name=alias))
    )
    await client.update_collection_aliases(change_aliases_operations=operations)


async def _alias_target(client: AsyncQdrantClient, alias: str) -> str | None:
    """The collection the alias points to, or None when there is no such alias."""
    for found in (await client.get_aliases()).aliases:
        if found.alias_name == alias:
            return str(found.collection_name)
    return None


async def _drop_failed_builds(client: AsyncQdrantClient, alias: str) -> None:
    """Drop every build newer than the one the alias points to. Such a build is left by a load
    that was stopped before its alias moved and before its own clean-up ran, so it was never
    live. Loads run one at a time, so no other load's build is in progress. Without an alias,
    nothing is dropped here."""
    live = await _alias_target(client, alias)
    if live is None or not live.startswith(f"{alias}__"):
        return
    for collection in (await client.get_collections()).collections:
        if collection.name.startswith(f"{alias}__") and collection.name > live:
            await client.delete_collection(collection.name)


async def _drop_old_builds(client: AsyncQdrantClient, alias: str, keep: int) -> None:
    builds = sorted(
        c.name
        for c in (await client.get_collections()).collections
        if c.name.startswith(f"{alias}__")
    )
    for name in builds[:-keep]:
        await client.delete_collection(name)


@dataclass(frozen=True)
class DenseHit:
    passage_id: str
    mantra_id: str
    score: float


async def search(
    client: AsyncQdrantClient, alias: str, vector: Sequence[float], k: int
) -> list[DenseHit]:
    """The nearest passages, best first, with the quantized vectors rescored."""
    found = await client.query_points(
        alias,
        query=list(vector),
        limit=k,
        with_payload=["passage_id", "mantra_id"],
        search_params=qm.SearchParams(
            quantization=qm.QuantizationSearchParams(rescore=True, oversampling=OVERSAMPLING)
        ),
    )
    return [
        DenseHit(str(p.payload["passage_id"]), str(p.payload["mantra_id"]), float(p.score))
        for p in found.points
        if p.payload is not None
    ]


log = structlog.get_logger("vedic.search")

Forms = Literal["all", "typed"]
PREPARED_MAX = 256  # prepared question vectors kept at once; the oldest goes first


def _prepared_key(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


class DensePassageArm:
    """The `dense_passage` arm: the question's forms, embedded as queries, against `passages`.

    `forms="all"` embeds every form the understand step wrote. `forms="typed"` embeds only the
    question as typed, which ranks as well (#158). So `prepare(question)` can start that
    embedding as soon as a question arrives, in parallel with the understand step (#156). At
    search time a prepared vector for the same text is used. Without one, the arm embeds then.
    """

    name = "dense_passage"

    def __init__(
        self,
        client: AsyncQdrantClient,
        embedder: Embedder,
        alias: str = "passages",
        forms: Forms = "all",
    ) -> None:
        self._client = client
        self._embedder = embedder
        self._alias = alias
        self._forms: Forms = forms
        self._prepared: OrderedDict[str, asyncio.Task[list[list[float]]]] = OrderedDict()

    def prepare(self, question: str) -> None:
        """Start embedding the question as typed, now. Only with `forms="typed"`, and only
        inside a running event loop: outside one it does nothing, and search embeds later."""
        if self._forms != "typed":
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        key = _prepared_key(question)
        if key in self._prepared:
            return
        self._prepared[key] = asyncio.ensure_future(self._embedder.embed_queries([question]))
        while len(self._prepared) > PREPARED_MAX:
            _, oldest = self._prepared.popitem(last=False)
            oldest.cancel()

    async def _vectors(self, understanding: Understanding) -> list[list[float]]:
        if self._forms == "all":
            return await self._embedder.embed_queries(understanding.forms.all())
        typed = understanding.forms.original
        task = self._prepared.pop(_prepared_key(typed), None)
        if task is None:
            # No prepared vector: `prepare` was not called, or with another text. Counts only,
            # never the question (A on #163).
            log.info("dense_not_prepared", waiting=len(self._prepared))
        else:
            try:
                return await task
            except Exception:  # a prepared call that failed is made again, once, below
                log.info("dense_prepared_failed")
        return await self._embedder.embed_queries([typed])

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        vectors = await self._vectors(understanding)
        hits: list[Hit] = []
        for vector in vectors:
            found = await search(self._client, self._alias, vector, k)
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
