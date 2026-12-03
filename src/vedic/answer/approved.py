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
from pydantic import BaseModel, ConfigDict, Field

from vedic.answer.language import own_words
from vedic.answer.mantra_line import MantraLine
from vedic.answer.script import NO_SCRIPT, detect_script
from vedic.contracts.models import Reference, Sentence
from vedic.core.text import search_key
from vedic.llm import CallEnded, GatewayError, Reply, complete_structured, embed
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


class ApprovedPart(BaseModel):
    """A part of an approved deep answer: its number and its heading, as shown."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int
    question: str


class ApprovedAnswer(BaseModel):
    """An answer the committee approved, as stored (session D's `qa.approved_answers`), with
    everything the page drew (audit 2.1): each citation's reference number, each sentence's
    part, the parts' headings, and the decision it was approved with, so a partial answer keeps
    its notice. The works a sentence cites are read from its numbers (`sentence_works`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    approved_answer_id: str
    question: str
    language: str
    sentences: tuple[Sentence, ...]
    references: tuple[Reference, ...] = ()
    related: tuple[Reference, ...] = ()
    reference_numbers: dict[str, int] = Field(default_factory=dict)  # passage_id -> n
    sentence_parts: tuple[int | None, ...] = ()  # one per sentence, or () for none
    parts: tuple[ApprovedPart, ...] = ()
    # The decision it was shown with. None: not known, so it is not served (`unservable`).
    decision: Literal["answered", "partial"] | None = "answered"
    notice: str | None = None  # the partial line as shown, chosen by code
    # The named mantras' line above the answer as the page drew it (M1, #137), sent again when
    # the answer is served, so it is shown as approved. Empty for an answer that had none.
    mantras: tuple[MantraLine, ...] = ()


def unservable(answer: ApprovedAnswer) -> str | None:
    """Why the approved answer cannot be shown as it was approved, or None when it can.

    It is served only whole: every sentence cited, every citation numbered to its own
    reference, every sentence under a known part. An answer stored without them (an old row,
    or one approved from an answer that had already lost them) is not served; the question
    takes the mode's own way, and the committee sees why on the review screen."""
    if answer.decision is None:
        return "decision_unknown"
    if not answer.sentences:
        return "no_sentence"
    if answer.sentence_parts and len(answer.sentence_parts) != len(answer.sentences):
        return "parts_mismatch"
    numbered = {part.number for part in answer.parts}
    if any(part is not None and part not in numbered for part in answer.sentence_parts):
        return "part_unknown"
    for sentence in answer.sentences:
        if not sentence.citations:
            return "sentence_uncited"
        for citation in sentence.citations:
            number = answer.reference_numbers.get(citation.passage_id)
            if number is None or not 1 <= number <= len(answer.references):
                return "citation_unnumbered"
    return None


def sentence_works(answer: ApprovedAnswer, sentence: Sentence) -> tuple[str, ...]:
    """The works a sentence cites, in order, each once: the work of each citation's numbered
    reference, as the pipeline's own `_works` gives them from the passages."""
    found = (
        answer.references[answer.reference_numbers[c.passage_id] - 1].work_id
        for c in sentence.citations
        if c.passage_id in answer.reference_numbers
    )
    return tuple(dict.fromkeys(work for work in found if work is not None))


class ApprovedStore(Protocol):
    """The approved answers, searchable by the vector of their question, and by its exact
    text with no call (D-62). Session D's `qa.approved_answers` implements it."""

    async def nearest(
        self, vector: Sequence[float], k: int
    ) -> list[tuple[ApprovedAnswer, float]]: ...

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None: ...


# What the match prompt returns. prompts/approved_match/schema.json holds the same shape.
class MatchOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Literal["same", "different"]


def exact_key(question: str) -> str:
    """What counts as the same question for the exact match (D-62): the text after NFC,
    with hidden characters and joiners removed, in lower case, spaces collapsed
    (`search_key`). Punctuation is kept, so a question mark more or less is another
    question. Session D's store keys each approved question with this function."""
    return search_key(question)


async def find_exact(question: str, store: ApprovedStore, *, language: str) -> Matched | None:
    """The approved answer whose question is this one exactly, with no model call and no
    embedding. Past the daily cap this is the only match there is (D-62). A failing store
    gives no match."""
    try:
        found = await store.exact(exact_key(question), language)
    except Exception as error:  # the store is down: answer the normal way
        log.warning("approved_exact_failed", error=type(error).__name__)
        return None
    return Matched(answer=found) if found is not None else None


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


def answer_script(answer: ApprovedAnswer) -> str:
    """The script an approved answer is written in: that of most letters of its own words, its
    quotes and cited texts left out, as they are in the source's script (session C on
    dda2a28). An answer that is nothing but quotes is judged by them."""
    own = " ".join(own_words(sentence) for sentence in answer.sentences)
    script = detect_script(own)
    if script == NO_SCRIPT:
        return detect_script(" ".join(sentence.text for sentence in answer.sentences))
    return script


async def find_approved(
    question: str, store: ApprovedStore, *, language: str, script: str | None = None
) -> tuple[Matched | None, tuple[Reply, ...], tuple[CallEnded, ...]]:
    """The approved answer for this question, if one matches, the calls made, and a paid call
    that gave no answer (cut off or refused), for the record's cost.

    Only an approved answer in the user's language is served, and, given `script`, only one
    written in that script (audit 2.4): Hindi typed in Roman letters is not answered in
    Devanagari, nor the other way round. The check costs nothing and comes before the paid one.

    A store that can say it holds no servable answer in that language and script
    (`has_servable`, audit 6.2) ends the match before the embedding: no call is paid for, and
    none waited for. A store that cannot say, or fails to, is asked as before."""
    replies: list[Reply] = []
    has_servable = getattr(store, "has_servable", None)
    if callable(has_servable):
        try:
            if not await has_servable(language, script):
                return None, (), ()
        except Exception as error:  # the store cannot say: match the usual way
            log.warning("approved_kinds_failed", error=type(error).__name__)
    try:
        vectors = await embed([question_text(question)], dim=EMBED_DIM)
        try:
            found = await store.nearest(vectors.vectors[0], NEAREST)
        except Exception as error:  # the store is down: answer the normal way, as find_exact
            log.warning("approved_store_failed", error=type(error).__name__)
            return None, tuple(replies), ()
        for approved, score in found:
            if score < MIN_SCORE or approved.language != language:
                continue
            if script is not None and answer_script(approved) != script:
                continue
            check = await complete_structured(
                ROLE, PROMPT, user_message(question, approved.question), MatchOut
            )
            replies.append(check.reply)
            if check.value.verdict == "same":
                return Matched(answer=approved, replies=tuple(replies)), tuple(replies), ()
    except CallEnded as ended:  # cut off or refused: paid for, then answer the normal way
        log.warning("approved_not_checked", error=type(ended).__name__)
        return None, tuple(replies), (ended,)
    except GatewayError as error:  # no key, no tier, the cap: answer the normal way
        log.warning("approved_not_checked", error=type(error).__name__)
    return None, tuple(replies), ()
