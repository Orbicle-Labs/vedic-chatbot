"""``vedic lib``: build the library from the Excel export and check what was built."""

from __future__ import annotations

import json
from typing import Annotated

import typer

from vedic.core.config import app_config, get_settings
from vedic.core.database import get_engine
from vedic.library.config import library_config
from vedic.library.loader import build_library
from vedic.library.report import library_report

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command()
def build(
    force: Annotated[bool, typer.Option(help="Rebuild even if nothing changed.")] = False,
    quiet: Annotated[bool, typer.Option(help="Do not list each work.")] = False,
) -> None:
    """Load the export into the lib tables. No model calls, no cost."""
    settings = get_settings()
    if not settings.data_dir.is_dir():
        typer.echo(f"No export at {settings.data_dir}. Set VEDIC_HOME or VEDIC_LOCAL_DIR.")
        raise typer.Exit(1)
    outcome = build_library(
        get_engine(),
        data_dir=settings.data_dir,
        config=library_config(),
        scope=app_config().scope,
        force=force,
        progress=None if quiet else typer.echo,
    )
    if outcome.skipped:
        typer.echo(f"Nothing to do: the library is already built from {outcome.fingerprint}.")
        return
    typer.echo(f"Built {outcome.fingerprint}: " + json.dumps(outcome.counts))


@app.command()
def check() -> None:
    """Print the counts of the built library (see docs/DATA.md)."""
    typer.echo(json.dumps(library_report(get_engine()), indent=2, ensure_ascii=False))
