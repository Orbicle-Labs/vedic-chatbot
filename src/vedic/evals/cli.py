"""vedic eval: test runs (task D1.4). Session D.

    uv run vedic eval run --set smoke --max-usd 1
    uv run vedic eval run --set smoke --invented --max-usd 0
    uv run vedic eval compare --base <run> --new <run> --max-usd 0

Every command here names its ceiling with --max-usd (CLAUDE.md rule 4). It prints the item
count, a token estimate and a cost estimate first, and refuses to start when the estimate is
above the ceiling. With --max-usd 0 it prints the estimate and stops, unless nothing it does can
spend: `compare` reads files, an invented run calls no model, and a run in replay mode answers
from recordings. Without --max-usd it waits for a typed "yes", never takes an empty line as one,
and refuses where nobody can type. A paid run watches the call log and stops after the question
that takes its spend past the ceiling. The gateway's daily cap still holds.

Only session D appends to evals/history.csv: `--history`, for the nightly and gate runs. Every
other session puts its numbers in the laptop's pull request.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from vedic.api.demo import invented_pipeline
from vedic.core.config import CONFIG_DIR
from vedic.evals import runner
from vedic.evals.regression import MAPPED_FILE, SMOKE_FILE, RegressionQuestion, load_questions
from vedic.evals.score import Ranked
from vedic.llm import ledger, recording
from vedic.ops.audit import versions

app = typer.Typer(no_args_is_help=True)

SETS = {"smoke": SMOKE_FILE, "regression360": MAPPED_FILE}
PIPELINE_CONFIG = CONFIG_DIR / "pipeline.yaml"
# Ceilings per question until the first smoke run on the mini library measures them (D1.8).
# CLAUDE.md puts one question through the pipeline at about two cents.
USD_PER_QUESTION = 0.03
TOKENS_PER_QUESTION = 30_000

MaxUsd = Annotated[
    float | None,
    typer.Option(
        "--max-usd",
        min=0.0,
        help="The ceiling in US dollars. 0 prints the estimate only. Required by the gate.",
    ),
]


def set_path(name: str) -> Path:
    path = SETS.get(name) or Path(name)
    if not path.is_file():
        raise typer.BadParameter(f"no question set {name!r}: smoke, regression360 or a file")
    return path


def _can_type() -> bool:
    return sys.stdin.isatty()


def approve(estimate_usd: float, max_usd: float | None, *, cannot_spend: bool) -> None:
    """Return when the command may start. Otherwise end it with a message."""
    if max_usd is None:
        if not _can_type():
            typer.echo('No --max-usd, and nobody can type "yes" here: not started.')
            raise typer.Exit(2)
        answer = typer.prompt('Type "yes" to start', default="", show_default=False)
        if answer.strip().lower() != "yes":
            typer.echo("Not started.")
            raise typer.Exit(1)
        return
    if max_usd == 0 and not cannot_spend:
        typer.echo("--max-usd 0: the estimate only. Nothing was started.")
        raise typer.Exit(0)
    if estimate_usd > max_usd:
        typer.echo(f"The estimate ${estimate_usd:.2f} is above --max-usd {max_usd:g}: not started.")
        raise typer.Exit(2)


def _estimate(n: int, tokens: int, usd: float, how: str, unit: str = "questions") -> None:
    typer.echo(f"Items: {n} {unit}    Tokens (estimate): {tokens:,}")
    typer.echo(f"Cost (estimate): ${usd:.2f}")
    typer.echo(f"How: {how}")


def spent_since(start: datetime) -> float:
    """Every model call in the call log since `start`, this run's and any other tab's, so the
    ceiling can only stop a run early, never late."""
    records, _ = ledger.read()
    return sum(r.cost_usd for r in records if datetime.fromisoformat(r.ts) >= start)


def _lookup(invented: bool) -> Callable[[Sequence[str]], Mapping[str, Ranked]]:
    if invented:  # invented passages are in no library
        return lambda ids: {}
    return runner.library_lookup


def _found(traces: Sequence[runner.Trace], invented: bool, folder: Path) -> Mapping[str, Ranked]:
    try:
        return runner.resolve(traces, _lookup(invented))
    except Exception as error:  # the traces are kept; the scores need session A's tables
        typer.echo(
            f"The library lookup failed ({type(error).__name__}). The traces are in {folder}."
        )
        raise typer.Exit(1) from error


def _show(row: Mapping[str, Any]) -> None:
    names = (
        "n_questions",
        *runner.SEARCH_MEASURES,
        "wrong_references",
        "inexact_quotes",
        "supported_sentences",
        "p50_first_sentence_s",
        "p95_first_sentence_s",
        "usd_per_question",
        "errors",
    )
    for name in names:
        value = row.get(name)
        typer.echo(f"  {name:<22} {'-' if value is None else value}")


@app.command()
def run(
    set_name: Annotated[
        str, typer.Option("--set", help="smoke, regression360, or the path of a .jsonl set.")
    ],
    max_usd: MaxUsd = None,
    pipeline: Annotated[Path, typer.Option(help="The pipeline settings.")] = PIPELINE_CONFIG,
    invented: Annotated[
        bool, typer.Option(help="The invented pipeline: no model call, no library.")
    ] = False,
    limit: Annotated[int, typer.Option(min=0, help="Only the first N questions. 0: all.")] = 0,
    run_id: Annotated[str, typer.Option(help="Name the run. A date and the set if left out.")] = "",
    history: Annotated[
        bool, typer.Option(help="Append the row to evals/history.csv. Session D only.")
    ] = False,
    library: Annotated[str, typer.Option(help="The library fingerprint, for the row.")] = "unknown",
    notes: Annotated[str, typer.Option(help="A note for the row. Numbers and IDs only.")] = "",
) -> None:
    """Run a question set through the pipeline: a trace per question and the measures."""
    if history and invented:
        raise typer.BadParameter("an invented run never goes into evals/history.csv")
    path = set_path(set_name)
    questions: list[RegressionQuestion] = load_questions(path)
    if limit:
        questions = questions[:limit]
    mode = recording.current_mode()
    cannot_spend = invented or mode == "replay"
    estimate = 0.0 if cannot_spend else len(questions) * USD_PER_QUESTION
    tokens = 0 if cannot_spend else len(questions) * TOKENS_PER_QUESTION
    how = "invented pipeline, no model call" if invented else f"session C's pipeline, mode {mode}"
    _estimate(len(questions), tokens, estimate, how)
    approve(estimate, max_usd, cannot_spend=cannot_spend)

    if invented:
        answer: runner.AnswerFn = invented_pipeline
    else:
        try:
            answer = runner.live_answer(pipeline)
        except runner.NotReady as error:
            typer.echo(f"Not started: {error}.")
            raise typer.Exit(2) from error

    name = run_id or runner.new_run_id(set_name)
    folder = runner.runs_dir() / name
    version = versions()
    started = ledger.now_utc()
    info = runner.RunInfo(
        run_id=name,
        question_set=set_name,
        set_path=str(path.resolve()),
        pipeline="invented" if invented else str(pipeline),
        invented=invented,
        mode=mode,
        started=started.isoformat(),
        git=version["git"],
        config_sha=version["config_sha"],
        n_questions=len(questions),
    )
    runner.write_info(info, folder)
    ceiling = max_usd if max_usd else estimate

    def over_ceiling() -> bool:
        return not cannot_spend and spent_since(started) > ceiling

    traces = asyncio.run(
        runner.run_set(questions, answer, run_id=name, folder=folder, should_stop=over_ceiling)
    )
    stopped = len(traces) < len(questions)
    note = f"stopped at the ceiling after {len(traces)} of {len(questions)}" if stopped else ""
    found = _found(traces, invented, folder)
    row = runner.summarize(
        questions,
        traces,
        found,
        run_id=name,
        set_name=set_name,
        library=library,
        notes="; ".join(part for part in (notes, note) if part),
    )
    split = runner.breakdown(questions, traces, found)
    runner.write_summary(row, split, folder)
    typer.echo(f"Run {name}: {len(traces)} traces in {folder}")
    if stopped:
        typer.echo(f"Stopped: the spend passed the ceiling ${ceiling:.2f}.")
    _show(row)
    if history:
        runner.append_history(row)
        typer.echo(f"Row added to {runner.HISTORY}")


@app.command()
def compare(
    base: Annotated[str, typer.Option(help="The base run's ID.")],
    new: Annotated[str, typer.Option(help="The new run's ID.")],
    max_usd: MaxUsd = None,
) -> None:
    """Compare two runs of the same set, question by question. Costs nothing."""
    old_info, new_info = runner.load_info(base), runner.load_info(new)
    if Path(old_info.set_path).name != Path(new_info.set_path).name:
        raise typer.BadParameter("the two runs answered different question sets")
    questions = load_questions(Path(new_info.set_path))
    _estimate(len(questions), 0, 0.0, "reads two runs' traces, no model call")
    approve(0.0, max_usd, cannot_spend=True)
    old, now = runner.load_traces(base), runner.load_traces(new)
    invented = old_info.invented or new_info.invented
    found = _found([*old, *now], invented, runner.runs_dir() / new)
    rows = runner.compare_runs(questions, old, now, found)
    typer.echo(f"Base {base}  ->  new {new}")
    typer.echo(f"  {'measure':<20} {'n':>4} {'base':>7} {'new':>7} {'wins':>5} {'loses':>5}  p")
    for c in rows:
        b = "-" if c.base_share is None else f"{c.base_share:.3f}"
        w = "-" if c.new_share is None else f"{c.new_share:.3f}"
        verdict = "real" if c.real else "noise"
        typer.echo(
            f"  {c.measure:<20} {c.n:>4} {b:>7} {w:>7} {c.new_wins:>5} {c.new_loses:>5}"
            f"  {c.p_value:.4f} {verdict}"
        )
