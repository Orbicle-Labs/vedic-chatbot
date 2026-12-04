"""Session A's command group `vedic lib`: ingest, passages, library builds, and the topic import.

    uv run vedic lib ingest

Rules only. No model calls and no paid runs in this group.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

import typer
from sqlalchemy.exc import DBAPIError

from vedic.core.config import get_settings
from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.knowledge.for_search import FIRST_TOPICS as FIRST_LIST
from vedic.knowledge.meanings_run import run_meanings, write_recut, write_samples
from vedic.knowledge.topic_review import (
    apply_review,
    import_problems,
    read_added,
    read_reworded,
    read_settled,
    read_sheet,
    summary,
)
from vedic.knowledge.topics_run import load_taxonomy, write_taxonomy
from vedic.library.build import fingerprint as fingerprint_of
from vedic.library.build import run_passages
from vedic.library.ingest import Scope, run_ingest
from vedic.library.tables import load_tables
from vedic.library.words import run_words

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Library builds. Session A."""


@contextmanager
def quiet_database_errors() -> Iterator[None]:
    """A database error names the rows it tried to write, library text included (X on #103).
    Print only its kind and the constraint it broke, and stop."""
    try:
        yield
    except DBAPIError as error:
        diag = getattr(error.orig, "diag", None)
        constraint = getattr(diag, "constraint_name", None)
        where = f" on {constraint}" if constraint else ""
        typer.echo(
            f"Refused by the database: {type(error.orig).__name__}{where}. The rows are not "
            "shown, because they hold library text.",
            err=True,
        )
        raise typer.Exit(1) from None


@app.command()
def ingest() -> None:
    """Load the Excel export into the lib tables. A second run over the same export changes
    nothing. Prints counts only, never library text."""
    with quiet_database_errors():
        summary = run_ingest(
            get_settings().data_dir, load_tables(), get_engine(), Scope.from_config()
        )
    for line in summary.lines():
        typer.echo(line)


@app.command()
def passages() -> None:
    """Cut every stored record into passages of about 500 characters. A second run changes
    nothing and keeps every passage ID. Prints counts only."""
    with quiet_database_errors():
        counts = run_passages(get_engine(), Scope.from_config().searched_languages)
    typer.echo(
        f"passages {counts['passages']:,} from {counts['records']:,} records, "
        f"{counts['searched']:,} searched; {counts['records_changed']:,} records changed, "
        f"{counts['passages_removed']:,} passages removed"
    )


@app.command()
def words() -> None:
    """Build the pada word index, `kb.pada_words`, from the mantras' pada text. A second run
    changes nothing. Prints counts only."""
    with quiet_database_errors():
        counts = run_words(get_engine())
    typer.echo(
        f"pada words {counts['words']:,} of {counts['mantras']:,} mantras"
        f" ({counts['no_words']:,} without pada text); {counts['mantras_changed']:,} mantras"
        " changed"
    )


@app.command()
def meanings() -> None:
    """Build the word-meaning dictionary, `kb.word_meanings`, with the parser profiles of
    `vedic.knowledge.dictionary` (task A2.2). Rules only. Prints counts only."""
    with quiet_database_errors():
        built = run_meanings(get_engine())
    for counts in built:
        typer.echo(counts.line())


@app.command("meanings-sample")
def meanings_sample(
    recut: Annotated[
        bool,
        typer.Option(
            "--recut",
            help="Leave the sheets as they are and write beside each its rows under the"
            " current rules (#105).",
        ),
    ] = False,
) -> None:
    """Write one sheet per profile, 300 entries in a fixed random order, for the person who
    checks the dictionary. The sheets quote the commentaries, so they stay in vedic-local.
    A sheet that already holds a person's marks is kept, never overwritten: move it away to
    sample that profile again. With --recut, read each sheet there is and write
    `<profile>-recut.csv` beside it: every old row with the word and meaning the current rules
    give the same place, and whether they are the same, changed or gone. Prints paths and
    counts only."""
    with quiet_database_errors():
        if recut:
            for path, states in write_recut(get_engine()):
                counts = ", ".join(f"{state} {n}" for state, n in sorted(states.items()))
                typer.echo(f"wrote {path}: {counts}")
            return
        written, kept = write_samples(get_engine())
    for path in written:
        typer.echo(f"wrote {path}")
    for path in kept:
        typer.echo(f"kept {path}: it holds marks")


def _library(scope: str) -> Literal["full", "mini"]:
    if scope not in ("full", "mini"):
        raise typer.BadParameter("scope is full or mini")
    return "mini" if scope == "mini" else "full"


@app.command()
def build(
    scope: Annotated[str, typer.Option(help="full: the whole export. mini: the C2 test corpus.")],
) -> None:
    """Build the library from the Excel export: ingest, then passages, then the pada word
    index, then the fingerprint. Mini stores only the mini-library mantras' Hindi, Sanskrit
    and English records; the word index always holds every mantra."""
    library = _library(scope)
    search_scope = Scope.from_config()
    with quiet_database_errors():
        summary = run_ingest(
            get_settings().data_dir, load_tables(), get_engine(), search_scope, library
        )
    for line in summary.lines():
        typer.echo(line)
    passages()
    words()
    typer.echo(fingerprint_of(get_engine(), library))


@app.command()
def fingerprint(
    scope: Annotated[str, typer.Option(help="full or mini")] = "full",
) -> None:
    """Print one line made from every passage ID of the library. Two laptops with the same
    line hold the same passages."""
    typer.echo(fingerprint_of(get_engine(), _library(scope)))


REVIEWED_SHEET = ("reports", "l", "gpt", "2-topics", "topics_reviewed.csv")  # the lead's copy


def _beside(given: Path | None, default: Path) -> Path | None:
    """A file named by an option, which must exist, or else the default file when it exists."""
    if given is not None and not given.is_file():
        raise typer.BadParameter(f"no file {given}")
    return given or (default if default.is_file() else None)


@app.command("topics-import")
def topics_import(
    sheet: Annotated[
        Path | None,
        typer.Option(help="The reviewed sheet. Default: the lead's copy in reports/l/gpt."),
    ] = None,
    settled: Annotated[
        Path | None,
        typer.Option(help="The UNSURE rows settled: id, take, why. Default: v1-settled.csv."),
    ] = None,
    added: Annotated[
        Path | None,
        typer.Option(help="The missing themes that hold, labelled. Default: v1-added.csv."),
    ] = None,
    reworded: Annotated[
        Path | None,
        typer.Option(help="Labels reworded for the commit check. Default: v1-reworded.csv."),
    ] = None,
    write: Annotated[
        bool, typer.Option("--write", help="Write config/taxonomy/v1.yaml. Else only check.")
    ] = False,
) -> None:
    """Import the reviewed topic sheet as version 1 of the topic list (task A2.3, #109). Free:
    no model call. Reads config/taxonomy/v1-draft.yaml and the sheet, with A's settled UNSURE
    rows, added themes and reworded labels from the work folder's topics when they are there.
    Prints IDs and counts, no label. Writes nothing while a check fails, and nothing without
    --write."""
    settings = get_settings()
    folder = settings.work_dir / "knowledge" / "topics"
    sheet = sheet or settings.local_dir.joinpath(*REVIEWED_SHEET)
    if not sheet.is_file():
        typer.echo(f"No reviewed sheet at {sheet} yet.")
        raise typer.Exit(1)
    settled_file = _beside(settled, folder / "v1-settled.csv")
    added_file = _beside(added, folder / "v1-added.csv")
    reworded_file = _beside(reworded, folder / "v1-reworded.csv")
    draft = load_taxonomy(FIRST_LIST)
    try:
        imported = apply_review(
            draft,
            read_sheet(sheet),
            settled=read_settled(settled_file) if settled_file else None,
            added=read_added(added_file) if added_file else (),
            reworded=read_reworded(reworded_file) if reworded_file else None,
        )
    except ValueError as error:
        typer.echo(f"Refused: {error}")
        raise typer.Exit(1) from None
    for line in summary(draft, imported):
        typer.echo(line)
    found = import_problems(draft, imported)
    for problem in found:
        typer.echo(f"Check: {problem}")
    if found:
        raise typer.Exit(1)
    if not write:
        typer.echo("Every check passes. Nothing written: --write writes config/taxonomy/v1.yaml.")
        return
    inputs = [p for p in (sheet, settled_file, added_file, reworded_file) if p is not None]
    key = content_hash(*(p.read_text(encoding="utf-8-sig") for p in inputs))
    source = f"review of {FIRST_LIST}: {', '.join(p.name for p in inputs)} {key}"
    path = write_taxonomy(
        imported.output, source, "v1", based_on=FIRST_LIST, removed=imported.removed
    )
    typer.echo(f"Wrote {path}")
