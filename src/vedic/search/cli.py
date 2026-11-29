"""``vedic index`` (keyword indexes and lookups) and ``vedic embed`` (vectors)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from vedic.core.config import get_settings
from vedic.core.database import get_async_engine, get_engine
from vedic.llm import build_gateway, models_config
from vedic.search.embed import embed_records, estimate, pending_records, pilot_mantras
from vedic.search.indexes import build_indexes, load_indexes
from vedic.search.vectors import PostgresVectorStore

index_app = typer.Typer(no_args_is_help=True, add_completion=False)
embed_app = typer.Typer(no_args_is_help=True, add_completion=False)

MAX_EMBED_CHARS = 8_000  # well inside the model's input limit, for every script


def index_root() -> Path:
    return get_settings().work_dir / "index"


@index_app.command("build")
def index_build() -> None:
    """Build the keyword indexes and lookups from the library. No model cost."""
    folder = build_indexes(get_engine(), index_root(), progress=typer.echo)
    typer.echo(f"Indexes written to {folder}")


@index_app.command("check")
def index_check() -> None:
    """Load the current indexes and print their sizes."""
    indexes = load_indexes(index_root())
    summary = {
        "fingerprint": indexes.fingerprint,
        "mantras": len(indexes.mantras),
        "names": len(indexes.names),
        "pada_words": len(indexes.words),
    }
    typer.echo(json.dumps(summary, indent=2))


@embed_app.command("run")
def embed_run(
    pilot: Annotated[
        int, typer.Option(help="Embed only this many mantras (the regression set's first).")
    ] = 0,
    yes: Annotated[bool, typer.Option("--yes", help="Skip the cost question.")] = False,
    concurrency: Annotated[int, typer.Option(help="Requests in flight at once.")] = 4,
) -> None:
    """Embed every searched record that has no vector for its current text."""
    asyncio.run(_embed(pilot=pilot, yes=yes, concurrency=concurrency))


async def _embed(*, pilot: int, yes: bool, concurrency: int) -> None:
    config = models_config()
    role, model = config.model_for("embed")
    if model.embedding is None:
        raise typer.BadParameter("the embed role must point at an embedding model")
    engine = get_async_engine()
    mantras = None
    if pilot:
        indexes = load_indexes(index_root())
        gold = _regression_mantras()
        mantras = pilot_mantras(list(indexes.mantras), gold, pilot)
    records = await pending_records(
        engine, model=role.model, mantras=mantras, max_chars=MAX_EMBED_CHARS
    )
    planned = estimate(records, model)
    typer.echo(
        f"{planned.records:,} records, {planned.characters:,} characters, "
        f"about {planned.tokens:,} tokens, about ${planned.usd:.2f} on {model.id}."
    )
    if not records:
        return
    if not yes:
        typer.confirm("Embed them?", abort=True)
    gateway = build_gateway(daily_cap_usd=max(planned.usd * 1.5, 1.0) + 40)
    stored = await embed_records(
        records,
        gateway=gateway,
        store=PostgresVectorStore(engine),
        model=role.model,
        batch_size=model.embedding.max_batch,
        concurrency=concurrency,
        progress=_every(2_000),
    )
    typer.echo(f"Stored {stored:,} vectors.")


def _every(step: int) -> Callable[[int, int], None]:
    """Report progress about every ``step`` items, and at the end."""
    last = [0]

    def report(done: int, total: int) -> None:
        if done - last[0] >= step or done == total:
            last[0] = done
            typer.echo(f"{done:,} / {total:,}")

    return report


def _regression_mantras() -> list[str]:
    from vedic.core.config import REPO_ROOT

    path = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [str(row["verse_id"]) for row in rows]
