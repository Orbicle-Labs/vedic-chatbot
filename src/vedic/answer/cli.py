"""``vedic ask``: answer one question in the terminal, streaming as the page would."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Annotated

import typer

from vedic.contracts import (
    DoneEvent,
    ErrorEvent,
    MantrasEvent,
    PointDeltaEvent,
    PointEvent,
    RelatedEvent,
    StageEvent,
)
from vedic.core.config import get_settings
from vedic.llm import JsonlCallLog

from .pipeline import AnswerRun
from .services import build_services


def ask(
    question: Annotated[str, typer.Argument(help="The question, in quotes.")],
    keyword_only: Annotated[
        bool, typer.Option(help="No vectors: for a library that is not embedded yet.")
    ] = False,
    trace: Annotated[bool, typer.Option(help="Print what each stage did, at the end.")] = False,
    log: Annotated[str, typer.Option(help="Where to log model calls: db or file.")] = "db",
) -> None:
    """Answer one question. Costs a few cents; every call is logged."""
    call_log = (
        JsonlCallLog(get_settings().work_dir / "logs" / "llm_calls.jsonl")
        if log == "file"
        else None
    )
    services = build_services(call_log=call_log, use_vectors=not keyword_only)
    run = AnswerRun(question, history=[], services=services, request_id=uuid.uuid4().hex)

    async def go() -> None:
        async for event in run.events():
            if isinstance(event, StageEvent):
                typer.secho(f"  … {event.stage} {event.status}", dim=True)
            elif isinstance(event, MantrasEvent):
                if event.note:
                    typer.secho(event.note, bold=True)
                for card in event.mantras:
                    typer.echo(f"  ◦ {card.reference.display}  {card.devata or ''}")
            elif isinstance(event, PointDeltaEvent):
                pass
            elif isinstance(event, PointEvent):
                typer.secho(f"\n{event.index + 1}. {event.point.claim}", bold=True)
                for quote in event.point.quotes:
                    typer.echo(f"   — {quote.commentator}, {quote.reference.display}")
                    typer.secho(f"     “{quote.text}”", dim=True)
            elif isinstance(event, RelatedEvent):
                typer.echo("\nRelated: " + ", ".join(r.display for r in event.references))
            elif isinstance(event, DoneEvent):
                if event.message:
                    typer.echo(f"\n{event.message}")
                typer.secho(f"\n[{event.decision.value}]", dim=True)
            elif isinstance(event, ErrorEvent):
                typer.secho(f"\n{event.message}", fg="red")

    asyncio.run(go())
    if trace:
        from vedic.ops.asklog import answer_json

        report = {
            **answer_json(run.trace),
            "timings_ms": run.trace.timings_ms,
            "error": run.trace.error,
        }
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2))
