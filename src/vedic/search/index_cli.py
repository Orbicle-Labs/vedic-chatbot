"""vedic index: Qdrant collections and keyword indexes. Session B. No command here pays.

    vedic index keyword --scope mini|full      build both keyword indexes from A's passages
    vedic index load --collection passages --scope mini|full
                                               load Qdrant from the vector archive only

Both read session A's searched passages (`vedic.db.lib_read.searched_passages`). A load never
embeds: a passage without an archived vector stops it before anything is written, and
`vedic embed` is the command that pays.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Annotated, cast

import typer
from qdrant_client import AsyncQdrantClient

from vedic.core.config import get_settings
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.llm.config import model_book
from vedic.search.build import dense_alias, indexes_root, vectors_root
from vedic.search.keyword import PassageRow as KeywordRow
from vedic.search.keyword import build_indexes
from vedic.search.qdrant import (
    DensePassage,
    DensePoint,
    MissingVectors,
    load_collection,
    pipeline_dim,
    points_from_archive,
)
from vedic.search.translations import copy_point_id, read_copies
from vedic.search.vectors import VectorArchive

app = typer.Typer(no_args_is_help=True)

ScopeOption = Annotated[str, typer.Option("--scope", help="mini or full")]
SCOPES = ("mini", "full")
COLLECTIONS = ("passages", "translations")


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
        str, typer.Option("--collection", help="passages or translations")
    ] = "passages",
    scope: ScopeOption = "mini",
) -> None:
    """Load a Qdrant collection from the vector archive. Never embeds and never pays.

    `passages`: the searched passages. `translations`: their search-only copies (B2.6)."""
    chosen = _scope(scope)
    if collection not in COLLECTIONS:
        typer.echo(f"Unknown collection {collection!r}. One of: {', '.join(COLLECTIONS)}.")
        raise typer.Exit(2)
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
    try:
        points = list(points_from_archive(passages, archive, model_id=model_id, dim=pipeline_dim()))
        if collection == "translations":  # two copies of one passage need two point IDs
            points = [
                DensePoint(p.passage, p.vector, copy_point_id(p.passage.passage_id, p.passage.lang))
                for p in points
            ]
    except MissingVectors as missing:
        typer.echo(
            f"{len(missing.passage_ids)} of {len(passages)} passages have no archived vector. "
            "Embed them first with vedic embed. Nothing was loaded."
        )
        raise typer.Exit(1) from None
    alias = dense_alias(chosen, collection)
    name = asyncio.run(_load(alias, points))
    typer.echo(f"Loaded {len(points)} passages into {name}. The alias {alias} points to it.")


async def _load(alias: str, points: list[DensePoint]) -> str:
    client = AsyncQdrantClient(url=get_settings().qdrant_url)
    try:
        return await load_collection(client, alias, points, pipeline_dim())
    finally:
        await client.close()
