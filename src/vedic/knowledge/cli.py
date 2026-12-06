"""vedic gen: session A's paid runs. Sets, cards, topics, translations and theme drafts.

Every command follows CLAUDE.md rule 4. It prints its item count, its token estimate and its
cost estimate, then:

- `--max-usd 0` stops there: nothing is sent, fetched or spent;
- an estimate above `--max-usd` is refused;
- with no `--max-usd` it waits for a typed "yes", refuses where nobody can type, and never
  takes an empty input as a yes.

A batch command also prints what the gateway holds against the daily cap until its batches
are fetched (#335). That hold is the gateway's own worst case and lies above the estimate; it
is for reading only, and `--max-usd` is checked on the estimate.

The budget gate checks every command that names `vedic` before it runs (WORKFLOW section 11).
Only the pilots fit a phase budget; a bulk run waits for the lead.

Every call a command makes, and the cost logged when a batch is fetched, carries the
command's tag in the call log: `gen-sets` (or `gen-sets-<experiment>`), `gen-cards-<topics>`,
`gen-translations`, `gen-topics`, and `gen-themes-<request>` for each theme question, whose
ask-log row has the same ID. So `vedic ops spend` names their origin (#271).
"""

from __future__ import annotations

import asyncio
import dataclasses
import sys
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
from sqlalchemy import select

from vedic.core.config import get_settings
from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.db import lib_tables
from vedic.knowledge import cards as card_rules
from vedic.knowledge import cards_run, sets_run, themes_run, topics, topics_run
from vedic.knowledge import translations as tr
from vedic.knowledge.sets import (
    PROMPT,
    ROLE,
    ROLE_NO_THINKING,
    SetsOutput,
    build_sets,
    estimate,
    item_key,
    pilot_order,
    user_message,
)
from vedic.llm import UnknownRole, complete_structured, ledger
from vedic.llm.batch import (
    BatchItem,
    batch_hold_usd,
    fetch_batch,
    parse_results,
    poll_batch,
    submit_batch,
)
from vedic.llm.config import Role, model_book
from vedic.llm.prompts import load_prompt

app = typer.Typer(no_args_is_help=True, add_completion=False)
THEMES_SESSION = "gen-themes"  # the ask log's session for the theme drafts' rows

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


def may_spend(
    estimate_usd: float, max_usd: float | None, *, price: str = "the batch price"
) -> bool:
    """Rule 4. True when the run may go on. False for `--max-usd 0`. Exits on a refusal."""
    typer.echo(f"Cost estimate: ${estimate_usd:.4f} at {price}")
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


def in_batches[T](pending: list[T], size: int) -> list[list[T]]:
    """The batches a run sends, in order: the same for the printed hold and for the submit."""
    return [pending[start : start + size] for start in range(0, len(pending), size)]


def print_hold(holds: list[float]) -> None:
    """What the gateway holds against the daily cap until the batches are fetched (#335): its
    own worst case, one token a character and every reply at max_tokens at the undiscounted
    price, so above the estimate. For reading only: `--max-usd` is checked on the estimate."""
    if len(holds) == 1:
        typer.echo(f"The gateway holds at most ${holds[0]:.2f} until the batch is fetched.")
    elif holds:
        typer.echo(
            f"The gateway holds at most ${sum(holds):.2f} until the {len(holds)} batches are "
            f"fetched, ${max(holds):.2f} for the largest."
        )


def _only_thinking_differs(role: Role, base: Role) -> bool:
    """True when `role` is `base` with thinking off and nothing else changed (#283)."""
    same = {"name", "no_thinking"}
    return role.no_thinking and role.model_dump(exclude=same) == base.model_dump(exclude=same)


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
    no_thinking: Annotated[
        bool,
        typer.Option(
            "--no-thinking",
            help="With --experiment only: send with the role sets_no_thinking, the role sets "
            "with thinking off (#283). The experiment's store records its role, and a run with "
            "the other setting into it is refused.",
        ),
    ] = False,
) -> None:
    """Question-and-answer sets for searched passages, through the batch interface. A passage
    that has its sets, or waits in a batch, is never sent again. Run it again to fetch."""
    # Refusals are plain lines: rich's error box for typer.BadParameter wraps on a narrow terminal.
    try:
        root = sets_run.store_dir(experiment)
    except ValueError as error:
        typer.echo(f"Refused: --experiment: {error}.")
        raise typer.Exit(2) from None
    if no_thinking and not experiment:
        typer.echo("Refused: --no-thinking needs --experiment. Product sets keep the role sets.")
        raise typer.Exit(2)
    role = ROLE_NO_THINKING if no_thinking else ROLE
    made_with = sets_run.recorded_role(root) if experiment else None
    if made_with is not None and made_with != role:
        typer.echo(f"Refused: {root} was made with the role {made_with}, not {role}.")
        raise typer.Exit(2)
    book = model_book()
    try:
        spec = book.role(role)
    except UnknownRole as error:
        typer.echo(f"Refused: {error}. Session D adds it: the role {ROLE} with no_thinking: true.")
        raise typer.Exit(2) from None
    if no_thinking and not _only_thinking_differs(spec, book.role(ROLE)):
        typer.echo(
            f"Refused: the role {role} must be the role {ROLE} with no_thinking: true and "
            "nothing else changed, so that the comparison measures thinking alone."
        )
        raise typer.Exit(2)
    if experiment:
        thinking = f" Thinking off: role {role}." if no_thinking else ""
        typer.echo(f"Experiment {experiment}: kept apart in {root}.{thinking}")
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
    batches = in_batches(list(todo.items()), batch_items)
    print_hold(
        [
            batch_hold_usd(role, PROMPT, [user_message(p) for _, p in part], schema=SetsOutput)
            for part in batches
        ]
    )
    if todo and not may_spend(est.usd, max_usd):
        return
    if not todo:  # nothing to send, so nothing can be spent: fetch even at --max-usd 0 (rule 4)
        typer.echo("Nothing to send. Fetching the batches that have ended; no model is called.")
    with ledger.tagged(f"gen-sets-{experiment}" if experiment else "gen-sets"):
        jobs = _fetch_ended(jobs, root)
        if batches and experiment:
            sets_run.record_role(root, role)
        for part in batches:
            items = [BatchItem(key=key, user=user_message(p)) for key, p in part]
            job = asyncio.run(submit_batch(role, PROMPT, items, schema=SetsOutput))
            jobs.append({"job_id": job.job_id, "keys": {key: p.passage_id for key, p in part}})
            sets_run.save_job_keys({job["job_id"]: job["keys"] for job in jobs}, root)
            typer.echo(f"Sent batch {job.job_id} with {len(items):,} passages. Run again to fetch.")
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
        with ledger.tagged("gen-topics"):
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


def _fetch_cards(
    jobs: list[dict[str, Any]], root: Path, topic_ids: frozenset[str], topics_version: str
) -> list[dict[str, Any]]:
    """Fetch every card job that has ended, check its cards against the run's topic list and
    store them under `root`, each naming that list. A batch is fetched by a run with the
    `--topics` it was sent with. Returns the jobs left."""
    left: list[dict[str, Any]] = []
    for job in jobs:
        polled = asyncio.run(poll_batch(job["job_id"]))
        if polled.status == "submitted":
            left.append(job)
            continue
        parsed = parse_results(asyncio.run(fetch_batch(job["job_id"])), card_rules.CardOutput)
        with get_engine().connect() as conn:
            mantras = {
                m.mantra_id: m for m in cards_run.load_mantras(conn, list(job["keys"].values()))
            }
        rows: list[dict[str, Any]] = []
        done: list[dict[str, Any]] = []
        failed = 0
        for key, mantra_id in job["keys"].items():
            output = parsed.get(key)
            mantra = mantras.get(mantra_id)
            if output is None or mantra is None:
                failed += 1  # not marked done: the next run sends it again
                continue
            rows.append(
                card_rules.card_row(mantra, key, output, topic_ids, topics_version=topics_version)
            )
            done.append({"key": key, "mantra_id": mantra_id, "job_id": job["job_id"]})
        sets_run.append_lines("cards.jsonl", rows, root)
        sets_run.append_lines("done.jsonl", done, root)
        good = sum(1 for row in rows if row["points_ok"] and row["topics_ok"])
        typer.echo(
            f"Job {job['job_id']}: {len(done):,} cards, {failed:,} failed; "
            f"{good:,} pass the quote and topic checks."
        )
    return left


@app.command("cards")
def cards(
    max_usd: MaxUsd = None,
    pilot: Annotated[
        int, typer.Option(help="The first N mantras of the pilot order. 0 means every one.")
    ] = 500,
    scope: Annotated[str, typer.Option(help="full or mini")] = "full",
    topics_version: Annotated[
        str, typer.Option("--topics", help="The topic list in config/taxonomy, such as v1.")
    ] = "v1",
    batch_items: Annotated[int, typer.Option(min=1, help="Mantras per batch.")] = 1000,
) -> None:
    """Study cards for mantras, through the batch interface (task A2.4). A mantra that has its
    card for this prompt, model and topic list, or waits in a batch, is never sent again."""
    try:
        topic_list = cards_run.load_topics(topics_version)
    except FileNotFoundError as error:
        typer.echo(f"Refused: {error}.")
        raise typer.Exit(2) from error
    shared = card_rules.shared_text(card_rules.topic_lines(topic_list))
    shared_sha = content_hash(shared)
    topic_ids = frozenset(tid for tid, _, _ in topic_list)
    book = model_book()
    spec = book.role(card_rules.ROLE)
    model = book.claude_model(spec)
    if model.usd_cache_write is None or model.usd_cache_read is None:
        typer.echo(f"Refused: config/models.yaml gives {model.id} no cache prices.")
        raise typer.Exit(2)
    prompt = load_prompt(card_rules.PROMPT)
    root = cards_run.store_dir()
    with get_engine().connect() as conn:
        try:
            ids = cards_run.pilot_order(cards_run.mantra_ids(conn, scope))
        except ValueError as error:
            raise typer.BadParameter(str(error)) from error
        chosen = ids[:pilot] if pilot else ids
        mantras = cards_run.load_mantras(conn, chosen)
    jobs: list[dict[str, Any]] = [
        {"job_id": j, "keys": k} for j, k in sets_run.pending_job_keys(root).items()
    ]
    waiting = {key for job in jobs for key in job["keys"]}
    done = sets_run.done_keys(root)
    todo = {}
    for mantra in mantras:
        key = card_rules.item_key(mantra, prompt.sha, model.id, shared_sha)
        if key not in done and key not in waiting:
            todo[key] = mantra
    typer.echo(
        f"Mantras: {len(mantras):,} chosen, {len(mantras) - len(todo):,} done or waiting, "
        f"{len(todo):,} to send. Topic list {topics_version}: {len(topic_list)} topics."
    )
    est = card_rules.estimate(
        list(todo.values()),
        fixed_chars=len(prompt.text) + len(shared),
        usd_in=model.usd_in,
        usd_out=model.usd_out,
        usd_cache_write=model.usd_cache_write,
        usd_cache_read=model.usd_cache_read,
        batch_discount=book.batch_discount,
        max_tokens=spec.max_tokens or 0,
    )
    typer.echo(
        f"Items: {est.items:,}. Tokens: about {est.input_tokens:,} in and {est.output_tokens:,} "
        f"out. The estimate takes {card_rules.CACHE_HIT:.0%} of the requests as cache reads; "
        f"with none: ${est.usd_no_cache:.2f}. If every reply used max_tokens: at most "
        f"${est.usd_worst:.2f}."
    )
    batches = in_batches(list(todo.items()), batch_items)
    print_hold(
        [
            batch_hold_usd(
                card_rules.ROLE,
                card_rules.PROMPT,
                [card_rules.user_message(m) for _, m in part],
                schema=card_rules.CardOutput,
                shared=shared,
            )
            for part in batches
        ]
    )
    if todo and not may_spend(est.usd, max_usd):
        return
    if not todo:  # nothing to send, so nothing can be spent: fetch even at --max-usd 0 (rule 4)
        typer.echo("Nothing to send. Fetching the batches that have ended; no model is called.")
    with ledger.tagged(f"gen-cards-{topics_version}"):
        jobs = _fetch_cards(jobs, root, topic_ids, topics_version)
        for part in batches:
            items = [BatchItem(key=key, user=card_rules.user_message(m)) for key, m in part]
            job = asyncio.run(
                submit_batch(
                    card_rules.ROLE,
                    card_rules.PROMPT,
                    items,
                    schema=card_rules.CardOutput,
                    shared=shared,
                )
            )
            jobs.append({"job_id": job.job_id, "keys": {key: m.mantra_id for key, m in part}})
            sets_run.save_job_keys({j["job_id"]: j["keys"] for j in jobs}, root)
            typer.echo(f"Sent batch {job.job_id} with {len(items):,} mantras. Run again to fetch.")
    sets_run.save_job_keys({j["job_id"]: j["keys"] for j in jobs}, root)


def _load_translation_passages(ids: list[str]) -> list[tr.PassageToTranslate]:
    """The given passages, in the order given, in the languages that have targets."""
    p = lib_tables.passages
    found: dict[str, tr.PassageToTranslate] = {}
    with get_engine().connect() as conn:
        for start in range(0, len(ids), 5000):
            part = ids[start : start + 5000]
            for row in conn.execute(
                select(p.c.passage_id, p.c.lang, p.c.text).where(p.c.passage_id.in_(part))
            ):
                found[row.passage_id] = tr.PassageToTranslate(row.passage_id, row.lang, row.text)
    return [found[pid] for pid in ids if pid in found and found[pid].lang in tr.TARGETS]


def _translation_passages(scope: str, pilot: int) -> list[tr.PassageToTranslate]:
    """The searched passages of a scope in the sets' pilot order, the first `pilot` of them."""
    with get_engine().connect() as conn:
        ids = pilot_order(sets_run.searched_ids(conn, scope))
    return _load_translation_passages(ids[:pilot] if pilot else ids)


def _fetch_translations(jobs: list[dict[str, Any]], root: Path) -> list[dict[str, Any]]:
    """Fetch every translation job that has ended and store its copies. Returns the jobs left."""
    left: list[dict[str, Any]] = []
    for job in jobs:
        polled = asyncio.run(poll_batch(job["job_id"]))
        if polled.status == "submitted":
            left.append(job)
            continue
        parsed = parse_results(asyncio.run(fetch_batch(job["job_id"])), tr.TranslationOutput)
        passages = {p.passage_id: p for p in _load_translation_passages(list(job["keys"].values()))}
        rows, done, failed = [], [], 0
        for key, passage_id in job["keys"].items():
            output, passage = parsed.get(key), passages.get(passage_id)
            if output is None or passage is None:
                failed += 1  # not marked done: the next run sends it again
                continue
            rows.append(tr.translation_row(passage, key, output))
            done.append({"key": key, "passage_id": passage_id, "job_id": job["job_id"]})
        sets_run.append_lines("translations.jsonl", rows, root)
        sets_run.append_lines("done.jsonl", done, root)
        complete = sum(1 for row in rows if row["complete"])
        typer.echo(
            f"Job {job['job_id']}: {len(done):,} passages, {failed:,} failed; "
            f"{complete:,} with every language asked for."
        )
    return left


@app.command("translations")
def translations(
    max_usd: MaxUsd = None,
    scope: Annotated[str, typer.Option(help="mini (the sample of E7) or full")] = "mini",
    pilot: Annotated[
        int, typer.Option(help="The first N passages of the pilot order. 0 means every one.")
    ] = 0,
    batch_items: Annotated[int, typer.Option(min=1, help="Passages per batch.")] = 4000,
) -> None:
    """Search-only Hindi and English copies of passages, through the batch interface (task
    A2.7, test E7). Session C owns the prompt. A passage with its copies, or waiting in a
    batch, is never sent again."""
    book = model_book()
    try:
        spec = book.role(tr.ROLE)
    except UnknownRole as error:
        typer.echo(f"Refused: {error}. Session D adds the role (A2.7).")
        raise typer.Exit(2) from error
    model = book.claude_model(spec)
    prompt = load_prompt(tr.PROMPT)
    root = get_settings().work_dir / "knowledge" / "translations"
    try:
        passages = _translation_passages(scope, pilot)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    jobs: list[dict[str, Any]] = [
        {"job_id": j, "keys": k} for j, k in sets_run.pending_job_keys(root).items()
    ]
    waiting = {key for job in jobs for key in job["keys"]}
    done = sets_run.done_keys(root)
    todo = {}
    for passage in passages:
        key = tr.item_key(passage, prompt.sha, model.id)
        if key not in done and key not in waiting:
            todo[key] = passage
    typer.echo(
        f"Passages: {len(passages):,} chosen, {len(passages) - len(todo):,} done or waiting, "
        f"{len(todo):,} to send. Batch jobs waiting: {len(jobs)}."
    )
    est = tr.estimate(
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
    batches = in_batches(list(todo.items()), batch_items)
    print_hold(
        [
            batch_hold_usd(
                tr.ROLE,
                tr.PROMPT,
                [tr.user_message(p) for _, p in part],
                schema=tr.TranslationOutput,
            )
            for part in batches
        ]
    )
    if todo and not may_spend(est.usd, max_usd):
        return
    if not todo:  # nothing to send, so nothing can be spent: fetch even at --max-usd 0 (rule 4)
        typer.echo("Nothing to send. Fetching the batches that have ended; no model is called.")
    with ledger.tagged("gen-translations"):
        jobs = _fetch_translations(jobs, root)
        for part in batches:
            items = [BatchItem(key=key, user=tr.user_message(p)) for key, p in part]
            job = asyncio.run(submit_batch(tr.ROLE, tr.PROMPT, items, schema=tr.TranslationOutput))
            jobs.append({"job_id": job.job_id, "keys": {key: p.passage_id for key, p in part}})
            sets_run.save_job_keys({j["job_id"]: j["keys"] for j in jobs}, root)
            typer.echo(f"Sent batch {job.job_id} with {len(items):,} passages. Run again to fetch.")
    sets_run.save_job_keys({j["job_id"]: j["keys"] for j in jobs}, root)


Scope = Literal["mini", "full"]


def _value(item: Any) -> str | None:
    """An enum's value, or the string itself, or None."""
    return None if item is None else str(getattr(item, "value", item))


async def _answer_theme(
    question: themes_run.ThemeQuestion, key: str, services: Any
) -> themes_run.Answered:
    """One theme question through session C's answer path, as `vedic answer ask` runs it, with
    the page's detailed-answer button (C on #402): the page's shape, the audit row (rule 11)
    under `gen-themes-<key>`, and the cost of its calls under the same tag."""
    from vedic.answer.pipeline import answer_question
    from vedic.api.shown import ShownAnswer
    from vedic.api.stream import client_event
    from vedic.ops import audit

    request_id = themes_run.request_id(key)
    drawn = ShownAnswer()
    last = None
    with ledger.tagged(request_id):
        async for event in answer_question(
            question.question, request_id=request_id, services=services, detailed=True
        ):
            drawn.add(client_event(event, request_id))
            last = event
    body = drawn.body()
    record = last.record if last is not None else None
    usd = ledger.take_spent(request_id)
    if record is None:
        return themes_run.Answered(body=body, decision=None, failed=True, usd=usd)
    audit.record_question(request_id, THEMES_SESSION, (), record, body)
    language, script = drawn.done.get("language"), drawn.done.get("script")
    return themes_run.Answered(
        body=body,
        decision=_value(record.decision),
        route=_value(record.route),
        deep=record.deep_parts is not None,
        approved=record.approved_by is not None,
        failed=last is None or last.kind == "error" or record.error is not None,
        cut=record.deadline_stage is not None or bool(record.calls_ended),
        reply_language=f"{language}-{script}" if language and script else language,
        standalone=record.standalone_question,
        usd=usd,
        facts={
            "deep_parts": record.deep_parts,
            "deep_check": record.deep_check,
            "written": record.sentences_written,
            "shown": record.sentences_shown,
            "calls_ended": dict(record.calls_ended),
            "ms_to_end": record.ms_to_end,
            "usd": round(usd, 4),
        },
    )


def theme_store() -> themes_run.DraftStore:
    """Session D's store by request ID (#402): the audit log and the drafts table."""
    from vedic.ops.approved import add_draft, asked_before, draft_for  # the database: only here

    return themes_run.AuditedDrafts(
        asked_before=asked_before, draft_for=draft_for, add_draft=add_draft
    )


def check_theme_arms(arms: tuple[str, ...]) -> None:
    """Show the search arms the services wired, and refuse before any paid call when the
    passages' dense arm is missing: drafts written on keywords alone would show nowhere (C on
    #402). Another arm left out, such as the sets' questions on the full library (#38), is
    named and allowed, as on the server."""
    from vedic.evals.runner import arms_missing, enabled_arms
    from vedic.search.retriever import DENSE

    typer.echo(f"Search arms wired: {', '.join(arms) or 'none'}")
    missing = arms_missing(enabled_arms(), arms)
    if missing:
        typer.echo(f"Enabled in config/pipeline.yaml and not wired: {', '.join(missing)}")
    if DENSE not in arms:
        typer.echo(f"Refused: the passages' dense arm ({DENSE}) is not wired. Nothing was asked.")
        raise typer.Exit(2)


async def _draft_themes(
    todo: list[tuple[themes_run.ThemeQuestion, str]],
    scope: Scope,
    store: themes_run.DraftStore,
    max_usd: float | None,
) -> list[themes_run.Drafted]:
    from vedic.answer.services import build_services  # the database and Qdrant: only here

    # The service's own settings (C on #402), with one change: D-78's summary off. An approved
    # answer shows no summary, so each draft would pay for one and wait for it inside ms_to_end
    # for nothing (C on #402, after landing 83 turned it on in build_services).
    services = dataclasses.replace(await build_services(scope), summary=None)
    check_theme_arms(tuple(services.arms))

    async def answer(question: themes_run.ThemeQuestion, key: str) -> themes_run.Answered:
        return await _answer_theme(question, key, services)

    def report(result: themes_run.Drafted) -> None:
        typer.echo(themes_run.fact_line(result))

    return await themes_run.run_drafts(
        todo, answer=answer, store=store, max_usd=max_usd, report=report
    )


@app.command("themes")
def themes(
    questions: Annotated[
        Path,
        typer.Option(
            "--questions",
            help="The theme questions: a JSONL file of id, question and language, outside Git.",
        ),
    ],
    max_usd: MaxUsd = None,
    scope: Annotated[Scope, typer.Option(help="mini or full")] = "full",
    first: Annotated[
        int, typer.Option(min=0, help="Ask only the first N not yet asked: the pilot. 0 is all.")
    ] = 0,
) -> None:
    """The deep path's answer to each theme question, kept as a draft for the committee (task
    A3.1, #402). A question asked before on the same basis is skipped (rule 10). Only a
    finished theme answer, answered or partial, in the question's language, is stored; each
    question prints its outcome and its numbers as it is answered."""
    try:
        asked = themes_run.read_questions(questions)
    except (OSError, ValueError) as error:
        typer.echo(f"Refused: {error}")
        raise typer.Exit(2) from error
    store = theme_store()
    todo, skipped = themes_run.pending(asked, themes_run.answer_basis(scope), store)
    typer.echo(f"Theme questions: {len(asked)}, {len(skipped)} asked before, {len(todo)} to ask.")
    if first:
        todo = todo[:first]
        typer.echo(f"The pilot: the first {len(todo)}.")
    if not todo:
        typer.echo("Nothing to ask. No model is called.")
        return
    typer.echo(
        f"Items: {len(todo)} deep answers. Tokens: about "
        f"{len(todo) * themes_run.TOKENS_PER_DEEP_ANSWER:,} in all."
    )
    usd = themes_run.estimate_usd(len(todo))
    if not may_spend(
        usd, max_usd, price=f"a ceiling of ${themes_run.USD_PER_DEEP_ANSWER} a deep answer"
    ):
        return
    results = skipped + asyncio.run(_draft_themes(todo, scope, store, max_usd))
    for line in themes_run.summary(results):
        typer.echo(line)
    if any(result.outcome == "failed" for result in results):
        raise typer.Exit(1)
