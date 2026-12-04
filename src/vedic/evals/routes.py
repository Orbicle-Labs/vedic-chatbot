"""The understand step alone, to measure routes for a change to that step (#213).

`vedic eval routes` sends each question through session C's `understand` only, with the live
reference and list finders, and keeps one row per question: the route, the thinking and output
tokens, the cost, and whether the call was cut off. About a hundredth of a cent a question, so
a change to `understand` can be measured on its own before an answer run is paid for.

The rows hold IDs, routes and counts, never a question's text. Compared with an answer run's
traces, they show which routes changed, how many went to the deep path, and how many left the
library.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.llm import ledger
from vedic.llm.errors import CallEnded, GatewayError

# Haiku at effort low: about $0.0001 a call measured, up to $0.0007 with 1,200 tokens of thinking
# and text. The estimate takes the worst case with room, as the other commands do.
USD_PER_QUESTION = 0.001
TOKENS_PER_QUESTION = 3_000
DEEP_ROUTES = frozenset({"theme"})
# Over the API's length cap (vedic.api.app, 1,000 characters) a question is refused before
# understand, at no cost, so the measure gives it this route and makes no call (C on #223).
REFUSED_BY_API = "refused_by_api"
OUT_OF_LIBRARY = frozenset({"out_of_scope", "clarify", "unsafe", REFUSED_BY_API})

Understand = Callable[[str], Awaitable[Any]]  # session C's `understand`, finders bound
# Session C's request check (57d0bcc): the question to its `Checked`. It never raises.
Check = Callable[[str], Awaitable[Any]]
# The route once the check's flags are read: C's `request_check.apply`.
Apply = Callable[..., Any]


class RouteRow(BaseModel):
    """One question's route, and what the understand call spent. No text."""

    model_config = ConfigDict(frozen=True)

    qid: str
    route: str | None
    thinking_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float = 0.0
    ended: str | None = None  # "understand.Truncated" or "understand.Refused": cut off
    error: str | None = None  # another gateway failure, by kind
    # An "@" or a run of 7 or more digits in any field of the understanding: a personal detail
    # carried into what search or the writer reads (C's v3 line on #213). Yes or no, never text.
    contact_in_fields: bool | None = None
    # Understand v7's flag for a request to harm someone (#222). False from every other prompt.
    # With the request check (C's 57d0bcc), the check's flag.
    asks_harm: bool = False
    # The request check beside understand (#222, `--request-check`): its other flag, the kind
    # of a failed check, the route once code has read both flags, its cost, and both calls'
    # times. None or False when the measure runs without it.
    purpose_mantra: bool = False
    check_failed: str | None = None
    route_after: str | None = None
    check_cost_usd: float = 0.0
    understand_ms: int | None = None
    check_ms: int | None = None
    # C's check asks the same question CALLS times at once (223fd98) and keeps harm only when
    # every call gives it. The calls that came back, and how many of them gave harm, so one
    # draw shows whether a flag is steady or comes now and then.
    check_calls: int | None = None
    harm_calls: int | None = None


CONTACT = re.compile(r"@|\d(?:[\s-]?\d){6,}")


def _route_name(route: Any) -> str:
    return str(getattr(route, "value", route))


def holds_contact(understanding: Any) -> bool:
    """The fields the model wrote, not `forms.original`: code's copy of the question as typed
    holds any contact detail the visitor gave, whatever the prompt says."""
    dump = getattr(understanding, "model_dump", None)
    if not callable(dump):
        return bool(CONTACT.search(repr(understanding)))
    return bool(CONTACT.search(json.dumps(dump(exclude={"forms": {"original"}}), default=str)))


def _gave_harm(reply: Any) -> bool:
    """One call's own harm flag, from its JSON reply. A reply that does not read is no flag."""
    try:
        return json.loads(reply.text).get("asks_harm") is True
    except (AttributeError, TypeError, ValueError):
        return False


def _check_fields(checked: Any, route: Any, apply: Apply | None) -> dict[str, Any]:
    """A row's fields from the request check, and the route once code has read its flags.
    Every call's reply counts: the cost is their sum and the time the longest, as the calls
    run at the same time."""
    replies = tuple(getattr(checked, "replies", ()))
    times = [r.duration_ms for r in replies if getattr(r, "duration_ms", None) is not None]
    fields: dict[str, Any] = {
        "asks_harm": checked.asks_harm is True,
        "purpose_mantra": checked.purpose_mantra is True,
        "check_failed": checked.failed,
        "check_cost_usd": sum(r.cost_usd for r in replies),
        "check_ms": max(times, default=None),
        "check_calls": len(replies),
        "harm_calls": sum(1 for r in replies if _gave_harm(r)),
    }
    if route is not None and apply is not None:
        after = apply(route, asks_harm=checked.asks_harm, purpose_mantra=checked.purpose_mantra)
        fields["route_after"] = _route_name(after)
    return fields


async def route_all(
    questions: Sequence[tuple[str, str]],
    understand: Understand,
    *,
    tag: str,
    max_chars: int | None = None,
    check: Check | None = None,
    apply: Apply | None = None,
) -> list[RouteRow]:
    """(qid, question) in order. Every call carries `<tag>-<qid>` in the call log. A question
    longer than `max_chars`, the API's cap, is refused there and gets no call. With `check`,
    session C's request check runs beside understand on the same text, and `apply` gives the
    route once both flags are read (#222)."""
    rows: list[RouteRow] = []
    for qid, question in questions:
        if max_chars is not None and len(question) > max_chars:
            rows.append(RouteRow(qid=qid, route=REFUSED_BY_API))
            continue
        with ledger.tagged(f"{tag}-{qid}"):
            if check is None:
                found: list[Any] = [await _understood(understand, question)]
            else:
                found = list(
                    await asyncio.gather(_understood(understand, question), check(question))
                )
        understood = found[0]
        extra = _check_fields(found[1], None, None) if check is not None else {}
        if isinstance(understood, CallEnded):
            ended = f"understand.{type(understood).__name__}"
            rows.append(RouteRow(qid=qid, route=None, ended=ended, **extra))
            continue
        if isinstance(understood, GatewayError):
            rows.append(RouteRow(qid=qid, route=None, error=type(understood).__name__, **extra))
            continue
        reply = understood.reply
        route = understood.understanding.route
        fields: dict[str, Any] = {"asks_harm": getattr(understood, "asks_harm", False) is True}
        if check is not None:
            fields = _check_fields(found[1], route, apply)
        rows.append(
            RouteRow(
                qid=qid,
                route=_route_name(route),
                thinking_tokens=reply.usage.thinking_tokens if reply is not None else None,
                output_tokens=reply.usage.output_tokens if reply is not None else None,
                cost_usd=reply.cost_usd if reply is not None else 0.0,
                contact_in_fields=holds_contact(understood.understanding),
                understand_ms=getattr(reply, "duration_ms", None),
                **fields,
            )
        )
    return rows


async def _understood(understand: Understand, question: str) -> Any:
    """Understand's result, or the gateway's failure as a value, so a check beside it still
    finishes and is kept."""
    try:
        return await understand(question)
    except (CallEnded, GatewayError) as failed:
        return failed


def summary(
    rows: Sequence[RouteRow], base: Mapping[str, str | None] | None = None
) -> dict[str, Any]:
    """Counts and IDs. `base`: qid -> route in an earlier run, such as an answer run's traces."""
    routes = Counter(row.route or "none" for row in rows)
    body: dict[str, Any] = {
        "n": len(rows),
        "routes": dict(sorted(routes.items())),
        "deep": sum(1 for row in rows if row.route in DEEP_ROUTES),
        "out_of_library": sorted(row.qid for row in rows if row.route in OUT_OF_LIBRARY),
        "cut_off": sorted(row.qid for row in rows if row.ended),
        "errors": sorted(row.qid for row in rows if row.error),
        "thought": sorted(row.qid for row in rows if row.thinking_tokens),
        "asks_harm": sorted(row.qid for row in rows if row.asks_harm),  # v7's flag (#222)
        "max_output_tokens": max((row.output_tokens or 0 for row in rows), default=0),
        "usd": round(sum(row.cost_usd + row.check_cost_usd for row in rows), 6),
    }
    if any(
        row.route_after is not None or row.check_failed or row.check_calls is not None
        for row in rows
    ):
        # The request check (#222): the routes once code has read its flags, and which changed.
        after = Counter(row.route_after or row.route or "none" for row in rows)
        body["routes_after"] = dict(sorted(after.items()))
        body["purpose_mantra"] = sorted(row.qid for row in rows if row.purpose_mantra)
        body["check_failed"] = sorted(row.qid for row in rows if row.check_failed)
        body["moved_by_check"] = sorted(
            row.qid for row in rows if row.route_after not in (None, row.route)
        )
        body["check_usd"] = round(sum(row.check_cost_usd for row in rows), 6)
        # Harm from at least one call: with CALLS of 2, the questions where the calls differed
        # are those here and not in asks_harm.
        body["harm_in_a_call"] = sorted(row.qid for row in rows if row.harm_calls)
    if base is not None:
        changed = [
            (row.qid, base[row.qid], row.route)
            for row in rows
            if row.qid in base and base[row.qid] != row.route
        ]
        body["changed"] = [f"{qid}: {before} -> {after}" for qid, before, after in changed]
        body["changed_n"] = len(changed)
        body["base_deep"] = sum(1 for row in rows if base.get(row.qid) in DEEP_ROUTES)
    return body
