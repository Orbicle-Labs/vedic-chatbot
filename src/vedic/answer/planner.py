"""The deep path's planner (ARCHITECTURE 6.3, step D1, task C3.1).

One Sonnet call splits a broad theme question into up to five sub-questions, each in English
and in Hindi, and picks topics from a shortlist. Code then keeps only what it can trust:

- at most five sub-questions, each with at least one form, no two the same;
- only topic IDs that were in the shortlist, each once, at most five.

Each sub-question becomes an `Understanding` of its own, so session B's search runs on it
exactly as on a normal question (step D2). The topic shortlist comes from session A's topic
list (task A2.3); until it exists the shortlist is empty and the planner picks no topic.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.core.text import search_key
from vedic.llm import CallEnded
from vedic.llm.gateway import Reply, complete_structured

log = structlog.get_logger("vedic.answer")

ROLE = "plan_deep"
PROMPT = ("plan_deep", 1)
MAX_SUB_QUESTIONS = 5
MAX_TOPICS = 5
_TAGS = re.compile(r"<\s*/?\s*(question|topics|topic)\b[^>]*>", re.IGNORECASE)


class Topic(BaseModel):
    """One topic of the shortlist the planner may choose from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    topic_id: str
    name: str


# Topics of session A's list that may fit the question. Empty until the list exists (A2.3).
TopicShortlist = Callable[[Understanding], Sequence[Topic]]


def no_topics(understanding: Understanding) -> Sequence[Topic]:
    return ()


def whole_list(version: str) -> TopicShortlist:
    """Every topic of session A's list `version` (config/taxonomy), by its English label, for
    every question alike (#361). Read once. Not wired: `Services.topics` stays `no_topics` until
    a run measures it, by C's line of 5 Dec."""
    from vedic.knowledge.cards_run import load_topics  # A's reader of the list

    listed = tuple(Topic(topic_id=i, name=en) for i, en, _hi in load_topics(version))

    def shortlist(understanding: Understanding) -> Sequence[Topic]:
        return listed

    return shortlist


# The output models carry comments, not docstrings: Pydantic would send a docstring to the
# model as the schema's description. prompts/plan_deep/schema.json holds the same shape.


class SubQuestionOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    english: str
    devanagari: str


class PlanOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sub_questions: list[SubQuestionOut]
    topics: list[str]  # IDs from the shortlist


class Plan(BaseModel):
    """What the deep path searches for: the sub-questions and the chosen topics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sub_questions: tuple[Understanding, ...]
    topic_ids: tuple[str, ...] = ()


class Planned(BaseModel):
    """The plan, and the model call behind it for the audit row. A plan call that was cut off
    or refused gives no reply: `ended` carries it for the record, and the plan is the question
    itself (C on #219)."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    plan: Plan
    reply: Reply | None = None
    ended: CallEnded | None = None  # paid for and gave no plan: for the record


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def _same(text: str) -> str:
    """The search key without punctuation, to see whether two sub-questions say the same."""
    key = "".join(c for c in search_key(text) if not unicodedata.category(c).startswith("P"))
    return " ".join(key.split())


def user_message(question: str, topics: Sequence[Topic]) -> str:
    """The changing part of the call: the topic list, then the question. No text can open or
    close the tags itself."""
    listed = "\n".join(
        f'<topic id="{_TAGS.sub(" ", t.topic_id)}">{_TAGS.sub(" ", t.name)}</topic>' for t in topics
    )
    return f"<topics>\n{listed}\n</topics>\n<question>\n{_TAGS.sub(' ', question)}\n</question>"


def to_plan(out: PlanOut, understanding: Understanding, topics: Sequence[Topic]) -> Plan:
    """Keep what code can trust from the model's plan. With no usable sub-question, the
    question itself is searched, so the deep path never stands with nothing to search."""
    subs: list[Understanding] = []
    seen: set[str] = set()
    for sub in out.sub_questions:
        english, devanagari = _clean(sub.english), _clean(sub.devanagari)
        original = english or devanagari
        key = _same(original)
        if not original or key in seen:
            continue
        seen.add(key)
        subs.append(
            understanding.model_copy(
                update={
                    "route": Route.SPECIFIC,
                    "standalone_question": original,
                    "forms": QuestionForms(
                        original=original,
                        devanagari=devanagari if english and devanagari else None,
                        english=None,
                    ),
                    "clarify": None,
                }
            )
        )
        if len(subs) == MAX_SUB_QUESTIONS:
            break
    if not subs:
        subs.append(understanding)
    allowed = {t.topic_id for t in topics}
    chosen = [t for t in dict.fromkeys(_clean(t) for t in out.topics) if t in allowed]
    return Plan(sub_questions=tuple(subs), topic_ids=tuple(chosen[:MAX_TOPICS]))


async def plan(understanding: Understanding, *, shortlist: TopicShortlist = no_topics) -> Planned:
    """Split a theme question into sub-questions and pick its topics: one model call. If that
    call is cut off or refused, the question itself is searched as one part, as with a plan
    that has no usable sub-question, so the deep path still answers (C on #219). Any other
    gateway error, such as the spend cap, still fails the answer."""
    topics = list(shortlist(understanding))
    try:
        structured = await complete_structured(
            ROLE, PROMPT, user_message(understanding.standalone_question, topics), PlanOut
        )
    except CallEnded as ended:  # cut off or refused: paid for, so the record counts it
        log.warning("plan_ended", error=type(ended).__name__)
        nothing = PlanOut(sub_questions=[], topics=[])
        return Planned(plan=to_plan(nothing, understanding, topics), ended=ended)
    return Planned(plan=to_plan(structured.value, understanding, topics), reply=structured.reply)
