"""vedic answer: one question through session C's pipeline, from the terminal. Session C.

    uv run vedic answer ask "Why is Agni called the guest of every house?"
    uv run vedic answer ask "..." --scope full --detailed
    uv run vedic answer ask "..." --attribution off --record

It builds the live services once (session B's search on the scope, session A's library) and
prints the reply as the page shows it: the sentences as they are released, each part's heading
on the deep path, the references, then the decision and the cost of all the question's calls.
With --record it also prints the ask record, which holds the question and IDs, never library
text.

Like the API, it writes the question's audit row (rule 11), with a `cli-` request ID and the
session `cli`, so the numbers page can leave these rows out. It does not wire the committee's
approved answers: a question that has one is written fresh here.

A question costs about two cents on the normal path and about 17 cents on the deep path, which
stays within the gateway's daily cap (CLAUDE.md rule 4). It is never a bulk job.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from typing import Annotated, cast, get_args

import typer

from vedic.answer.pipeline import (
    Attribution,
    Event,
    GapRule,
    Mode,
    SelectorDoubt,
    answer_question,
)

app = typer.Typer(no_args_is_help=True)

SCOPES = ("mini", "full")
REQUEST_PREFIX = "cli-"  # the audit rows of this command, apart from visitors' questions
SESSION_ID = "cli"


def switches(attribution: str, gap_rule: str, selector_doubt: str) -> dict[str, str]:
    """The service's switches for this one question, checked before anything is built. Empty
    keeps session C's default."""
    changes: dict[str, str] = {}
    for name, value, allowed in (
        ("attribution", attribution, get_args(Attribution)),
        ("gap_rule", gap_rule, get_args(GapRule)),
        ("selector_doubt", selector_doubt, get_args(SelectorDoubt)),
    ):
        if not value:
            continue
        if value not in allowed:
            raise typer.BadParameter(f"--{name.replace('_', '-')} must be one of {allowed}")
        changes[name] = value
    return changes


def lines(event: Event) -> list[str]:
    """What the terminal shows for one event, as the page would draw it."""
    if event.kind == "stage" and event.stage is not None and event.stage.status == "done":
        count = "" if event.stage.count is None else f", {event.stage.count}"
        return [f"  . {event.stage.stage} ({event.stage.elapsed_ms} ms{count})"]
    if event.kind == "clarify" and event.clarify is not None:
        return [event.clarify.question, *(f"  - {option}" for option in event.clarify.options)]
    if event.kind == "part" and event.part is not None:
        return ["", f"{event.part.number}. {event.part.question}"]
    if event.kind == "sentence" and event.sentence is not None:
        return [event.sentence.text]
    if event.kind == "list" and event.listed is not None:
        shown = event.listed
        return [
            f"{shown.kind}: {shown.total} names",
            *(f"  {row.name}: {row.count}" for row in shown.rows),
        ]
    if event.kind == "passages":
        out: list[str] = []
        for passage in event.passages:
            out += ["", passage.reference.display, passage.text]
        return out
    if event.kind == "references":
        out = ["", "References:"] if event.references else []
        out += [f"  [{n}] {ref.display}" for n, ref in enumerate(event.references, start=1)]
        if event.related:
            out += ["", "Related:", *(f"  {ref.display}" for ref in event.related)]
        return out
    if event.kind in ("done", "error"):
        out = [""]
        if event.fixed_text:
            out.append(event.fixed_text)
        out.append(f"Decision: {event.decision or event.kind}")
        record = event.record
        if record is not None:
            out.append(
                f"Route {record.route}, language {record.language}, "
                f"{len(record.call_ids)} calls, ${record.cost_usd:.4f}, "
                f"shown {record.sentences_shown} of {record.sentences_written} written"
                + (f", approved by {record.approved_by}" if record.approved_by else "")
                + (f", error {record.error}" if record.error else "")
            )
        return out
    return []


async def _ask(
    question: str,
    *,
    scope: str,
    mode: Mode,
    detailed: bool,
    changes: dict[str, str],
    show_record: bool,
) -> int:
    from vedic.answer.services import build_services  # the database and Qdrant: only here
    from vedic.api.shown import ShownAnswer
    from vedic.api.stream import client_event
    from vedic.llm import ledger
    from vedic.ops import audit

    services = dataclasses.replace(await build_services(scope), **changes)  # type: ignore[arg-type]
    typer.echo(f"Search arms: {', '.join(services.arms) or 'none'}")
    # A cli- request ID, so these rows are told apart from visitors' questions.
    request_id = f"{REQUEST_PREFIX}{uuid.uuid4().hex[:12]}"
    drawn = ShownAnswer()  # the answer as the page would draw it, as the API keeps it
    last: Event | None = None
    with ledger.tagged(request_id):  # every call of this question, B's selector included
        async for event in answer_question(
            question, request_id=request_id, services=services, mode=mode, detailed=detailed
        ):
            drawn.add(client_event(event, request_id))
            for line in lines(event):
                typer.echo(line)
            last = event
    if last is not None and last.record is not None:
        # Every answer writes an audit row (rule 11): to ops.ask_log, or to the question log
        # file when the database cannot take it, as the API does.
        audit.record_question(request_id, SESSION_ID, (), last.record, drawn.body())
        typer.echo(f"All calls, the selector's included: ${ledger.take_spent(request_id):.4f}")
        if show_record:
            typer.echo(last.record.model_dump_json(indent=2))
    return 1 if last is None or last.kind == "error" else 0


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="The question, in quotes.")],
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
    mode: Annotated[
        str, typer.Option(help="normal, approved_only, passages_only or off.")
    ] = "normal",
    detailed: Annotated[
        bool, typer.Option(help="The page's detailed-answer button: the deep path.")
    ] = False,
    attribution: Annotated[
        str, typer.Option(help="off, check or name_and_check. Empty: C's default.")
    ] = "",
    gap_rule: Annotated[
        str,
        typer.Option(help="any, missing_only or missing_only_normal. Empty: C's default."),
    ] = "",
    selector_doubt: Annotated[str, typer.Option(help="decline or write. Empty: C's default.")] = "",
    record: Annotated[bool, typer.Option(help="Print the ask record too.")] = False,
) -> None:
    """Ask one question, live. About two cents; the deep path about 17 cents. Writes its audit
    row with a cli- request ID. The committee's approved answers are not wired: a question that
    has one is written fresh here."""
    if scope not in SCOPES:
        raise typer.BadParameter(f"--scope must be one of {SCOPES}")
    if mode not in get_args(Mode):
        raise typer.BadParameter(f"--mode must be one of {get_args(Mode)}")
    changes = switches(attribution, gap_rule, selector_doubt)
    code = asyncio.run(
        _ask(
            question,
            scope=scope,
            mode=cast(Mode, mode),
            detailed=detailed,
            changes=changes,
            show_record=record,
        )
    )
    raise typer.Exit(code)
