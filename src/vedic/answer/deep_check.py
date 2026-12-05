"""The deep path's second-model check (ARCHITECTURE 6.3, step D6, task C3.4).

Opus reads every sentence of the deep answer with the text it cites, in one call, and gives a
verdict for each: supported, partly or not supported. Code then sets each sentence's support
check, and the deep path drops `partly` and `not_supported` as the normal path does (C2.1).

One call for the whole answer keeps the cost and the time down: Opus reads each cited piece
once, whatever the number of sentences. A sentence Opus gives no verdict for stays not
checked. If the call fails or is cut off, each sentence gets the normal path's Haiku support
check instead, so a deep answer is never shown with no check at all.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from html import escape
from typing import Literal

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.answer.support import check_support
from vedic.contracts.models import Sentence, SentenceChecks, Support
from vedic.llm import CallEnded, GatewayError, Reply
from vedic.llm.gateway import complete_structured

log = structlog.get_logger("vedic.answer")

ROLE = "check_deep"
PROMPT = ("check_deep", 1)
# v1 plus one paragraph: a sentence on how its passage stands to other passages (the same or
# another mantra, one work for both, whom a mantra addresses) is supported only when its own
# cited text says it, since a title names the work, never the mantra (C4.2, the deep path's
# wrongs of 5 Dec). Not live: a replay of the judged runs measures it first, by C's line.
PROMPT_PASSAGES = ("check_deep", 2)
FALLBACK_TIME_S = 8.0  # each Haiku check, when Opus failed


# The output models carry comments, not docstrings: Pydantic would send a docstring to the
# model as the schema's description. prompts/check_deep/schema.json holds the same shape.


class VerdictOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n: int
    verdict: Literal["supported", "partly", "not_supported"]


class CheckOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdicts: list[VerdictOut]


class Checked(BaseModel):
    """The sentences with their support set, and the model calls behind it."""

    sentences: tuple[Sentence, ...]
    replies: tuple[Reply, ...] = ()
    ended: tuple[CallEnded, ...] = ()  # a paid call that gave no answer, for the record
    by: Literal["opus", "haiku", "none"] = "opus"

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def user_message(sentences: Sequence[Sentence], titles: Mapping[str, str]) -> str:
    """Every sentence with its number and its cited pieces. All text is escaped, so no piece
    can open or close a tag."""
    blocks = []
    for number, sentence in enumerate(sentences, 1):
        pieces = "\n".join(
            f'<piece title="{escape(titles.get(c.passage_id, ""), quote=True)}">'
            f"{escape(c.cited_text)}</piece>"
            for c in sentence.citations
        )
        blocks.append(
            f'<sentence n="{number}">\n<cited_text>\n{pieces}\n</cited_text>\n'
            f"<text>{escape(sentence.text)}</text>\n</sentence>"
        )
    return "<sentences>\n" + "\n".join(blocks) + "\n</sentences>"


def _with(sentence: Sentence, support: Support) -> Sentence:
    checks = SentenceChecks(
        id_ok=sentence.checks.id_ok, span_ok=sentence.checks.span_ok, support=support
    )
    return sentence.model_copy(update={"checks": checks})


async def _by_haiku(sentences: Sequence[Sentence], titles: Mapping[str, str]) -> Checked:
    done = await asyncio.gather(
        *(check_support(s, titles, time_limit_s=FALLBACK_TIME_S) for s in sentences)
    )
    return Checked(
        sentences=tuple(d.sentence for d in done),
        replies=tuple(d.reply for d in done if d.reply is not None),
        ended=tuple(d.ended for d in done if d.ended is not None),
        by="haiku",
    )


async def check_deep(
    sentences: Sequence[Sentence],
    titles: Mapping[str, str],
    *,
    prompt: tuple[str, int] = PROMPT,
) -> Checked:
    """Opus's verdict on every sentence, in one call; Haiku's per sentence if that fails. The
    deep path asks `PROMPT`; a replay of a judged run may name another version."""
    if not sentences:
        return Checked(sentences=(), by="none")
    try:
        structured = await complete_structured(
            ROLE, prompt, user_message(sentences, titles), CheckOut
        )
    except CallEnded as ended:  # cut off or refused: paid for, so counted
        log.warning("check_deep_fallback", error=type(ended).__name__)
        fallback = await _by_haiku(sentences, titles)
        return fallback.model_copy(update={"ended": (ended, *fallback.ended)})
    except GatewayError as error:
        log.warning("check_deep_fallback", error=type(error).__name__)
        return await _by_haiku(sentences, titles)
    verdicts = {v.n: Support(v.verdict) for v in structured.value.verdicts}
    checked = tuple(
        _with(sentence, verdicts.get(number, Support.NOT_CHECKED))
        for number, sentence in enumerate(sentences, 1)
    )
    return Checked(sentences=checked, replies=(structured.reply,), by="opus")
