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
    asks_harm: bool = False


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


async def route_all(
    questions: Sequence[tuple[str, str]],
    understand: Understand,
    *,
    tag: str,
    max_chars: int | None = None,
) -> list[RouteRow]:
    """(qid, question) in order. Every call carries `<tag>-<qid>` in the call log. A question
    longer than `max_chars`, the API's cap, is refused there and gets no call."""
    rows: list[RouteRow] = []
    for qid, question in questions:
        if max_chars is not None and len(question) > max_chars:
            rows.append(RouteRow(qid=qid, route=REFUSED_BY_API))
            continue
        with ledger.tagged(f"{tag}-{qid}"):
            try:
                understood = await understand(question)
            except CallEnded as ended:
                rows.append(
                    RouteRow(qid=qid, route=None, ended=f"understand.{type(ended).__name__}")
                )
                continue
            except GatewayError as error:
                rows.append(RouteRow(qid=qid, route=None, error=type(error).__name__))
                continue
        reply = understood.reply
        rows.append(
            RouteRow(
                qid=qid,
                route=_route_name(understood.understanding.route),
                thinking_tokens=reply.usage.thinking_tokens if reply is not None else None,
                output_tokens=reply.usage.output_tokens if reply is not None else None,
                cost_usd=reply.cost_usd if reply is not None else 0.0,
                contact_in_fields=holds_contact(understood.understanding),
                asks_harm=getattr(understood, "asks_harm", False) is True,
            )
        )
    return rows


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
        "usd": round(sum(row.cost_usd for row in rows), 6),
    }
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
