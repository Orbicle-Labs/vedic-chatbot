"""Values that move between pipeline stages, and the events the API streams.

Every model is frozen: a stage returns new values and never edits its input. Unknown fields
are rejected, so a typo fails loudly instead of being dropped.

The stream events at the bottom are the contract with the web page. Change them only
together with the page.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Role(StrEnum):
    """What a commentary column holds."""

    SUBJECT = "subject"
    WORD_MEANING = "word_meaning"
    ANVAYA = "anvaya"
    PURPORT = "purport"
    EXPLANATION = "explanation"
    NOTES = "notes"
    OTHER = "other"


class Decision(StrEnum):
    ANSWERED = "answered"  # points written from the library and checked
    LISTED = "listed"  # a list built from the tables with no model, such as a deity's mantras
    APPROVED = "approved"  # an answer approved by the committee, served as it is
    DECLINED = "declined"  # nothing in the library supports an answer
    CLARIFY = "clarify"  # too unclear to search; one short question back
    BLOCKED = "blocked"  # stopped by a limit or the operating mode


# ---------------------------------------------------------------- library values


class Mantra(Frozen):
    mantra_id: str
    veda: str
    ref: str
    text: str
    text_accented: str | None = None
    pada: str | None = None
    devata: str | None = None
    rishi: str | None = None
    chhanda: str | None = None


class Work(Frozen):
    work_id: str
    title: str
    lang: str


class RecordField(Frozen):
    """One column of one record: a role, a language and its text."""

    field_no: int = Field(ge=1)
    role: Role
    lang: str
    column: str
    text: str


class Record(Frozen):
    """One work's commentary on one mantra."""

    record_id: str
    work_id: str
    mantra_id: str
    lang: str
    fields: tuple[RecordField, ...]


# ---------------------------------------------------------------- answer values


class Plan(Frozen):
    """Output of the plan step: how to search, and whether to answer at all."""

    language: str  # language of the reply, such as "hi" or "en"
    script: str  # script the visitor typed in, such as "Deva" or "Latn"
    standalone_question: str  # follow-ups rewritten to stand alone
    hindi: str | None = None  # the question in Hindi, Devanagari
    english: str | None = None  # the question in English
    queries: tuple[str, ...] = ()  # up to three search queries
    out_of_scope: bool = False
    unclear: bool = False
    clarify_question: str | None = None
    broad: bool = False  # a theme across many mantras
    wording: bool = False  # about the words or grammar of a mantra


class Reference(Frozen):
    """A reference shown to the visitor. Built by code from IDs. A model never writes one."""

    mantra_id: str
    display: str  # such as "Rigveda 1.1.1"
    url: str | None = None


class Quote(Frozen):
    """Exact stored text of cited sentences. Copied from the library by code."""

    record_id: str
    work_id: str
    commentator: str
    lang: str
    text: str
    reference: Reference


class Point(Frozen):
    """One checked point of an answer."""

    claim: str
    quotes: tuple[Quote, ...]


class MantraCard(Frozen):
    mantra_id: str
    reference: Reference
    text: str
    devata: str | None = None


# ---------------------------------------------------------------- stream events (SSE)


class StageEvent(Frozen):
    type: Literal["stage"] = "stage"
    stage: str  # plan, search, select, read, write, check
    status: Literal["start", "done"]


class MantrasEvent(Frozen):
    type: Literal["mantras"] = "mantras"
    mantras: tuple[MantraCard, ...]
    note: str | None = None  # such as "Selected mantras on this theme", in the visitor's language
    total: int | None = None  # for a list answer: how many mantras match, when more are not shown


class PointDeltaEvent(Frozen):
    """Text of the point being written. Shown only in the ``tokens`` stream mode."""

    type: Literal["point_delta"] = "point_delta"
    index: int
    text: str


class PointEvent(Frozen):
    type: Literal["point"] = "point"
    index: int
    point: Point


class RelatedEvent(Frozen):
    type: Literal["related"] = "related"
    references: tuple[Reference, ...]


class DoneEvent(Frozen):
    type: Literal["done"] = "done"
    request_id: str
    decision: Decision
    message: str | None = None  # the decline or clarify text, in the visitor's language


class ErrorEvent(Frozen):
    type: Literal["error"] = "error"
    request_id: str
    message: str  # safe to show; never carries internal detail


StreamEvent = Annotated[
    StageEvent
    | MantrasEvent
    | PointDeltaEvent
    | PointEvent
    | RelatedEvent
    | DoneEvent
    | ErrorEvent,
    Field(discriminator="type"),
]
