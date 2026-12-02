"""Dense coverage preflight (4.4): does the dense arm of a scope cover what it should, and if
not, does the service fall back to the lexical arms? Read only: it embeds nothing, loads
nothing, writes nothing and costs nothing.

    uv run vedic index preflight --scope full

For every searched passage of the scope (`lib_read.searched_passages`), its passage ID and its
content key, the archive key of the text the dense arm needs (`qdrant.passage_key`: the text in
`doc-v1` with its title, the model and the full size), are checked against:

- the keyword indexes: each current build's passage IDs and manifest (`kw_deva`, `kw_latn`,
  `kw_roman`), by the languages each one holds;
- the vector archive: the model and full size of its shards, and each content key;
- the local Qdrant: the alias of the scope, its collection's vector size and distance against
  `config/pipeline.yaml`, every point's payload, and a sample of stored vectors against the
  archive's, shortened as a load shortens them.

Each check gives counts and a few sample IDs of what is missing, extra (not a searched passage),
wrong-scope (a searched passage of the full library outside the scope), and stale (a point
whose payload or vector is not what the passage gives today). IDs and counts only.

The state is one of:
- `dense`: the dense arm is on and covers the scope;
- `partial`: the dense arm is wired but its collection does not match the scope;
- `lexical_fallback`: the dense arm is on in the config, but the service starts without it
  (no collection, a wrong vector size, or Qdrant not reached), so the exact and keyword arms
  answer alone, with the weights measured without vectors;
- `dense_off`: `arms.dense_passage.enabled` is false.

The local Qdrant is all this sees. A separate server must be checked on that server.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from vedic.search.embed import format_text, passage_title, shorten
from vedic.search.keyword import INDEX_LANGS, SCRIPTS, fingerprint
from vedic.search.qdrant import DensePassage, passage_key, point_id

SAMPLE = 5  # sample IDs kept for each gap
FORMAT_ID = "doc-v1"
MIN_COSINE = 0.999  # a stored vector against the archive's, shortened
PAYLOAD_FIELDS = ("passage_id", "mantra_id", "work_id", "lang", "veda")
State = Literal["dense", "partial", "lexical_fallback", "dense_off"]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Gap(Frozen):
    count: int = 0
    sample: tuple[str, ...] = ()


def gap(ids: Iterable[str]) -> Gap:
    chosen = sorted(set(ids))
    return Gap(count=len(chosen), sample=tuple(chosen[:SAMPLE]))


class KeywordCoverage(Frozen):
    script: str
    build: str | None  # None: no current build
    expected: int
    found: int = 0
    missing: Gap = Gap()
    extra: Gap = Gap()
    manifest_ok: bool | None = None  # its fingerprint is the fingerprint of its own IDs


class ArchiveCoverage(Frozen):
    model_id: str
    readable: bool
    error: str | None = None
    expected: int = 0
    archived: int = 0  # passages whose content key is archived
    missing: Gap = Gap()  # passages whose content key is not
    missing_keys: int = 0  # distinct keys among them: passages of one text and title share one
    missing_chars: int = 0  # the characters a rebuild would send for those keys, as `vedic embed`
    wrong_format: Gap = Gap()


class QdrantCoverage(Frozen):
    reachable: bool
    alias: str
    error: str | None = None
    collection: str | None = None
    vector_size: int | None = None
    distance: str | None = None
    points: int = 0
    missing: Gap = Gap()
    extra: Gap = Gap()
    wrong_scope: Gap = Gap()
    stale: Gap = Gap()  # a payload or a point ID not what the passage gives today
    vectors_checked: int = 0
    stale_vectors: Gap = Gap()


class Preflight(Frozen):
    scope: str
    expected: int  # searched passages of the scope
    model_id: str
    format_id: str = FORMAT_ID
    pipeline_dim: int
    dense_enabled: bool
    keyword: tuple[KeywordCoverage, ...]
    archive: ArchiveCoverage
    qdrant: QdrantCoverage
    state: State
    reasons: tuple[str, ...]


# What is read, as plain values, so the checks run on invented data in tests.


@dataclass(frozen=True)
class KeywordBuild:
    build: str
    passage_ids: tuple[str, ...]
    manifest: Mapping[str, Any]


class Archive(Protocol):
    """What the preflight reads of a `VectorArchive`."""

    def __contains__(self, key: object) -> bool: ...

    def format_of(self, key: str) -> str: ...

    def get(self, keys: Sequence[str]) -> Any: ...


@dataclass(frozen=True)
class QdrantSnapshot:
    reachable: bool
    alias: str
    error: str | None = None
    collection: str | None = None
    vector_size: int | None = None
    distance: str | None = None
    payloads: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # point ID -> payload
    vectors: Mapping[str, Sequence[float]] = field(default_factory=dict)  # passage ID -> vector


def keyword_coverage(
    expected: Sequence[DensePassage], builds: Mapping[str, KeywordBuild | None]
) -> tuple[KeywordCoverage, ...]:
    """Each keyword index against the searched passages in its languages."""
    rows = []
    for script in SCRIPTS:
        wanted = {p.passage_id for p in expected if p.lang in INDEX_LANGS[script]}
        build = builds.get(script)
        if build is None:
            rows.append(KeywordCoverage(script=script, build=None, expected=len(wanted)))
            continue
        found = set(build.passage_ids)
        rows.append(
            KeywordCoverage(
                script=script,
                build=build.build,
                expected=len(wanted),
                found=len(found),
                missing=gap(wanted - found),
                extra=gap(found - wanted),
                manifest_ok=build.manifest.get("fingerprint") == fingerprint(build.passage_ids),
            )
        )
    return tuple(rows)


def archive_coverage(
    expected: Sequence[DensePassage], archive: Archive | None, model_id: str, error: str | None
) -> ArchiveCoverage:
    """Each passage's content key against the archive."""
    if archive is None:
        return ArchiveCoverage(model_id=model_id, readable=False, error=error)
    missing: list[str] = []
    wrong: list[str] = []
    sent: dict[str, int] = {}  # each missing key once, with the length of the text it sends
    for passage in expected:
        key = passage_key(passage, model_id)
        if key not in archive:
            missing.append(passage.passage_id)
            title = passage_title(passage.mantra_id, passage.work_id)
            sent.setdefault(key, len(format_text(FORMAT_ID, passage.text, title)))
        elif archive.format_of(key) != FORMAT_ID:
            wrong.append(passage.passage_id)
    return ArchiveCoverage(
        model_id=model_id,
        readable=True,
        expected=len(expected),
        archived=len(expected) - len(missing),
        missing=gap(missing),
        missing_keys=len(sent),
        missing_chars=sum(sent.values()),
        wrong_format=gap(wrong),
    )


def _payload_of(passage: DensePassage) -> dict[str, str]:
    return {
        "passage_id": passage.passage_id,
        "mantra_id": passage.mantra_id,
        "work_id": passage.work_id,
        "lang": passage.lang,
        "veda": passage.veda,
    }


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def qdrant_coverage(
    expected: Sequence[DensePassage],
    snapshot: QdrantSnapshot,
    *,
    other_scope: frozenset[str],
    archive: Archive | None,
    model_id: str,
    dim: int,
) -> QdrantCoverage:
    """The collection behind the alias against the searched passages of the scope.
    `other_scope` holds the searched passages of the full library that are not in the scope."""
    base = {"reachable": snapshot.reachable, "alias": snapshot.alias, "error": snapshot.error}
    if not snapshot.reachable or snapshot.collection is None:
        return QdrantCoverage(**base)
    by_id = {p.passage_id: p for p in expected}
    stored: dict[str, Mapping[str, Any]] = {}
    stale: list[str] = []
    for point, payload in snapshot.payloads.items():
        passage_id = str(payload.get("passage_id", point))
        stored[passage_id] = payload
        passage = by_id.get(passage_id)
        if passage is None:
            continue
        today = _payload_of(passage)
        if point != point_id(passage_id) or any(payload.get(f) != today[f] for f in today):
            stale.append(passage_id)
    outside = set(stored) - set(by_id)
    checked = 0
    stale_vectors: list[str] = []
    if archive is not None:
        for passage_id, vector in snapshot.vectors.items():
            passage = by_id.get(passage_id)
            key = passage_key(passage, model_id) if passage is not None else None
            if key is None or key not in archive:
                continue
            checked += 1
            want = shorten([float(v) for v in archive.get([key])[0]], dim)
            if len(vector) != dim or _cosine(vector, want) < MIN_COSINE:
                stale_vectors.append(passage_id)
    return QdrantCoverage(
        **base,
        collection=snapshot.collection,
        vector_size=snapshot.vector_size,
        distance=snapshot.distance,
        points=len(snapshot.payloads),
        missing=gap(set(by_id) - set(stored)),
        extra=gap(outside - other_scope),
        wrong_scope=gap(outside & other_scope),
        stale=gap(stale),
        vectors_checked=checked,
        stale_vectors=gap(stale_vectors),
    )


def assess(
    *,
    scope: str,
    expected: Sequence[DensePassage],
    other_scope: frozenset[str],
    builds: Mapping[str, KeywordBuild | None],
    archive: Archive | None,
    archive_error: str | None,
    snapshot: QdrantSnapshot,
    model_id: str,
    dim: int,
    dense_enabled: bool,
) -> Preflight:
    """Every check, and the state the service would run in."""
    keyword = keyword_coverage(expected, builds)
    stored = archive_coverage(expected, archive, model_id, archive_error)
    dense = qdrant_coverage(
        expected, snapshot, other_scope=other_scope, archive=archive, model_id=model_id, dim=dim
    )
    reasons: list[str] = []
    for row in keyword:
        if row.build is None:
            reasons.append(f"no current keyword build kw_{row.script}")
        elif row.missing.count or row.extra.count or not row.manifest_ok:
            reasons.append(f"kw_{row.script} does not match the scope's searched passages")
    if not stored.readable:
        reasons.append(f"the vector archive cannot be read: {stored.error}")
    elif stored.missing.count:
        reasons.append(
            f"{stored.missing.count} passages, {stored.missing_keys} distinct content keys, are "
            "not archived: the dense collection cannot be loaded until they are embedded"
        )
    state: State
    if not dense_enabled:
        state = "dense_off"
        reasons.insert(0, "arms.dense_passage.enabled is false: exact and keyword arms only")
    elif not dense.reachable:
        state = "lexical_fallback"
        reasons.insert(0, f"Qdrant not reached ({dense.error}): exact and keyword arms only")
    elif dense.collection is None:
        state = "lexical_fallback"
        reasons.insert(0, f"no collection behind {dense.alias}: exact and keyword arms only")
    elif dense.vector_size != dim:
        state = "lexical_fallback"
        reasons.insert(0, f"{dense.alias} holds size {dense.vector_size}, the config {dim}")
    elif any(
        g.count
        for g in (dense.missing, dense.extra, dense.wrong_scope, dense.stale, dense.stale_vectors)
    ):
        state = "partial"
        reasons.insert(0, f"{dense.alias} does not match the scope's searched passages")
    else:
        state = "dense"
    return Preflight(
        scope=scope,
        expected=len(expected),
        model_id=model_id,
        pipeline_dim=dim,
        dense_enabled=dense_enabled,
        keyword=keyword,
        archive=stored,
        qdrant=dense,
        state=state,
        reasons=tuple(reasons),
    )


# Reading, read only.


def read_keyword_builds(root: Path) -> dict[str, KeywordBuild | None]:
    """The current build of each keyword index under `root`: its IDs and manifest only."""
    builds: dict[str, KeywordBuild | None] = {}
    for script in SCRIPTS:
        pointer = root / f"kw_{script}" / "current.json"
        if not pointer.is_file():
            builds[script] = None
            continue
        name = json.loads(pointer.read_text(encoding="utf-8"))["build"]
        folder = root / f"kw_{script}" / name
        ids = json.loads((folder / "ids.json").read_text(encoding="utf-8"))
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        builds[script] = KeywordBuild(name, tuple(ids["passage_ids"]), manifest)
    return builds


def read_qdrant(client: Any, alias: str, sample_ids: Sequence[str]) -> QdrantSnapshot:
    """The collection behind `alias` on a sync `QdrantClient`: its size, distance, every
    point's payload, and the stored vectors of the sample passages. Read only."""
    try:
        aliases = {a.alias_name: a.collection_name for a in client.get_aliases().aliases}
        name = aliases.get(alias)
        if name is None:
            return QdrantSnapshot(reachable=True, alias=alias)
        info = client.get_collection(name)
        vectors = info.config.params.vectors
        payloads: dict[str, Mapping[str, Any]] = {}
        offset = None
        while True:
            points, offset = client.scroll(
                name, limit=10_000, offset=offset, with_payload=True, with_vectors=False
            )
            for point in points:
                payloads[str(point.id)] = dict(point.payload or {})
            if offset is None:
                break
        stored = client.retrieve(
            name, ids=[point_id(p) for p in sample_ids], with_payload=True, with_vectors=True
        )
        sampled = {
            str((p.payload or {}).get("passage_id")): [float(v) for v in p.vector]
            for p in stored
            if isinstance(p.vector, list)
        }
        distance = getattr(vectors, "distance", None)
        distance_name = getattr(distance, "value", distance)
        return QdrantSnapshot(
            reachable=True,
            alias=alias,
            collection=name,
            vector_size=getattr(vectors, "size", None),
            distance=None if distance_name is None else str(distance_name),
            payloads=payloads,
            vectors=sampled,
        )
    except Exception as error:  # read only: any failure to reach Qdrant is reported, not raised
        return QdrantSnapshot(reachable=False, alias=alias, error=type(error).__name__)


def sample_ids(expected: Sequence[DensePassage], count: int) -> list[str]:
    """A fixed spread of passages for the vector check: every n-th one in ID order."""
    ordered = sorted(p.passage_id for p in expected)
    if count <= 0 or not ordered:
        return []
    step = max(1, len(ordered) // count)
    return ordered[::step][:count]


def summary(report: Preflight) -> list[str]:
    """The report as lines for the terminal: counts and sample IDs only."""
    a, q = report.archive, report.qdrant
    lines = [
        f"Dense preflight, scope {report.scope}: {report.state.upper()}",
        f"  searched passages: {report.expected:,}. Model {report.model_id}, format "
        f"{report.format_id}, Qdrant size in the config {report.pipeline_dim}, dense_passage "
        f"{'on' if report.dense_enabled else 'off'}",
    ]
    for row in report.keyword:
        manifest = {True: "ok", False: "WRONG", None: "not checked"}[row.manifest_ok]
        lines.append(
            f"  keyword kw_{row.script}: build {row.build or 'none'}, expected {row.expected:,}, "
            f"found {row.found:,}, missing {row.missing.count:,}, extra {row.extra.count:,}, "
            f"manifest {manifest}"
        )
    if a.readable:
        lines.append(
            f"  archive: {a.archived:,} of {a.expected:,} passages have their content key, "
            f"missing {a.missing.count:,} passages, {a.missing_keys:,} distinct keys, "
            f"{a.missing_chars:,} characters to send; wrong format {a.wrong_format.count:,}"
        )
    else:
        lines.append(f"  archive: not readable ({a.error})")
    if not q.reachable:
        lines.append(f"  qdrant: not reached ({q.error})")
    elif q.collection is None:
        lines.append(f"  qdrant: no collection behind the alias {q.alias}")
    else:
        lines.append(
            f"  qdrant: {q.alias} -> {q.collection}, size {q.vector_size}, {q.distance}, "
            f"{q.points:,} points; missing {q.missing.count:,}, extra {q.extra.count:,}, "
            f"wrong scope {q.wrong_scope.count:,}, stale payload {q.stale.count:,}, vectors "
            f"checked {q.vectors_checked}, stale vectors {q.stale_vectors.count}"
        )
    for gap_name, found in (
        ("archive missing", a.missing),
        ("qdrant missing", q.missing),
        ("qdrant extra", q.extra),
        ("qdrant wrong scope", q.wrong_scope),
        ("qdrant stale", q.stale),
        ("qdrant stale vectors", q.stale_vectors),
    ):
        if found.count:
            lines.append(f"    {gap_name}, first IDs: {', '.join(found.sample)}")
    lines += [f"  - {reason}" for reason in report.reasons]
    return lines
