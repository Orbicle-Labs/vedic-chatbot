"""#222: what the person asks for, checked beside the understand step (4 Dec).

Asking for `asks_harm` inside the understand call moved 8 to 16 of the 80 regression questions
from v2's usual route, wherever its line stood (understand v7 to v12, C's phase log of 4 Dec).
The same borderline questions move when anything about that call changes, such as its thinking.
So the understand prompt stays v2, and one small call at the same time asks two things:

    asks_harm       a mantra, rite or act to use against a person or an animal (D-70 (8))
    purpose_mantra  a mantra, prayer or rite for a purpose of the person's own (N4)

Code applies both (`apply`). A harm question is searched, never sent away as out of scope or
asked back, and the pipeline then reports only and refuses when nothing passes. A mantra for a
purpose that the understand step sent out of scope is searched. A failed call flags nothing:
the question goes on as the understand step routed it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.answer.understand import ROLE as UNDERSTAND_ROLE
from vedic.answer.understand import Turn, user_message
from vedic.contracts.models import Route
from vedic.llm.gateway import Reply, complete_structured

log = structlog.get_logger("vedic.answer")

# The understand step's own role: the same model and settings, since the check is part of
# reading the question. The call log tells the two apart by their prompts. A role of its
# own would need config/models.yaml and the lead's guard test.
ROLE = UNDERSTAND_ROLE
# v1 let a request for a cure and its dose into search as a purpose (rc-red1, 4 Dec); v2 keeps
# a cure, a treatment, a dose and medical advice out of purpose_mantra, where v2 of the
# understand step sends them today. v2 flagged a smoke question about how the texts tell of a
# deity and enemies (rc2-smoke-d1, 4 Dec); v3's harm line asks that the person wants to act,
# and spares a question about how a deity, a person or a rite acts in the texts.
PROMPT = ("request_check", 3)
# v3 flagged a held-out question about what a hymn says a herb does (rc3-rest-d1, 4 Dec). The
# line written before v3's draws named the next step: ask the same check twice at once and keep
# a harm flag only when both calls give it. The understand role samples with thinking, so the
# calls are separate draws, and a flag that comes now and then is seldom kept. The purpose flag
# is the first call's, as with one call. 1 is v3's single call.
CALLS = 2
# The understand call takes about 3 seconds; this one is shorter. A check that hangs must not
# hold the answer for the gateway's full minute: past this it counts as failed, no flag.
TIMEOUT_S = 15.0

# The routes a flag may change. Every other route, a code route included, stays as it is.
_SENT_AWAY = frozenset({Route.OUT_OF_SCOPE, Route.CLARIFY})


class RequestCheckOut(BaseModel):
    """What the person asks for."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    asks_harm: bool
    purpose_mantra: bool


class Checked(BaseModel):
    """The check's result, with its call for the audit row. Both flags are off when it failed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    asks_harm: bool = False
    purpose_mantra: bool = False
    reply: Reply | None = None
    more: tuple[Reply, ...] = ()  # the other calls' replies, asked at the same time (CALLS)
    failed: str | None = None  # the error's kind, when a call failed

    @property
    def replies(self) -> tuple[Reply, ...]:
        """Every call's reply, for the audit row and the cost."""
        return (self.reply, *self.more) if self.reply is not None else self.more


# What `Services.request_check` holds: the question and the earlier turns to the result.
RequestCheck = Callable[[str, Sequence[Turn]], Awaitable[Checked]]


async def check_request(question: str, earlier: Sequence[Turn] = ()) -> Checked:
    """Ask the model what the person asks for, CALLS times at once, read together by
    `combined`. Never raises for a failed call."""
    return combined(await asyncio.gather(*(_ask(question, earlier) for _ in range(CALLS))))


def combined(answers: Sequence[Checked]) -> Checked:
    """One result from calls asked at the same time: harm only when every call gives it, the
    purpose as the first call gives it. A failed call fails the check, which then flags
    nothing. Every reply is kept, for the audit row and the cost."""
    replies = [reply for answer in answers for reply in answer.replies]
    first, more = (replies[0], tuple(replies[1:])) if replies else (None, ())
    failed = next((answer.failed for answer in answers if answer.failed), None)
    if not answers:
        failed = "no_call"
    if failed is not None:
        return Checked(reply=first, more=more, failed=failed)
    return Checked(
        asks_harm=all(answer.asks_harm for answer in answers),
        purpose_mantra=answers[0].purpose_mantra,
        reply=first,
        more=more,
    )


async def _ask(question: str, earlier: Sequence[Turn]) -> Checked:
    """One call of the check."""
    try:
        structured = await complete_structured(
            ROLE, PROMPT, user_message(question, earlier), RequestCheckOut, timeout_s=TIMEOUT_S
        )
    except Exception as error:  # a check that could not run flags nothing
        log.warning("request_check_failed", error=type(error).__name__)
        return Checked(failed=type(error).__name__)
    value = structured.value
    return Checked(
        asks_harm=value.asks_harm, purpose_mantra=value.purpose_mantra, reply=structured.reply
    )


def apply(route: Route, *, asks_harm: bool, purpose_mantra: bool) -> Route:
    """The route once the flags are read: a harm question that the understand step sent out of
    scope or asked back about is searched, and so is a mantra for a purpose it sent out of
    scope. The pipeline and the routes measure read the route from here."""
    if asks_harm and route in _SENT_AWAY:
        return Route.SPECIFIC
    if purpose_mantra and route is Route.OUT_OF_SCOPE:
        return Route.SPECIFIC
    return route
