"""The support check (ARCHITECTURE 8.3, task C2.1): Haiku judges whether the cited text
supports a sentence. Code turns the verdict into the sentence's `support` check, and code
decides what is shown: `partly` and `not_supported` are dropped (`checks.passes`).

The check has a time limit. A sentence whose check does not finish in time, or fails, keeps
`not_checked`: it has passed the source and exact-quote checks, and is shown.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Literal
from xml.sax.saxutils import escape

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.contracts.models import Passage, Sentence, Support
from vedic.llm import CallEnded, GatewayError, Reply, complete_structured

log = structlog.get_logger("vedic.answer")

ROLE = "support_check"
PROMPT = ("support_check", 1)
TIME_LIMIT_S = 4.0  # after this the sentence is shown as not checked

_VERDICTS = {
    "supported": Support.SUPPORTED,
    "partly": Support.PARTLY,
    "not_supported": Support.NOT_SUPPORTED,
}


# What the support prompt returns. prompts/support_check/schema.json holds the same shape.
class SupportOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Literal["supported", "partly", "not_supported"]


def user_message(sentence: Sentence, titles: Mapping[str, str]) -> str:
    """The cited pieces with their titles, then the sentence. All text is escaped, so no
    piece can open or close a tag."""
    pieces = "\n".join(
        f'<piece title="{escape(titles.get(c.passage_id, ""), {chr(34): "&quot;"})}">'
        f"{escape(c.cited_text)}</piece>"
        for c in sentence.citations
    )
    return f"<cited_text>\n{pieces}\n</cited_text>\n<sentence>{escape(sentence.text)}</sentence>"


class Supported(BaseModel):
    """The sentence with its support check, and the model call behind it."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    sentence: Sentence
    reply: Reply | None = None
    ended: CallEnded | None = None  # the call was paid for and gave no answer: for the record


async def check_support(
    sentence: Sentence, titles: Mapping[str, str], *, time_limit_s: float = TIME_LIMIT_S
) -> Supported:
    """Ask the model, within the time limit, and set the sentence's support check."""
    if not sentence.citations:
        return Supported(sentence=sentence)  # nothing to judge: has-a-source drops it
    try:
        structured = await asyncio.wait_for(
            complete_structured(ROLE, PROMPT, user_message(sentence, titles), SupportOut),
            timeout=time_limit_s,
        )
    except CallEnded as ended:  # cut off or refused: paid for, so the record counts it
        log.warning("support_not_checked", error=type(ended).__name__)
        return Supported(sentence=sentence, ended=ended)
    except (TimeoutError, GatewayError) as error:
        log.warning("support_not_checked", error=type(error).__name__)
        return Supported(sentence=sentence)
    checks = sentence.checks.model_copy(update={"support": _VERDICTS[structured.value.verdict]})
    return Supported(
        sentence=sentence.model_copy(update={"checks": checks}), reply=structured.reply
    )


class SupportVerifier:
    """The contracts' `Verifier`: the support check of one sentence, with titles from a
    mapping of passage ID to title. Source and exact-quote checks are `checks.check_sentence`."""

    def __init__(self, titles: Mapping[str, str] | None = None) -> None:
        self.titles = dict(titles or {})

    async def verify(self, sentence: Sentence, passages: Mapping[str, Passage]) -> Sentence:
        return (await check_support(sentence, self.titles)).sentence


def support_counts(sentences: Sequence[Sentence]) -> dict[str, int]:
    """How many sentences got each verdict, for reports."""
    counts: dict[str, int] = {}
    for sentence in sentences:
        counts[sentence.checks.support.value] = counts.get(sentence.checks.support.value, 0) + 1
    return counts
