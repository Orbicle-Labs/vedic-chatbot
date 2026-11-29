"""The data that moves between stages of the answer pipeline.

Version 0. Agreed at the architecture review, then changed only by reviewed pull request.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    """Stage outputs are values. A stage returns a new object and never edits its input."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Route(StrEnum):
    REFERENCE = "reference"  # the question names a mantra by number
    MANTRA_QUOTE = "mantra_quote"  # the question pastes or quotes mantra text
    WORD_MEANING = "word_meaning"  # "what does this word mean"
    SPECIFIC = "specific"  # normal path
    THEME = "theme"  # deep path
    COMPARE = "compare"  # compare commentators on one mantra
    COVERAGE = "coverage"  # which works cover a mantra
    LIST = "list"  # mantras by deity, seer or metre, or where a word occurs; answered by code
    CLARIFY = "clarify"  # too unclear to search, ask one short question
    OUT_OF_SCOPE = "out_of_scope"  # not about the library
    UNSAFE = "unsafe"  # blocked by the guard


class Decision(StrEnum):
    ANSWERED = "answered"
    PARTIAL = "partial"
    DECLINED = "declined"
    APPROVED = "approved"  # a committee-approved answer was served
    CLARIFY = "clarify"
    BLOCKED = "blocked"


class Support(StrEnum):
    SUPPORTED = "supported"
    PARTLY = "partly"
    NOT_SUPPORTED = "not_supported"
    NOT_CHECKED = "not_checked"


class QuestionForms(Frozen):
    """The question as typed, plus the two rewrites made by the understand step."""

    original: str
    devanagari: str | None = None
    english: str | None = None

    def all(self) -> list[str]:
        forms = [self.original, self.devanagari, self.english]
        return [form for form in forms if form]


class Clarify(Frozen):
    question: str
    options: list[str] = Field(default_factory=list)


class Understanding(Frozen):
    """Output of the understand step. Everything later in the pipeline reads this."""

    route: Route
    user_language: str  # "hi", "en", "gu" ...
    user_script: str  # "Deva", "Latn" ...
    standalone_question: str  # follow-up questions rewritten to stand alone
    forms: QuestionForms
    sanskrit_terms: list[str] = Field(default_factory=list)  # in Devanagari
    mantra_ids: list[str] = Field(default_factory=list)  # mantras named in the question
    work_ids: list[str] = Field(default_factory=list)  # commentators named in the question
    word_asked: str | None = None  # for the word-meaning route
    clarify: Clarify | None = None


class Passage(Frozen):
    """A piece of commentary from the library. The only thing an answer may quote or cite."""

    passage_id: str
    record_id: str
    mantra_id: str
    work_id: str
    lang: str
    sections: list[str] = Field(default_factory=list)  # which columns of the work it covers
    text: str


UnitKind = Literal["passage", "question", "card", "mantra", "word"]


class Hit(Frozen):
    """One result from one search arm. Every hit names the mantra it belongs to."""

    arm: str
    unit: UnitKind
    unit_id: str
    mantra_id: str
    passage_id: str | None = None
    rank: int = Field(ge=1)
    score: float


class Candidate(Frozen):
    """A passage in the pool that the selector reads."""

    passage: Passage
    fused_score: float
    arms: list[str] = Field(default_factory=list)
    reason: Literal["hit", "twin", "same_mantra", "topic"] = "hit"


class Selection(Frozen):
    passage_ids: list[str] = Field(default_factory=list)
    can_answer: bool
    missing: str | None = None  # what the selector says is not covered


class Citation(Frozen):
    """A pointer into a passage. cited_text is copied from the passage by the API, not typed."""

    passage_id: str
    cited_text: str
    start_block: int
    end_block: int


class SentenceChecks(Frozen):
    id_ok: bool = False  # every cited passage was in the retrieved set
    span_ok: bool = False  # every cited_text is found word for word in its passage
    support: Support = Support.NOT_CHECKED


class Sentence(Frozen):
    text: str
    citations: list[Citation] = Field(default_factory=list)
    checks: SentenceChecks = Field(default_factory=SentenceChecks)


class Reference(Frozen):
    """A reference shown to the user. Built by code from IDs. A model never writes one."""

    mantra_id: str
    work_id: str | None = None
    display: str


class Answer(Frozen):
    request_id: str
    decision: Decision
    language: str
    sentences: list[Sentence] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    related_mantra_ids: list[str] = Field(default_factory=list)
    approved_answer_id: str | None = None
    clarify: Clarify | None = None


class StageEvent(Frozen):
    """Sent to the web page while a question is being answered, so the wait is visible."""

    request_id: str
    stage: str
    status: Literal["start", "done", "error"]
    message_key: str | None = None  # the page turns this into text in the user's language
    elapsed_ms: int | None = None
    count: int | None = None  # the number in the page's line, such as the commentaries read
