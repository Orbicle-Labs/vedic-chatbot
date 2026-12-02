"""4.4: the dense coverage preflight, read only, on invented passages, an invented archive,
invented keyword builds and Qdrant's in-memory mode. No database, no model call, no cost."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from qdrant_client import QdrantClient
from qdrant_client import models as qm
from typer.testing import CliRunner

import vedic.search.index_cli as cli
from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow
from vedic.llm.config import model_book
from vedic.search import preflight as pf
from vedic.search.embed import format_text, passage_title, shorten
from vedic.search.keyword import build_indexes, fingerprint
from vedic.search.qdrant import DensePassage, passage_key, point_id
from vedic.search.vectors import VectorArchive

MODEL, FULL, DIM = "test-model", 8, 4
ALIAS = "passages_mini"

PASSAGES = [
    DensePassage("a" * 20, "rig/1/1/1", "WorkA", "hi", "rig", "invented passage one"),
    DensePassage("b" * 20, "rig/1/1/2", "WorkB", "en", "rig", "invented passage two"),
    DensePassage("c" * 20, "yajur/40/1", "WorkC", "sa", "yajur", "invented passage three"),
]
OTHER = DensePassage("d" * 20, "atharva/1/1/1", "WorkA", "hi", "atharva", "outside the scope")
VECTORS = [
    [1.0, 0.0, 0.0, 0.0, 9.0, 9.0, 9.0, 9.0],
    [0.0, 1.0, 0.0, 0.0, 9.0, 9.0, 9.0, 9.0],
    [0.0, 0.0, 1.0, 0.0, 9.0, 9.0, 9.0, 9.0],
]


def archive_of(tmp_path: Path, count: int = 3) -> VectorArchive:
    archive = VectorArchive(tmp_path / "vectors", model_id=MODEL, dim=FULL)
    keys = [passage_key(p, MODEL) for p in PASSAGES[:count]]
    archive.add(keys, ["doc-v1"] * count, VECTORS[:count])
    return archive


def builds_of(passages: Sequence[DensePassage]) -> dict[str, pf.KeywordBuild | None]:
    langs = {"deva": ("hi", "sa"), "latn": ("en",), "roman": ("hi", "sa")}
    builds: dict[str, pf.KeywordBuild | None] = {}
    for script, held in langs.items():
        ids = tuple(p.passage_id for p in passages if p.lang in held)
        builds[script] = pf.KeywordBuild(f"b-{script}", ids, {"fingerprint": fingerprint(ids)})
    return builds


def payload(passage: DensePassage, **change: str) -> dict[str, str]:
    return {
        "passage_id": passage.passage_id,
        "mantra_id": passage.mantra_id,
        "work_id": passage.work_id,
        "lang": passage.lang,
        "veda": passage.veda,
        **change,
    }


def qdrant_with(points: list[qm.PointStruct], *, size: int = DIM) -> QdrantClient:
    client = QdrantClient(location=":memory:")
    name = f"{ALIAS}__1"
    client.create_collection(
        name, vectors_config=qm.VectorParams(size=size, distance=qm.Distance.COSINE)
    )
    if points:
        client.upsert(name, points=points)
    client.update_collection_aliases(
        change_aliases_operations=[
            qm.CreateAliasOperation(
                create_alias=qm.CreateAlias(collection_name=name, alias_name=ALIAS)
            )
        ]
    )
    return client


def point(passage: DensePassage, vector: list[float], **change: str) -> qm.PointStruct:
    return qm.PointStruct(
        id=point_id(passage.passage_id), vector=vector, payload=payload(passage, **change)
    )


def good_points() -> list[qm.PointStruct]:
    return [point(p, shorten(v, DIM)) for p, v in zip(PASSAGES, VECTORS, strict=True)]


def assess(
    tmp_path: Path,
    client: QdrantClient | None,
    *,
    archive_count: int = 3,
    builds: dict[str, pf.KeywordBuild | None] | None = None,
    dense_enabled: bool = True,
    snapshot: pf.QdrantSnapshot | None = None,
) -> pf.Preflight:
    archive = archive_of(tmp_path, archive_count)
    if snapshot is None:
        assert client is not None
        ids = [p.passage_id for p in PASSAGES]
        snapshot = pf.read_qdrant(client, ALIAS, ids)
    return pf.assess(
        scope="mini",
        expected=PASSAGES,
        other_scope=frozenset({OTHER.passage_id}),
        builds=builds_of(PASSAGES) if builds is None else builds,
        archive=archive,
        archive_error=None,
        snapshot=snapshot,
        model_id=MODEL,
        dim=DIM,
        dense_enabled=dense_enabled,
    )


def test_a_scope_whose_collection_matches_its_passages_is_dense(tmp_path: Path) -> None:
    report = assess(tmp_path, qdrant_with(good_points()))
    assert report.state == "dense" and report.reasons == ()
    q = report.qdrant
    assert (q.collection, q.vector_size, q.distance, q.points) == (f"{ALIAS}__1", DIM, "Cosine", 3)
    assert q.vectors_checked == 3 and q.stale_vectors.count == 0
    assert report.archive.archived == 3 and report.archive.missing.count == 0
    assert all(row.missing.count == row.extra.count == 0 for row in report.keyword)


def test_missing_extra_wrong_scope_and_stale_points_are_each_counted_and_named(
    tmp_path: Path,
) -> None:
    unknown = DensePassage("e" * 20, "rig/9/9/9", "WorkZ", "en", "rig", "not searched")
    points = [
        point(PASSAGES[0], shorten(VECTORS[0], DIM)),
        point(PASSAGES[1], shorten(VECTORS[1], DIM), work_id="WorkOld"),  # stale payload
        # PASSAGES[2] is missing
        point(OTHER, [0.0, 0.0, 0.0, 1.0]),  # a passage of the full library, not of this scope
        point(unknown, [0.0, 0.0, 0.0, 1.0]),  # no searched passage at all
    ]
    report = assess(tmp_path, qdrant_with(points))
    q = report.qdrant
    assert report.state == "partial"
    assert (q.missing.count, q.missing.sample) == (1, (PASSAGES[2].passage_id,))
    assert q.stale.sample == (PASSAGES[1].passage_id,)
    assert q.wrong_scope.sample == (OTHER.passage_id,)
    assert q.extra.sample == (unknown.passage_id,)
    assert report.reasons[0] == f"{ALIAS} does not match the scope's searched passages"


def test_a_stored_vector_that_is_not_the_archives_is_stale(tmp_path: Path) -> None:
    points = good_points()
    points[0] = point(PASSAGES[0], [0.0, 0.0, 0.0, 1.0])  # another text's vector
    report = assess(tmp_path, qdrant_with(points))
    assert report.state == "partial"
    assert report.qdrant.stale_vectors.sample == (PASSAGES[0].passage_id,)


def test_no_collection_behind_the_alias_is_the_lexical_fallback_by_name(tmp_path: Path) -> None:
    report = assess(tmp_path, QdrantClient(location=":memory:"))
    assert report.state == "lexical_fallback"
    assert report.reasons[0] == f"no collection behind {ALIAS}: exact and keyword arms only"


def test_qdrant_not_reached_is_the_lexical_fallback_and_raises_nothing(tmp_path: Path) -> None:
    class Down:
        def get_aliases(self) -> Any:
            raise ConnectionError("refused")

    snapshot = pf.read_qdrant(Down(), ALIAS, [])
    assert not snapshot.reachable and snapshot.error == "ConnectionError"
    report = assess(tmp_path, None, snapshot=snapshot)
    assert report.state == "lexical_fallback"
    assert report.reasons[0].startswith("Qdrant not reached (ConnectionError)")


def test_a_collection_of_another_size_is_the_lexical_fallback(tmp_path: Path) -> None:
    client = qdrant_with([], size=DIM * 2)
    report = assess(tmp_path, client)
    assert report.state == "lexical_fallback"
    assert report.reasons[0] == f"{ALIAS} holds size {DIM * 2}, the config {DIM}"


def test_dense_off_in_the_config_is_named(tmp_path: Path) -> None:
    report = assess(tmp_path, qdrant_with(good_points()), dense_enabled=False)
    assert report.state == "dense_off"
    assert report.reasons[0].startswith("arms.dense_passage.enabled is false")


def test_the_archive_counts_missing_content_keys_and_their_characters(tmp_path: Path) -> None:
    report = assess(tmp_path, qdrant_with(good_points()[:2]), archive_count=2)
    a = report.archive
    assert (a.expected, a.archived, a.missing.count, a.missing_keys) == (3, 2, 1, 1)
    assert a.missing.sample == (PASSAGES[2].passage_id,)
    # The characters `vedic embed` would send: the text in doc-v1 with its title.
    sent = format_text("doc-v1", PASSAGES[2].text, passage_title("yajur/40/1", "WorkC"))
    assert a.missing_chars == len(sent)
    assert report.reasons[-1].startswith("1 passages, 1 distinct content keys, are not archived")


def test_two_passages_of_one_text_and_title_are_one_missing_key(tmp_path: Path) -> None:
    twin = DensePassage("f" * 20, *list(PASSAGES[2].__dict__.values())[1:])
    archive = archive_of(tmp_path, 2)
    found = pf.archive_coverage([*PASSAGES, twin], archive, MODEL, None)
    assert (found.missing.count, found.missing_keys) == (2, 1)
    sent = format_text("doc-v1", PASSAGES[2].text, passage_title("yajur/40/1", "WorkC"))
    assert found.missing_chars == len(sent)


def test_a_changed_text_or_title_is_a_new_content_key() -> None:
    changed = DensePassage(*PASSAGES[0].__dict__.values())
    assert passage_key(changed, MODEL) == passage_key(PASSAGES[0], MODEL)
    for other in (
        DensePassage(PASSAGES[0].passage_id, "rig/1/1/1", "WorkA", "hi", "rig", "edited text"),
        DensePassage(PASSAGES[0].passage_id, "rig/1/1/1", "WorkZ", "hi", "rig", PASSAGES[0].text),
    ):
        assert passage_key(other, MODEL) != passage_key(PASSAGES[0], MODEL)


def test_keyword_builds_are_checked_by_their_languages_and_their_manifests(
    tmp_path: Path,
) -> None:
    builds = builds_of(PASSAGES[:2])  # the Sanskrit passage is in no build
    builds["roman"] = None
    latn = builds["latn"]
    assert latn is not None
    builds["latn"] = pf.KeywordBuild(latn.build, latn.passage_ids, {"fingerprint": "wrong"})
    report = assess(tmp_path, qdrant_with(good_points()), builds=builds)
    rows = {row.script: row for row in report.keyword}
    assert rows["deva"].missing.sample == (PASSAGES[2].passage_id,)
    assert rows["latn"].manifest_ok is False
    assert rows["roman"].build is None and rows["roman"].expected == 2
    assert "no current keyword build kw_roman" in report.reasons
    assert report.state == "dense"  # the dense arm itself covers the scope


def test_the_keyword_builds_are_read_from_their_ids_and_manifests(tmp_path: Path) -> None:
    from vedic.search.keyword import PassageRow

    rows = [PassageRow(p.passage_id, p.mantra_id, p.lang, p.text) for p in PASSAGES]
    build_indexes(rows, tmp_path / "indexes")
    builds = pf.read_keyword_builds(tmp_path / "indexes")
    report = assess(tmp_path, qdrant_with(good_points()), builds=builds)
    assert all(row.build and row.manifest_ok for row in report.keyword)
    assert all(row.missing.count == row.extra.count == 0 for row in report.keyword)


def test_the_sample_spreads_over_the_passages() -> None:
    many = [DensePassage(f"{n:020d}", "rig/1/1/1", "W", "hi", "rig", "t") for n in range(100)]
    chosen = pf.sample_ids(many, 10)
    assert len(chosen) == 10 and chosen[0] == f"{0:020d}" and chosen[-1] == f"{90:020d}"
    assert pf.sample_ids(many, 0) == []


# The command.


@pytest.fixture
def mini_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    rows = [
        IndexPassageRow(
            passage_id=p.passage_id,
            record_id=f"{p.work_id}|{p.mantra_id}|1",
            mantra_id=p.mantra_id,
            work_id=p.work_id,
            lang=p.lang,
            sections=[],
            text=p.text,
            veda=p.veda,
        )
        for p in PASSAGES
    ]

    def searched(scope: str = "full", batch_size: int = 2000) -> Iterator[list[IndexPassageRow]]:
        yield rows

    def no_database() -> None:
        raise AssertionError("a unit test reached the database")

    monkeypatch.setattr(lib_read, "searched_passages", searched)
    monkeypatch.setattr(lib_read, "get_engine", no_database)
    monkeypatch.setattr(
        cli,
        "searched_passages",
        lambda scope: {p.passage_id: p.mantra_id for p in [*PASSAGES, OTHER]},
    )
    monkeypatch.setattr(cli, "indexes_root", lambda scope: tmp_path / "indexes" / scope)
    monkeypatch.setattr(cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    monkeypatch.setattr(cli, "pipeline_dim", lambda: DIM)
    return tmp_path


def test_the_command_names_the_lexical_fallback_writes_nothing_and_exits_1(
    mini_library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "QdrantClient", lambda **kwargs: QdrantClient(location=":memory:"))
    result = CliRunner().invoke(cli.app, ["preflight", "--scope", "mini"])
    assert result.exit_code == 1, result.output
    assert "Dense preflight, scope mini: LEXICAL_FALLBACK" in result.output
    assert "no collection behind passages_mini" in result.output
    assert "archive: not readable (no folder" in result.output
    assert not (mini_library / "vectors").exists()  # read only: no archive folder was made


def test_the_command_says_dense_when_everything_covers_the_scope(
    mini_library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_id = model_book().embedding.id
    archive = VectorArchive(mini_library / "vectors" / model_id, model_id=model_id)
    archive.add(
        [passage_key(p, model_id) for p in PASSAGES],
        ["doc-v1"] * 3,
        [[*v[:4], *([0.0] * (archive.dim - 4))] for v in VECTORS],
    )
    from vedic.search.keyword import PassageRow

    build_indexes(
        [PassageRow(p.passage_id, p.mantra_id, p.lang, p.text) for p in PASSAGES],
        mini_library / "indexes" / "mini",
    )
    client = qdrant_with(good_points())
    monkeypatch.setattr(cli, "QdrantClient", lambda **kwargs: client)
    monkeypatch.setattr(client, "close", lambda: None)
    report = mini_library / "report.json"
    result = CliRunner().invoke(cli.app, ["preflight", "--scope", "mini", "--report", str(report)])
    assert result.exit_code == 0, result.output
    assert "Dense preflight, scope mini: DENSE" in result.output
    assert '"state": "dense"' in report.read_text(encoding="utf-8")
