"""vedic index: Qdrant collections and keyword indexes. Session B. No command here pays.

    vedic index keyword --scope mini|full      build both keyword indexes from A's passages
    vedic index load --collection passages --scope mini|full
                                               load Qdrant from the vector archive only
    vedic index card-keywords --scope mini|full
                                               build the `kw_card` index from A's cards
    vedic index preflight --scope mini|full    check, read only, that the dense arm covers
                                               the scope, or name the lexical fallback (4.4)

Both read session A's searched passages (`vedic.db.lib_read.searched_passages`). A load never
embeds: a passage without an archived vector stops it before anything is written, and
`vedic embed` is the command that pays.

A load of `questions` or `cards`, which AI wrote, first passes every text through session D's
injection filter and leaves out a set or card it finds unsafe (ARCHITECTURE 13, #168). While
the filter is not ready (no measured threshold, or no model), that load refuses and loads
nothing. If the filter could not check any text, the load stops after the pass and loads
nothing (#348).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, cast

import typer
from qdrant_client import AsyncQdrantClient, QdrantClient
from qdrant_client import models as qm

from vedic.core.config import get_settings, load_config
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.guard.content import current_guard
from vedic.knowledge.for_search import cards_for_search, searched_passages, sets_for_search
from vedic.llm.config import model_book
from vedic.search import preflight as dense_preflight
from vedic.search.build import dense_alias, indexes_root, vectors_root
from vedic.search.keyword import PassageRow as KeywordRow
from vedic.search.keyword import build_indexes
from vedic.search.qdrant import (
    KEEP_BUILDS,
    LOAD_TIMEOUT_S,
    DensePassage,
    DensePoint,
    load_collection,
    load_structs,
    missing_vectors,
    pipeline_dim,
    points_from_archive,
)
from vedic.search.sets_cards import (
    CARDS,
    QUESTIONS,
    SearchUnit,
    card_rows,
    card_units,
    guard_units,
    iter_unit_points,
    missing_units,
    question_units,
)
from vedic.search.translations import copy_point_id, read_copies
from vedic.search.vectors import VectorArchive

app = typer.Typer(no_args_is_help=True)

ScopeOption = Annotated[str, typer.Option("--scope", help="mini or full")]
SCOPES = ("mini", "full")
COLLECTIONS = ("passages", "translations", QUESTIONS, CARDS)


def _scope(value: str) -> Scope:
    if value not in SCOPES:
        typer.echo(f"--scope must be one of {', '.join(SCOPES)}, not {value!r}")
        raise typer.Exit(2)
    return cast(Scope, value)


@app.callback()
def main() -> None:
    """Qdrant collections and keyword indexes. Nothing here pays."""


@app.command("keyword")
def keyword(scope: ScopeOption = "mini") -> None:
    """Build the Devanagari and English keyword indexes of a scope and make them current."""
    chosen = _scope(scope)
    read = 0

    def rows() -> Iterator[KeywordRow]:
        nonlocal read
        for batch in lib_read.searched_passages(chosen):
            for row in batch:
                read += 1
                yield KeywordRow(row.passage_id, row.mantra_id, row.lang, row.text)

    built = build_indexes(rows(), indexes_root(chosen))  # streamed: no passage text is kept
    if not read:
        typer.echo(f"No searched passages in scope {chosen}. Nothing was built.")
        raise typer.Exit(1)
    for script, name in built.items():
        typer.echo(f"{script}: build {name}")
    typer.echo(f"{read} searched passages read. Indexes in {indexes_root(chosen)}")


@app.command("load")
def load(
    collection: Annotated[
        str, typer.Option("--collection", help="passages, translations, questions or cards")
    ] = "passages",
    scope: ScopeOption = "mini",
    vectors_on_disk: Annotated[
        bool,
        typer.Option(
            "--vectors-on-disk",
            help="Keep the original vectors on disk, read on use; the INT8 copy stays in RAM. "
            "The same results, less RAM, a rescore may read from disk.",
        ),
    ] = False,
    keep: Annotated[
        int,
        typer.Option(
            "--keep", min=1, help="How many builds of the collection to keep, the new one too."
        ),
    ] = KEEP_BUILDS,
) -> None:
    """Load a Qdrant collection from the vector archive. Never embeds and never pays.

    `passages`: the searched passages. `translations`: their search-only copies (B2.6).
    `questions` and `cards`: session A's checked sets and study cards (B2.1, B2.2), through
    the injection filter first; they are not loaded while it is not ready.

    Every vector is checked in the archive before Qdrant is touched; then the points are
    streamed in, a batch at a time, never held all at once (4.4)."""
    chosen = _scope(scope)
    if collection not in COLLECTIONS:
        typer.echo(f"Unknown collection {collection!r}. One of: {', '.join(COLLECTIONS)}.")
        raise typer.Exit(2)
    if collection in (QUESTIONS, CARDS):
        _load_units(collection, chosen, on_disk=vectors_on_disk, keep=keep)
        return
    if collection == "translations":
        passages = read_copies(chosen)
    else:
        passages = [
            DensePassage(row.passage_id, row.mantra_id, row.work_id, row.lang, row.veda, row.text)
            for batch in lib_read.searched_passages(chosen)
            for row in batch
        ]
    if not passages:
        typer.echo(f"No {collection} in scope {chosen}. Nothing was loaded.")
        raise typer.Exit(1)
    model_id = model_book().embedding.id
    archive = VectorArchive(vectors_root(model_id), model_id=model_id)
    missing = missing_vectors(passages, archive, model_id=model_id)
    if missing:  # before Qdrant is touched: a streamed load would leave a half-built collection
        typer.echo(
            f"{len(missing)} of {len(passages)} passages have no archived vector. "
            "Embed them first with vedic embed. Nothing was loaded."
        )
        raise typer.Exit(1)
    points: Iterator[DensePoint] = points_from_archive(
        passages, archive, model_id=model_id, dim=pipeline_dim()
    )
    if collection == "translations":  # two copies of one passage need two point IDs
        points = (
            DensePoint(p.passage, p.vector, copy_point_id(p.passage.passage_id, p.passage.lang))
            for p in points
        )
    alias = dense_alias(chosen, collection)
    name = asyncio.run(_load(alias, points, on_disk=vectors_on_disk, keep=keep))
    typer.echo(f"Loaded {len(passages)} passages into {name}. The alias {alias} points to it.")


async def _load(alias: str, points: Iterator[DensePoint], *, on_disk: bool, keep: int) -> str:
    client = AsyncQdrantClient(url=get_settings().qdrant_url, timeout=LOAD_TIMEOUT_S)  # #300
    try:
        return await load_collection(
            client, alias, points, pipeline_dim(), on_disk=on_disk, keep=keep
        )
    finally:
        await client.close()


def _read_units(collection: str, scope: Scope) -> list[SearchUnit]:
    """A scope's set questions or card documents, from session A's reader."""
    try:
        if collection == QUESTIONS:
            return question_units(sets_for_search(scope))
        return card_units(cards_for_search(scope))
    except FileNotFoundError as missing:
        typer.echo(f"Session A's {collection} are not readable: {missing}.")
        raise typer.Exit(1) from None


def _load_units(collection: str, scope: Scope, *, on_disk: bool, keep: int) -> None:
    units = _read_units(collection, scope)
    if not units:
        typer.echo(f"No {collection} in scope {scope}. Nothing was loaded.")
        raise typer.Exit(1)
    model_id = model_book().embedding.id
    archive = VectorArchive(vectors_root(model_id), model_id=model_id)
    missing = missing_units(units, archive, model_id=model_id)
    if missing:  # before Qdrant is touched, as for the passages
        typer.echo(
            f"{len(missing)} of {len(units)} {collection} texts have no archived "
            "vector. Embed them first (the embed group, which pays). Nothing was loaded."
        )
        raise typer.Exit(1)
    units = _filtered(collection, units)
    points = iter_unit_points(units, archive, model_id=model_id, dim=pipeline_dim())
    alias = dense_alias(scope, collection)
    name = asyncio.run(_load_points(alias, points, on_disk=on_disk, keep=keep))
    typer.echo(f"Loaded {len(units)} {collection} texts into {name}. Alias {alias} points to it.")


def _filtered(collection: str, units: list[SearchUnit]) -> list[SearchUnit]:
    """The units the injection filter lets through, before Qdrant is touched. Refuses while
    the filter is not ready: AI-written text is indexed only after it (ARCHITECTURE 13). Stops
    if it could not check any text, after the whole pass, so every failure shows at once and
    the collection in service stays as it was (#348; batch jobs fail loudly)."""
    guard = current_guard()
    state = guard.ready()
    if not state.ready:
        typer.echo(
            f"The injection filter is not ready: {state.detail}. AI-written {collection} are "
            "indexed only after it (ARCHITECTURE 13, #168). Nothing was loaded."
        )
        raise typer.Exit(1)
    guarded = asyncio.run(guard_units(units, guard))
    items = len({unit.unit_id for unit in units})
    if guarded.not_checked:
        reasons = "; ".join(f"{why}: {n}" for why, n in sorted(guarded.failures.items()))
        typer.echo(
            f"The injection filter ({state.guard}) could not check {guarded.not_checked} of "
            f"{len(units)} {collection} texts ({reasons}). Nothing was loaded; the collection "
            "in service is unchanged. Fix the filter and load again."
        )
        raise typer.Exit(1)
    typer.echo(
        f"The injection filter ({state.guard}, {state.detail}) left out {len(guarded.unsafe)} "
        f"of {items} {collection} items."
    )
    if not guarded.kept:
        typer.echo(f"No {collection} are left. Nothing was loaded.")
        raise typer.Exit(1)
    return guarded.kept


async def _load_points(
    alias: str, points: Iterator[qm.PointStruct], *, on_disk: bool, keep: int
) -> str:
    client = AsyncQdrantClient(url=get_settings().qdrant_url, timeout=LOAD_TIMEOUT_S)  # #300
    try:
        return await load_structs(client, alias, points, pipeline_dim(), on_disk=on_disk, keep=keep)
    finally:
        await client.close()


@app.command("preflight")
def preflight(
    scope: ScopeOption = "full",
    sample: Annotated[
        int, typer.Option("--sample", min=0, help="Stored vectors compared with the archive.")
    ] = 50,
    report: Annotated[
        str | None, typer.Option("--report", help="Also write the report as JSON to this file.")
    ] = None,
) -> None:
    """Check, read only, that the dense arm covers the scope's searched passages: the keyword
    indexes, the vector archive and the local Qdrant collection. Names the lexical fallback.
    Embeds nothing and costs nothing. Exits 1 unless the state is `dense`."""
    chosen = _scope(scope)
    expected = [
        DensePassage(row.passage_id, row.mantra_id, row.work_id, row.lang, row.veda, row.text)
        for batch in lib_read.searched_passages(chosen)
        for row in batch
    ]
    own = {p.passage_id for p in expected}
    other = frozenset() if chosen == "full" else frozenset(set(searched_passages("full")) - own)
    model_id = model_book().embedding.id
    root = vectors_root(model_id)
    archive: VectorArchive | None = None
    error = None
    if not root.is_dir():  # a VectorArchive would make the folder; a preflight writes nothing
        error = f"no folder {root}"
    else:
        try:
            archive = VectorArchive(root, model_id=model_id)
        except ValueError as wrong:  # a shard of another model or size
            error = str(wrong)
    alias = dense_alias(chosen)
    client = QdrantClient(url=get_settings().qdrant_url, timeout=30)
    try:
        snapshot = dense_preflight.read_qdrant(
            client, alias, dense_preflight.sample_ids(expected, sample)
        )
    finally:
        client.close()
    result = dense_preflight.assess(
        scope=chosen,
        expected=expected,
        other_scope=other,
        builds=dense_preflight.read_keyword_builds(indexes_root(chosen)),
        archive=archive,
        archive_error=error,
        snapshot=snapshot,
        model_id=model_id,
        dim=pipeline_dim(),
        dense_enabled=bool(load_config("pipeline")["arms"]["dense_passage"]["enabled"]),
    )
    for line in dense_preflight.summary(result):
        typer.echo(line)
    if report:
        path = Path(report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
        typer.echo(f"Report: {path}")
    if result.state != "dense":
        raise typer.Exit(1)


@app.command("card-keywords")
def card_keywords(scope: ScopeOption = "mini") -> None:
    """Build the `kw_card` index of a scope from session A's study cards (B2.2): each card's
    Hindi and English documents, by script, under indexes/<scope>/cards/."""
    chosen = _scope(scope)
    units = _read_units(CARDS, chosen)
    if not units:
        typer.echo(f"No cards in scope {chosen}. Nothing was built.")
        raise typer.Exit(1)
    root = indexes_root(chosen) / CARDS
    built = build_indexes(card_rows(units), root)
    for script, name in built.items():
        typer.echo(f"{script}: build {name}")
    typer.echo(f"{len(units)} card documents read. Index in {root}")
