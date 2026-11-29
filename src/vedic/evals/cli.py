"""``vedic eval``: exact resolvers, search recall and answer runs.

Every paid run prints its estimate first and waits for a yes when it is above the approval
threshold in ``config/app.yaml``. Model replies are cached in ``vedic-local/work/cache``, so
a rerun pays only for what changed.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, cast

import typer

from vedic.answer.pipeline import Services
from vedic.core.config import app_config, get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False)

# Rough per-question costs, replaced by measured ones after the first run (docs/PLAN.md).
USD_PER_ANSWER = 0.07
USD_PER_JUDGE = 0.02
USD_PER_PLAN = 0.0003


def _confirm(estimate_usd: float, what: str, yes: bool) -> None:
    typer.echo(f"{what}: about ${estimate_usd:.2f}.")
    if estimate_usd > app_config().spend.approval_above_usd and not yes:
        typer.confirm("Go ahead?", abort=True)


def _services(use_vectors: bool) -> Services:
    from vedic.answer.services import build_services
    from vedic.llm import ResponseCache, build_gateway

    services = build_services(use_vectors=use_vectors)
    cache = ResponseCache(get_settings().work_dir / "cache" / "llm")
    services.gateway = build_gateway(cache=cache)
    return services


def _models(services: Services) -> dict[str, str]:
    return {role: spec.model for role, spec in services.gateway.config.roles.items()}


@app.command()
def exact() -> None:
    """exact-v0: references, pasted text and lists, generated from the library. No cost."""
    from vedic.search.cli import index_root
    from vedic.search.indexes import load_indexes

    from .exact import run_exact

    result = run_exact(load_indexes(index_root()), progress=typer.echo)
    typer.echo(json.dumps(result, indent=2))


@app.command()
def search(
    question_set: Annotated[str, typer.Option("--set")] = "regression360",
    setup: Annotated[str, typer.Option(help="keyword, fused or fused-plan")] = "fused-plan",
    limit: Annotated[int, typer.Option(help="Only the first N questions.")] = 0,
    yes: Annotated[bool, typer.Option("--yes")] = False,
) -> None:
    """Mantra recall at 1, 5, 10 and 30, by question group."""
    from .history import append_history
    from .search_eval import Setup, recall_table, run_search_eval
    from .sets import load_set

    if setup not in ("keyword", "fused", "fused-plan"):
        raise typer.BadParameter("setup must be keyword, fused or fused-plan")
    questions = load_set(question_set)
    questions = questions[:limit] if limit else questions
    if setup == "fused-plan":
        _confirm(len(questions) * USD_PER_PLAN, f"{len(questions)} plan calls", yes)
    services = _services(use_vectors=setup != "keyword")
    outcomes = asyncio.run(run_search_eval(questions, services, cast(Setup, setup)))
    table = recall_table(outcomes)
    typer.echo(json.dumps(table, indent=2))
    append_history(
        run_id=f"search-{uuid.uuid4().hex[:8]}",
        kind=f"search:{setup}",
        question_set=question_set,
        n=len(outcomes),
        models=_models(services),
        metrics=table,
    )


@app.command()
def run(
    question_set: Annotated[str, typer.Option("--set")] = "human-v0",
    part: Annotated[str, typer.Option(help="dev, dev60, heldout or all")] = "dev",
    limit: Annotated[int, typer.Option(help="Only the first N questions.")] = 0,
    use_judge: Annotated[bool, typer.Option("--judge/--no-judge")] = True,
    yes: Annotated[bool, typer.Option("--yes")] = False,
) -> None:
    """Answer every question, grade it, and write traces to vedic-local/reports."""
    from .answer_eval import run_answers, summarise, write_traces
    from .history import append_history
    from .sets import load_set, select_part

    questions = select_part(load_set(question_set), part)
    questions = questions[:limit] if limit else questions
    per_question = USD_PER_ANSWER + (USD_PER_JUDGE if use_judge else 0)
    _confirm(len(questions) * per_question, f"{len(questions)} questions", yes)
    services = _services(use_vectors=True)
    outcomes = asyncio.run(
        run_answers(
            questions,
            services,
            use_judge=use_judge,
            progress=lambda done, total: typer.echo(f"{done} / {total}"),
        )
    )
    run_id = f"answers-{datetime.now(UTC):%Y%m%d-%H%M}-{uuid.uuid4().hex[:4]}"
    path = write_traces(outcomes, get_settings().reports_dir / run_id)
    summary = summarise(outcomes)
    typer.echo(json.dumps(summary, indent=2))
    typer.echo(f"Traces: {path}")
    append_history(
        run_id=run_id,
        kind="answers",
        question_set=f"{question_set}:{part}",
        n=len(outcomes),
        models=_models(services),
        metrics=summary,
    )
