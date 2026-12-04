"""vedic embed: paid embedding runs. Session B.

Every command follows the contract of CLAUDE.md rule 4. It prints its item count, its token
estimate and its cost estimate, then:

- `--max-usd 0` stops there: nothing is sent and nothing is spent;
- an estimate above `--max-usd` is refused;
- with no `--max-usd` it waits for a typed "yes", refuses where nobody can type, and never
  takes an empty input as a yes.

`--max-usd` has no short form and no environment variable. The budget gate checks every
command that names `vedic` before it runs (docs/WORKFLOW.md section 11).
"""

from __future__ import annotations

import asyncio
import math
import sys
from collections.abc import Sequence
from typing import Annotated, cast

import typer

from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow, Scope
from vedic.knowledge import sets_run
from vedic.knowledge.for_search import cards_for_search, sets_for_search
from vedic.llm import Embeddings, embed, ledger
from vedic.llm.config import model_book
from vedic.search.build import vectors_root
from vedic.search.embed import (
    EmbedItem,
    document_item,
    embed_into_archive,
    estimate,
    format_text,
    passage_title,
    shorten,
)
from vedic.search.qdrant import DensePassage
from vedic.search.sets_cards import SearchUnit, card_units, question_units
from vedic.search.translations import read_copies, translations_file
from vedic.search.vectors import FULL_DIM, VectorArchive

app = typer.Typer(no_args_is_help=True)

MaxUsd = Annotated[
    float | None,
    typer.Option(
        "--max-usd",
        help="The most this run may cost, in US dollars. 0 prints the estimate and spends nothing.",
        show_default=False,
    ),
]

CHECK_DIM = 1536
MIN_COSINE = 0.9999
# Invented sentences, not library text, so the check needs no data and shows nothing private.
SAMPLE_TEXTS = (
    "The river runs past the old mill and turns toward the hills.",
    "A small lamp burns in the window of the house at the end of the lane.",
    "Morning light falls on the courtyard where the children play.",
    "The teacher writes three words on the board and asks for their meaning.",
    "Rain clouds gather over the fields before the evening meal.",
    "The traveller rests under a tree and counts the miles still to go.",
    "A bell rings twice, and the market slowly becomes quiet.",
    "The garden needs water every day during the dry months.",
    "Two friends share bread on the steps of the library.",
    "The mountain path is narrow, so the walkers go one by one.",
    "नदी पुरानी चक्की के पास से बहती है और पहाड़ों की ओर मुड़ती है।",
    "गली के अंत वाले घर की खिड़की में एक छोटा दीपक जलता है।",
    "सुबह की धूप आँगन में पड़ती है जहाँ बच्चे खेलते हैं।",
    "शिक्षक बोर्ड पर तीन शब्द लिखते हैं और उनका अर्थ पूछते हैं।",
    "शाम के भोजन से पहले खेतों पर बादल घिर आते हैं।",
    "यात्री पेड़ के नीचे आराम करता है और बची हुई दूरी गिनता है।",
    "घंटी दो बार बजती है और बाज़ार धीरे-धीरे शांत हो जाता है।",
    "सूखे महीनों में बगीचे को हर दिन पानी चाहिए।",
    "दो मित्र पुस्तकालय की सीढ़ियों पर रोटी बाँटते हैं।",
    "पहाड़ का रास्ता संकरा है, इसलिए यात्री एक-एक करके चलते हैं।",
)


def can_type() -> bool:
    """True when a person at a terminal can answer a question."""
    return sys.stdin.isatty()


def may_spend(estimate_usd: float, max_usd: float | None) -> bool:
    """Rule 4. True when the run may start. False for `--max-usd 0`. Exits on a refusal."""
    typer.echo(f"Cost estimate: at most ${estimate_usd:.6f}")
    if max_usd is None:
        if not can_type():
            typer.echo("Refused: no --max-usd was given, and nobody here can type a yes.")
            raise typer.Exit(2)
        answer = input("Type yes to run it: ")
        if answer.strip().lower() != "yes":
            typer.echo("Not started.")
            raise typer.Exit(1)
        return True
    if max_usd < 0:
        typer.echo("Refused: --max-usd cannot be negative.")
        raise typer.Exit(2)
    if max_usd == 0:
        typer.echo("--max-usd 0: estimate only. Nothing was sent and nothing was spent.")
        return False
    if estimate_usd > max_usd:
        typer.echo(f"Refused: the estimate is above --max-usd {max_usd}.")
        raise typer.Exit(1)
    return True


def cosine(first: Sequence[float], second: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    norms = math.sqrt(sum(a * a for a in first)) * math.sqrt(sum(b * b for b in second))
    return dot / norms


async def _both_sizes(texts: list[str]) -> tuple[Embeddings, Embeddings]:
    full = await embed(texts, dim=FULL_DIM)
    short = await embed(texts, dim=CHECK_DIM)
    return full, short


@app.callback()
def main() -> None:
    """Paid embedding runs. Every command takes --max-usd."""


@app.command("shortening-check")
def shortening_check(max_usd: MaxUsd = None) -> None:
    """Our shortened vector against the API's vector at 1,536, on 20 invented texts."""
    model = model_book().embedding
    texts = [format_text("doc-v1", text) for text in SAMPLE_TEXTS]
    chars = 2 * sum(len(text) for text in texts)
    typer.echo(
        f"Items: {len(texts)} invented texts, each embedded at {FULL_DIM} and at {CHECK_DIM}. "
        f"Tokens: at most {chars}, one per character."
    )
    if not may_spend(chars * model.usd_in / 1_000_000, max_usd):
        return
    with ledger.tagged("embed-shortening-check"):  # every paid call names its job (#271)
        full, short = asyncio.run(_both_sizes(texts))
    cosines = [
        cosine(shorten(long_vector, CHECK_DIM), short_vector)
        for long_vector, short_vector in zip(full.vectors, short.vectors, strict=True)
    ]
    lengths = [math.sqrt(sum(value * value for value in vector)) for vector in short.vectors]
    typer.echo(
        f"Lowest cosine of ours against the API's: {min(cosines):.6f}. "
        f"The API's vectors at {CHECK_DIM} have lengths {min(lengths):.4f} to {max(lengths):.4f}. "
        f"Paid: ${full.cost_usd + short.cost_usd:.6f}."
    )
    if min(cosines) < MIN_COSINE:
        typer.echo(f"FAILED: a cosine is below {MIN_COSINE}. Shortening is not safe.")
        raise typer.Exit(1)
    typer.echo(f"PASSED: every cosine is at least {MIN_COSINE}.")


SCOPES = ("mini", "full")


def passage_item(row: IndexPassageRow) -> EmbedItem:
    """The text sent for a passage: `doc-v1` with its title. `vedic.search.qdrant.passage_key`
    computes the same key when a load reads the archive."""
    return document_item(row.text, passage_title(row.mantra_id, row.work_id))


def chosen_passages(scope: Scope, lang: str | None, limit: int | None) -> list[IndexPassageRow]:
    """The searched passages of a scope in passage_id order, the first `limit` of one language
    when asked: the pilot's fixed sample."""
    rows: list[IndexPassageRow] = []
    for batch in lib_read.searched_passages(scope):
        rows.extend(row for row in batch if lang is None or row.lang == lang)
        if limit is not None and len(rows) >= limit:
            return rows[:limit]
    return rows


@app.command("passages")
def passages(
    scope: Annotated[str, typer.Option("--scope", help="mini or full")] = "mini",
    lang: Annotated[
        str | None, typer.Option("--lang", help="Only this language (hi, sa, en), for the pilot.")
    ] = None,
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Only the first N passages, for the pilot.")
    ] = None,
    max_usd: MaxUsd = None,
) -> None:
    """Embed the searched passages of a scope into the archive, at full size. Passages whose
    key is archived already cost nothing, so a second run pays nothing (rule 10)."""
    if scope not in SCOPES:
        typer.echo(f"--scope must be one of {', '.join(SCOPES)}, not {scope!r}")
        raise typer.Exit(2)
    model = model_book().embedding
    rows = chosen_passages(cast(Scope, scope), lang, limit)  # the scope is checked above
    items = [passage_item(row) for row in rows]
    archive = VectorArchive(vectors_root(model.id), model_id=model.id)
    plan = estimate(items, archive, model)
    typer.echo(
        f"Items: {len(items)} passages of scope {scope}"
        f"{f', language {lang}' if lang else ''}; {plan.already_archived} archived already, "
        f"{plan.items} to embed. Tokens: at most {plan.chars}, one per character."
    )
    if not may_spend(plan.usd_upper, max_usd):
        return
    if plan.items == 0:
        typer.echo("Every passage is archived already. Nothing was sent.")
        return
    with ledger.tagged(f"embed-passages-{scope}"):  # every paid call names its job (#271)
        done = asyncio.run(embed_into_archive(items, archive, model_id=model.id))
    per_char = "" if done.input_tokens is None else f", {done.input_tokens / plan.chars:.3f} a char"
    typer.echo(
        f"Embedded {done.embedded} in {done.calls} calls. Tokens: "
        f"{'not reported' if done.input_tokens is None else done.input_tokens}{per_char}. "
        f"Paid: ${done.cost_usd:.6f}. Archive: {archive.root}"
    )


@app.command("translations")
def translations(
    scope: Annotated[str, typer.Option("--scope", help="mini or full")] = "mini",
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Only the first N copies, for a pilot.")
    ] = None,
    max_usd: MaxUsd = None,
) -> None:
    """Embed the search-only translation copies of a scope (A2.7, #138) into the archive, at
    full size, each with its original passage's title. Archived keys cost nothing (rule 10)."""
    if scope not in SCOPES:
        typer.echo(f"--scope must be one of {', '.join(SCOPES)}, not {scope!r}")
        raise typer.Exit(2)
    copies: list[DensePassage] = read_copies(cast(Scope, scope))[:limit]
    if not copies:
        typer.echo(f"No translation copies for scope {scope} in {translations_file()}.")
        raise typer.Exit(1)
    model = model_book().embedding
    items = [document_item(c.text, passage_title(c.mantra_id, c.work_id)) for c in copies]
    archive = VectorArchive(vectors_root(model.id), model_id=model.id)
    plan = estimate(items, archive, model)
    typer.echo(
        f"Items: {len(items)} copies of scope {scope}; {plan.already_archived} archived "
        f"already, {plan.items} to embed. Tokens: at most {plan.chars}, one per character."
    )
    if not may_spend(plan.usd_upper, max_usd):
        return
    if plan.items == 0:
        typer.echo("Every copy is archived already. Nothing was sent.")
        return
    with ledger.tagged(f"embed-translations-{scope}"):  # every paid call names its job (#271)
        done = asyncio.run(embed_into_archive(items, archive, model_id=model.id))
    typer.echo(
        f"Embedded {done.embedded} in {done.calls} calls. Paid: ${done.cost_usd:.6f}. "
        f"Archive: {archive.root}"
    )


ScopeArg = Annotated[str, typer.Option("--scope", help="mini or full")]
LimitArg = Annotated[
    int | None, typer.Option("--limit", min=1, help="Only the first N texts, for a pilot.")
]


@app.command("questions")
def questions(
    scope: ScopeArg = "mini",
    limit: LimitArg = None,
    experiment: Annotated[
        str | None,
        typer.Option(
            "--experiment",
            help="Read the sets of session A's experiment of this name "
            "(sets-experiments/<name>/), for E2, in place of the product's sets.",
        ),
    ] = None,
    max_usd: MaxUsd = None,
) -> None:
    """Embed the questions of a scope's checked sets (B2.1) into the archive, Hindi and English,
    in `query-v1`. Archived keys cost nothing (rule 10): a question two experiments both wrote
    is paid once."""
    chosen = _scope_or_exit(scope)
    try:
        root = sets_run.store_dir(experiment)
    except ValueError as wrong:
        typer.echo(f"--experiment: {wrong}.")
        raise typer.Exit(2) from None
    try:
        units = question_units(sets_for_search(chosen, root=root))[:limit]
    except FileNotFoundError as missing:
        typer.echo(f"Session A's sets are not readable: {missing}. Nothing was sent.")
        raise typer.Exit(1) from None
    what = f"set questions of scope {chosen}" + (f", experiment {experiment}" if experiment else "")
    tag = f"embed-questions-{chosen}" + (f"-{experiment}" if experiment else "")
    _embed_units(units, what, max_usd, tag=tag)


@app.command("cards")
def cards(scope: ScopeArg = "mini", limit: LimitArg = None, max_usd: MaxUsd = None) -> None:
    """Embed the documents of a scope's study cards (B2.2) into the archive, Hindi and English,
    in `doc-v1` with the card's title. Archived keys cost nothing (rule 10)."""
    chosen = _scope_or_exit(scope)
    try:
        units = card_units(cards_for_search(chosen))[:limit]
    except FileNotFoundError as missing:
        typer.echo(f"Session A's cards are not readable: {missing}. Nothing was sent.")
        raise typer.Exit(1) from None
    _embed_units(units, f"card documents of scope {chosen}", max_usd, tag=f"embed-cards-{chosen}")


def _scope_or_exit(scope: str) -> Scope:
    if scope not in SCOPES:
        typer.echo(f"--scope must be one of {', '.join(SCOPES)}, not {scope!r}")
        raise typer.Exit(2)
    return cast(Scope, scope)


def _embed_units(
    units: Sequence[SearchUnit], what: str, max_usd: float | None, *, tag: str
) -> None:
    if not units:
        typer.echo(f"No {what}. Nothing was sent.")
        raise typer.Exit(1)
    model = model_book().embedding
    items = [unit.item() for unit in units]
    archive = VectorArchive(vectors_root(model.id), model_id=model.id)
    plan = estimate(items, archive, model)
    typer.echo(
        f"Items: {len(items)} {what}; {plan.already_archived} archived already, {plan.items} "
        f"to embed. Tokens: at most {plan.chars}, one per character."
    )
    if not may_spend(plan.usd_upper, max_usd):
        return
    if plan.items == 0:
        typer.echo("Every text is archived already. Nothing was sent.")
        return
    with ledger.tagged(tag):  # every paid call names its job (#271)
        done = asyncio.run(embed_into_archive(items, archive, model_id=model.id))
    typer.echo(
        f"Embedded {done.embedded} in {done.calls} calls. Paid: ${done.cost_usd:.6f}. "
        f"Archive: {archive.root}"
    )
