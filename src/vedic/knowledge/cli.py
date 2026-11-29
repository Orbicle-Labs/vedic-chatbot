"""vedic gen: session A's paid runs. Sets, cards and topics.

Every command follows CLAUDE.md rule 4. It prints its item count, its token estimate and its
cost estimate, then:

- `--max-usd 0` stops there: nothing is sent, fetched or spent;
- an estimate above `--max-usd` is refused;
- with no `--max-usd` it waits for a typed "yes", refuses where nobody can type, and never
  takes an empty input as a yes.

The budget gate checks every command that names `vedic` before it runs (WORKFLOW section 11).
Only the pilots fit a phase budget; a bulk run waits for the lead.
"""

from __future__ import annotations

import asyncio
import sys
from collections import Counter
from pathlib import Path
from typing import Annotated, Any

import typer

from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.knowledge import sets_run, topics, topics_run
from vedic.knowledge.sets import (
    PROMPT,
    ROLE,
    SetsOutput,
    build_sets,
    estimate,
    item_key,
    pilot_order,
    user_message,
)
from vedic.llm import complete_structured
from vedic.llm.batch import BatchItem, fetch_batch, parse_results, poll_batch, submit_batch
from vedic.llm.config import model_book
from vedic.llm.prompts import load_prompt

app = typer.Typer(no_args_is_help=True, add_completion=False)

MaxUsd = Annotated[
    float | None,
    typer.Option(
        "--max-usd",
        help="The most this run may cost, in US dollars. 0 prints the estimate and spends nothing.",
        show_default=False,
    ),
]


@app.callback()
def main() -> None:
    """Sets, cards and topics. Paid. Every command takes --max-usd."""


def can_type() -> bool:
    return sys.stdin.isatty()


def may_spend(estimate_usd: float, max_usd: float | None) -> bool:
    """Rule 4. True when the run may go on. False for `--max-usd 0`. Exits on a refusal."""
    typer.echo(f"Cost estimate: ${estimate_usd:.4f} at the batch price")
    if max_usd is None:
        if not can_type():
            typer.echo("Refused: no --max-usd was given, and nobody here can type a yes.")
            raise typer.Exit(2)
        if input("Type yes to run it: ").strip().lower() != "yes":
            typer.echo("Not started.")
            raise typer.Exit(1)
        return True
    if max_usd < 0:
        typer.echo("Refused: --max-usd cannot be negative.")
        raise typer.Exit(2)
    if max_usd == 0:
        typer.echo("--max-usd 0: estimate only. Nothing was sent, fetched or spent.")
        return False
    if estimate_usd > max_usd:
        typer.echo(f"Refused: the estimate is above --max-usd {max_usd}.")
        raise typer.Exit(1)
    return True


def _fetch_ended(jobs: list[dict[str, Any]], root: Path) -> list[dict[str, Any]]:
    """Fetch every job that has ended, check its sets and store them under `root`. Returns the
    jobs left."""
    left: list[dict[str, Any]] = []
    checker = None
    for job in jobs:
        polled = asyncio.run(poll_batch(job["job_id"]))
        if polled.status == "submitted":
            left.append(job)
            continue
        results = asyncio.run(fetch_batch(job["job_id"]))
        parsed = parse_results(results, SetsOutput)
        engine = get_engine()
        with engine.connect() as conn:
            if checker is None:
                checker = sets_run.build_checker(conn)
            passages = {
                p.passage_id: p for p in sets_run.load_passages(conn, list(job["keys"].values()))
            }
        stats: Counter[str] = Counter()
        rows: list[dict[str, Any]] = []
        done: list[dict[str, Any]] = []
        for key, passage_id in job["keys"].items():
            output = parsed.get(key)
            passage = passages.get(passage_id)
            if output is None or passage is None:
                stats["failed"] += 1  # not marked done: the next run sends it again
                continue
            found, counts = build_sets(passage, key, output, checker)
            rows += found
            stats.update(counts)
            done.append(
                {"key": key, "passage_id": passage_id, "job_id": job["job_id"], "sets": len(found)}
            )
        sets_run.append_lines("sets.jsonl", rows, root)
        sets_run.append_lines("done.jsonl", done, root)
        kept = sum(1 for row in rows if row["quote_ok"] and row["terms_ok"])
        typer.echo(
            f"Job {job['job_id']}: {len(done):,} passages done, {stats['failed']:,} failed; "
            f"{len(rows):,} sets, {kept:,} pass the quote and term checks."
        )
    return left


@app.command()
def sets(
    max_usd: MaxUsd = None,
    pilot: Annotated[
        int, typer.Option(help="The first N passages of the pilot order. 0 means every one.")
    ] = 2000,
    batch_items: Annotated[
        int,
        typer.Option(
            min=1,
            help="Passages per batch. The gateway holds each batch's worst case against the "
            "daily cap until it is fetched, so a batch must fit under the cap.",
        ),
    ] = 4000,
    scope: Annotated[
        str, typer.Option(help="full: every searched passage. mini: the mini library's.")
    ] = "full",
    experiment: Annotated[
        str | None,
        typer.Option(
            help="Keep this run apart, under sets-experiments/<name>/, with its own keys: a "
            "comparison run with another setting (#38). Its sets are never product sets.",
        ),
    ] = None,
) -> None:
    """Question-and-answer sets for searched passages, through the batch interface. A passage
    that has its sets, or waits in a batch, is never sent again. Run it again to fetch."""
    try:
        root = sets_run.store_dir(experiment)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    if experiment:
        typer.echo(f"Experiment {experiment}: kept apart in {root}.")
    book = model_book()
    spec = book.role(ROLE)
    model = book.claude_model(spec)
    prompt = load_prompt(PROMPT)
    with get_engine().connect() as conn:
        try:
            ids = pilot_order(sets_run.searched_ids(conn, scope))
        except ValueError as error:
            raise typer.BadParameter(str(error)) from error
        chosen = ids[:pilot] if pilot else ids
        passages = sets_run.load_passages(conn, chosen)
    jobs: list[dict[str, Any]] = [
        {"job_id": job_id, "keys": keys} for job_id, keys in sets_run.pending_job_keys(root).items()
    ]
    waiting = {key for job in jobs for key in job["keys"]}
    done = sets_run.done_keys(root)
    todo = {}
    for passage in passages:
        key = item_key(passage, prompt.sha, model.id, experiment)
        if key not in done and key not in waiting:
            todo[key] = passage
    typer.echo(
        f"Passages: {len(passages):,} chosen, {len(passages) - len(todo):,} done or waiting, "
        f"{len(todo):,} to send. Batch jobs waiting: {len(jobs)}."
    )
    est = estimate(
        list(todo.values()),
        system_chars=len(prompt.text),
        usd_in=model.usd_in,
        usd_out=model.usd_out,
        batch_discount=book.batch_discount,
        max_tokens=spec.max_tokens or 0,
    )
    typer.echo(
        f"Items: {est.items:,}. Tokens: about {est.input_tokens:,} in and {est.output_tokens:,} "
        f"out. If every reply used max_tokens: at most ${est.usd_worst:.2f}."
    )
    if todo and not may_spend(est.usd, max_usd):
        return
    if not todo:  # nothing to send, so nothing can be spent: fetch even at --max-usd 0 (rule 4)
        typer.echo("Nothing to send. Fetching the batches that have ended; no model is called.")
    jobs = _fetch_ended(jobs, root)
    pending = list(todo.items())
    for start in range(0, len(pending), batch_items):
        part = pending[start : start + batch_items]
        items = [BatchItem(key=key, user=user_message(p)) for key, p in part]
        job = asyncio.run(submit_batch(ROLE, PROMPT, items, schema=SetsOutput))
        jobs.append({"job_id": job.job_id, "keys": {key: p.passage_id for key, p in part}})
        sets_run.save_job_keys({job["job_id"]: job["keys"] for job in jobs}, root)  # each batch
        typer.echo(f"Sent batch {job.job_id} with {len(items):,} passages. Run again to fetch it.")
    sets_run.save_job_keys({job["job_id"]: job["keys"] for job in jobs}, root)


@app.command("topics")
def topic_list(max_usd: MaxUsd = None) -> None:
    """Draft the topic list from the subject lines with one Opus call (task A2.3). The draft
    is kept by a hash of its input, prompt and model, so a second run pays nothing and only
    writes the files again: config/taxonomy/v1-draft.yaml and the scholars' sheet."""
    with get_engine().connect() as conn:
        lines = topics_run.subject_lines(conn)
    sample = topics.sample_lines(lines)
    user = topics.user_message(sample, len(lines))
    book = model_book()
    spec = book.role(topics.ROLE)
    model = book.claude_model(spec)
    prompt = load_prompt(topics.PROMPT)
    key = content_hash(user, prompt.sha, model.id)
    typer.echo(f"Subject lines: {len(lines):,} records, {len(sample):,} distinct lines sent.")
    draft = topics_run.load_draft(key)
    if draft is None:
        tokens_in = topics_run.tokens_of(prompt.text) + topics_run.tokens_of(user)
        tokens_out = topics_run.OUTPUT_TOKENS
        usd = (tokens_in * model.usd_in + tokens_out * model.usd_out) / 1_000_000
        typer.echo(
            f"Items: 1 call to {model.id}. Tokens: about {tokens_in:,} in and {tokens_out:,} out."
        )
        if not may_spend(usd, max_usd):
            return
        draft = asyncio.run(
            complete_structured(topics.ROLE, topics.PROMPT, user, topics.TopicListOutput)
        ).value
        topics_run.save_draft(key, draft)
    else:
        typer.echo("This draft exists already. Nothing is sent; the files are written again.")
    for problem in topics.problems(draft):
        typer.echo(f"Check: {problem}")
    source = f"{prompt.ref.name}/v{prompt.ref.version} {model.id} {key}"
    typer.echo(f"Topics: {len(draft.topics)}. Wrote {topics_run.write_taxonomy(draft, source)}")
    typer.echo(f"Wrote the scholars' sheet {topics_run.write_sheet(draft)}")
