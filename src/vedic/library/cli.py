"""Session A's command group `vedic lib`: ingest, passages and library builds.

    uv run vedic lib ingest

Rules only. No model calls and no paid runs in this group.
"""

from __future__ import annotations

import typer

from vedic.core.config import get_settings
from vedic.core.database import get_engine
from vedic.library.ingest import Scope, run_ingest
from vedic.library.tables import load_tables

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Library builds. Session A."""


@app.command()
def ingest() -> None:
    """Load the Excel export into the lib tables. A second run over the same export changes
    nothing. Prints counts only, never library text."""
    summary = run_ingest(get_settings().data_dir, load_tables(), get_engine(), Scope.from_config())
    for line in summary.lines():
        typer.echo(line)
