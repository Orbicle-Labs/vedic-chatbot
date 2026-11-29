"""Approved answers (task C2.3): an answer the review committee approved is served again when
a new question asks the same thing.

The question is matched by vector against the approved questions, and one strict check by
Haiku confirms it is the same question. Only then is the stored answer served, with its
approved mark. Any failure (no store, no embedding, a refused check) falls back to the
normal path, so it never blocks an answer.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol
from xml.sax.saxutils import escape

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.contracts.models import Reference, Sentence
from vedic.llm import GatewayError, Reply, complete_structured, embed
from vedic.search.embed import format_text

log = structlog.get_logger("vedic.answer")

ROLE = "approved_match"
PROMPT = ("approved_match", 1)
EMBED_DIM = 1536  # the default vector size (ARCHITECTURE 15.1)
# A question is matched with a question, so both sides use session B's symmetric format.
# Session D's store embeds each approved question with `question_text` too.
EMBED_FORMAT = "sym-v1"
NEAREST = 3  # approved questions checked, closest first
MIN_SCORE = 0.85  # a vector match below this is not checked at all


class ApprovedAnswer(BaseModel):
    """An answer the committee approved, as stored (session D's `qa.approved_answers`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    approved_answer_id: str
    question: str
    language: str
    sentences: tuple[Sentence, ...]
    references: tuple[Reference, ...] = ()
    related: tuple[Reference, ...] = ()


class ApprovedStore(Protocol):
    """The approved answers, searchable by the vector of their question."""

    async def nearest(
        self, vector: Sequence[float], k: int
    ) -> list[tuple[ApprovedAnswer, float]]: ...


# What the match prompt returns. prompts/approved_match/schema.json holds the same shape.
class MatchOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Literal["same", "different"]


def question_text(question: str) -> str:
    """The text embedded for a question, new or approved, so the two vectors compare."""
    return format_text(EMBED_FORMAT, question)


def user_message(question: str, approved_question: str) -> str:
    return (
        f"<new_question>{escape(question)}</new_question>\n"
        f"<approved_question>{escape(approved_question)}</approved_question>"
    )


class Matched(BaseModel):
    """The approved answer to serve, and the model calls behind the match."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    answer: ApprovedAnswer
    replies: tuple[Reply, ...] = ()


async def find_approved(
    question: str, store: ApprovedStore, *, language: str
) -> tuple[Matched | None, tuple[Reply, ...]]:
    """The approved answer for this question, if one matches, and the calls made.

    Only an approved answer in the user's language is served."""
    replies: list[Reply] = []
    try:
        vectors = await embed([question_text(question)], dim=EMBED_DIM)
        found = await store.nearest(vectors.vectors[0], NEAREST)
        for approved, score in found:
            if score < MIN_SCORE or approved.language != language:
                continue
            check = await complete_structured(
                ROLE, PROMPT, user_message(question, approved.question), MatchOut
            )
            replies.append(check.reply)
            if check.value.verdict == "same":
                return Matched(answer=approved, replies=tuple(replies)), tuple(replies)
    except GatewayError as error:  # no key, no tier, the cap: answer the normal way
        log.warning("approved_not_checked", error=type(error).__name__)
    return None, tuple(replies)
