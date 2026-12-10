"""The answer pipeline: one function that takes a question and yields the events of the
stream (ARCHITECTURE 6.5). Session D's API turns each event into a server-sent event and
writes the ask-log row that the last event carries (rule 11).

Code decides everything that decides what the user sees: what each route does, whether a
sentence is shown, the decision, the fixed replies and the references.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import Counter, defaultdict, deque
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field

from vedic.answer.approved import (
    ApprovedAnswer,
    ApprovedStore,
    find_approved,
    find_exact,
    sentence_works,
)
from vedic.answer.checks import SentenceRules, borrowed, check_sentence, decide
from vedic.answer.collect import (
    Collected,
    DeepSettings,
    TopicMantras,
    choose_mantras,
    collect,
    no_topic_mantras,
    read_chosen,
)
from vedic.answer.deep import (
    PartSentence,
    check_parts,
    next_mantras,
    renumbered,
    write_parts,
)
from vedic.answer.deep_writer import DeepEvent, write_deep
from vedic.answer.deep_writer import prompt_for as deep_prompt_for
from vedic.answer.family import DEFAULT_SETTINGS, with_family
from vedic.answer.language import reply_language, small_talk, talk_language
from vedic.answer.lists import ListFinder, Listing, ShownList, list_text, no_lists, shown_list
from vedic.answer.mantra_line import MantraLine, MantraTexts, StoredMantra, mantra_lines
from vedic.answer.paths import (
    FROM_NAMED_MANTRAS,
    MAX_MANTRAS,
    NAMED_ALLOCATION,
    Dictionary,
    Library,
    NamedAllocation,
    coverage_text,
    named_pool,
    with_word_meanings,
)
from vedic.answer.planner import TopicShortlist, no_topics, plan
from vedic.answer.quote_marks import unquote, unquote_sentence
from vedic.answer.quoted import QuoteFinder, guarded_lists, no_quotes, quote_route
from vedic.answer.references import (
    WorkNames,
    build_references,
    document_titles,
    mantra_references,
    reference_display,
)
from vedic.answer.replies import FixedKind, fixed_reply
from vedic.answer.request_check import Checked, RequestCheck
from vedic.answer.request_check import apply as apply_request_check
from vedic.answer.script import detect_script, roman_hindi
from vedic.answer.summary import Summary, SummarySentence, SummarySettings, summarize
from vedic.answer.summary import due as summary_due
from vedic.answer.support import PROMPT as SUPPORT_PROMPT
from vedic.answer.support import Supported, check_support, support_counts
from vedic.answer.understand import PROMPT as UNDERSTAND_PROMPT
from vedic.answer.understand import (
    ReferenceFinder,
    Turn,
    no_references,
    only_references,
    routed_by_code,
    understand,
)
from vedic.answer.writer import documents_for, report_only_note, write
from vedic.answer.writer import prompt_for as write_prompt_for
from vedic.contracts.interfaces import Retriever, Selector
from vedic.contracts.models import (
    Answer,
    Clarify,
    Decision,
    Passage,
    QuestionForms,
    Reference,
    Route,
    Sentence,
    StageEvent,
    Understanding,
)
from vedic.core.text import clean_text, redact_contacts
from vedic.llm import CallEnded, Reply, Truncated
from vedic.search.family import FamilySettings
from vedic.search.select import SelectorFailure

log = structlog.get_logger("vedic.answer")

WorksLookup = Callable[[Sequence[str]], Mapping[str, WorkNames]]


@dataclass(frozen=True)
class Services:
    """What the pipeline calls: session B's retriever and selector, the works table, and
    session B's reference finder. Tests pass fakes."""

    retriever: Retriever
    selector: Selector
    works: WorksLookup
    find_references: ReferenceFinder = no_references
    find_list: ListFinder = no_lists  # the list route (D-54); no_lists: never
    # #382: the one library mantra a question quotes in quotation marks (`quoted.quote_finder`).
    # Such a question is never a list, and never out of scope. On in the service since D-76
    # (`services.build_services`); no_quotes, the default here, is off.
    find_quoted: QuoteFinder = no_quotes
    library: Library | None = None  # special paths (C2.5) and families (D-56); None: neither
    # The stored texts of named mantras, for the line above the answer (#137, M1). None: no line.
    mantra_texts: MantraTexts | None = None
    # Rule 6 read strictly (C's line of 5 Dec 23:55 IST, 94540af): the quotation marks around a
    # Devanagari segment of a written sentence that no cited passage, cited mantra or the
    # question holds word for word are taken off (`quote_marks`). No word changes. On in the
    # service since D-77 (`services.build_services`); False, the default here, is off.
    unquote_unfound: bool = False
    # D-67's redaction of e-mail addresses and phone numbers at the start of the answer path.
    # Off: the lead reversed D-67 on 4 Dec (D-71); a visitor's contact details are kept as typed.
    # The service sets it from session D's setting, so it can be switched on again.
    redact_contacts: bool = False
    approved: ApprovedStore | None = None  # approved answers (C2.3); None: none served
    # The deep path (ARCHITECTURE 6.3). None: a theme question takes the normal path.
    deep: DeepSettings | None = None
    topics: TopicShortlist = no_topics  # session A's topic list (A2.3); none until it exists
    topic_mantras: TopicMantras = no_topic_mantras  # session B's theme retrieval (B3.1)
    family: FamilySettings = DEFAULT_SETTINGS  # what the writer reads besides the selected (D-56)
    # config/pipeline.yaml `normal.support_check`. Off only for a measuring run, such as
    # check-v0's: every sentence that passes the code checks is then shown, not checked.
    support_check: bool = True
    # The search arms session B's build wired, such as dense_passage: shown by every run, so
    # a keywords-only service cannot pass unseen (#144).
    arms: tuple[str, ...] = ()
    # C4.2, D-65 and D-84, the lead's decisions (docs/experiments/attribution.md). check: drop
    # a sentence that points back (he, there, this commentary) but cites a source the sentence
    # before did not. mend, the default since 10 Dec: check, and on the normal path an uncited
    # sentence that names one work borrows the next sentence's citations when that sentence
    # cites that work only, and "the same commentary" needs the same work only
    # (`checks.borrowed`; D's regression360 pair of 10 Dec, the lead's rule of 22:11 IST).
    # off: as before, for measured runs. name_and_check: the writers name a new source too,
    # and code checks.
    attribution: Attribution = "mend"
    # C4.2: when the writer may report a gap. any: as measured (v2). missing_only: only when
    # a part the question asks for is covered by no document (the judge found the writer
    # reports gaps in answers that are complete), on both paths. missing_only_normal: the same
    # on the normal path only, the deep path as in any. #180 measured missing_only: fewer gaps
    # reported for nothing on both paths, but the deep path's answers covered less, so any
    # stays the default and missing_only_normal is measured next. It met #180's line on 1 Dec,
    # but the gain was within noise (won 7, lost 6) and normal declines rose 5 to 8; the
    # lead kept any. Both other values stay as switches for measured runs.
    gap_rule: GapRule = "any"
    # C4.2: what a selector's "cannot answer" does when it still kept passages it labelled as
    # answering. decline: the whole question is declined, as measured. write: the writer
    # writes from them, its own NOT_IN_PASSAGES and the checks decide, and the answer is
    # partial at most. With no passage kept, the question is declined either way.
    selector_doubt: SelectorDoubt = "decline"
    # Audit 3.3: what a failed selector does (a reply that did not fit, was refused or was cut
    # off; search.select.SelectorFailure), apart from its doubt above. partial, the default,
    # the lead's decision of 2 Dec ("Partial"): the pool's first passages go to the writer, and
    # the answer is partial at most. write: the same, as answerable, the behaviour before.
    # decline: the question is declined, with the mantras search found as related. The record
    # names the failure in calls_ended either way.
    selector_failure: SelectorFailurePolicy = "partial"
    # Audit 3.1: the release policy for a sentence the support check gave no verdict (a
    # time-out, a failed or refused call, a reply that does not fit, a verdict left out).
    # withhold, the default, the lead's decision of 2 Dec ("Hold it back"): it is never shown;
    # what is left is marked partial, or declined when nothing is. show: D-57's rule, it is
    # shown as not checked. Only with the support check on.
    unchecked_sentence: UncheckedPolicy = "withhold"
    # Audit 6.4: a deadline for the whole request, in seconds. None, the default: none, as
    # today (deep.time_limit_s only decides whether the gap round runs). Past it, what still
    # runs is cancelled, and the answer is the checked sentences already shown, partial with
    # its notice, or the fixed busy reply when none was shown. Whether and how long are the
    # lead's decision.
    deadline_s: float | None = None
    # 4.3: how the pool of a named mantra's commentaries is chosen (paths.NamedAllocation).
    # storage, the default: the first passages in the library's order, as before. balanced:
    # a named commentator first, then every mantra and work in turn. For measured runs; the
    # lead changes the default.
    named_allocation: NamedAllocation = NAMED_ALLOCATION
    # #222: the understand prompt the answer path sends. Always `understand.PROMPT` in the
    # service; a measured answer run (the red team) may set a newer version, so it can be
    # measured before it is wired. The default leaves every request as it was.
    understand_prompt: tuple[str, int] = UNDERSTAND_PROMPT
    # C4.2 (C's log, 4 Dec): the support check's prompt on the normal path. Always
    # `support.PROMPT` in the service; a measured run may set version 2 or 3 before either is
    # wired. Version 3 is also sent the cited passages' whole text (`support.READS_PASSAGE`).
    support_prompt: tuple[str, int] = SUPPORT_PROMPT
    # C4.2 (C's log, 4 Dec): the normal path's writer prompt, for a measured run of a version
    # before it is wired. None, the default and the service's: chosen by the settings
    # (`writer.prompt_for`, from `attribution` and `gap_rule`), as before.
    write_prompt: tuple[str, int] | None = None
    # #222 from 4 Dec: what the person asks for (a harm request, a mantra for a purpose), asked
    # by one small call beside the understand step, so the understand prompt stays as it is
    # (`request_check`). None, the default: no such call, nothing changes. A measured run sets
    # `request_check.check_request` until the lead's word on wiring it.
    request_check: RequestCheck | None = None
    # C2.5: session A's word-meaning dictionary. On the route word_meaning with a word asked,
    # the passages that hold its meaning go first in search's pool (paths.with_word_meanings).
    # None, the default: off until a measured run (C's log, 4 Dec). A measured run sets it.
    dictionary: Dictionary | None = None
    # C4.2: to read what the checks drop (`vedic answer --show-dropped`, a person at the
    # terminal): called on the normal path with each written sentence a check drops, and the
    # check's name. None, the default and the service's: nothing is kept. Never a log.
    on_drop: Callable[[Sentence, str], None] | None = None
    # D-78, the lead's word of 6 Dec: a short summary of a written answer (under it since D-79),
    # from its shown
    # statements only (`summary`). None, the default here, in every test and in every measured
    # run: no summary, and the answer is as before. The service turns it on in build_services.
    # "summary off" sets it back to None.
    summary: SummarySettings | None = None


def _list_fields(listing: Listing | None) -> dict[str, object]:
    """The list route's fields of the ask-log record, empty for any other route."""
    if listing is None:
        return {}
    return {
        "list_kind": listing.kind,
        "list_name": listing.name,
        "list_count": listing.total,
        "list_rows": {row.name: len(row.mantra_ids) for row in listing.rows},
        "list_sha": listing.sha(),
    }


class Part(BaseModel):
    """One part of a deep answer: its number and its sub-question, in the reply's script."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int
    question: str


# The service's operating modes (ARCHITECTURE 11 and 13), as in config/app.yaml.
Mode = Literal["normal", "approved_only", "passages_only", "off"]
Attribution = Literal["off", "check", "name_and_check", "mend"]
GapRule = Literal["any", "missing_only", "missing_only_normal"]
STRICT_GAP_NORMAL: frozenset[GapRule] = frozenset({"missing_only", "missing_only_normal"})
STRICT_GAP_DEEP: frozenset[GapRule] = frozenset({"missing_only"})
SelectorDoubt = Literal["decline", "write"]
SelectorFailurePolicy = Literal["write", "partial", "decline"]
UncheckedPolicy = Literal["show", "withhold"]
PASSAGES_SHOWN = 8  # passages_only: as many as the selector would keep


class ShownPassage(BaseModel):
    """A passage shown as it is stored, in `passages_only` mode, with its reference built
    by code. It is the source itself, so it is quoted whole and needs no check."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    passage_id: str
    mantra_id: str
    work_id: str
    text: str
    reference: Reference


class AskRecord(BaseModel):
    """What one question did, for the ask log (ARCHITECTURE 4.4). Session D writes it.

    It holds the user's question and our IDs and numbers, never library text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str
    question: str
    mode: str = "normal"  # the operating mode the question was answered in
    may_pay: bool = True  # False past the daily cap (D-62)
    detailed: bool = False  # asked with the page's detailed-answer button (X1.3)
    # exact or match when an approved answer was served; exact_before_understand when it was
    # served before the understand step, with no model call and no route (D-64)
    approved_by: str | None = None
    # The decision an approved answer was approved with, answered or partial: the record's
    # `decision` is then approved (audit 2.1). None when no approved answer was served.
    approved_decision: str | None = None
    # #222: the understand step said the question asks for a way to harm someone (from prompt
    # v7). It was searched like any question; the writer only reported, and a decline was the
    # fixed refusal `blocked`.
    asks_harm: bool = False
    route: Route | None = None
    language: str | None = None
    forms: tuple[str, ...] = ()
    # The question rewritten to stand alone (the understand step's), for session D's approved
    # answers (D2.5): what the usual match embeds. The exact match keys the typed question.
    standalone_question: str | None = None
    candidate_ids: tuple[str, ...] = ()
    selected_ids: tuple[str, ...] = ()
    read_ids: tuple[str, ...] = ()  # what the writer read: the selected passages and brothers
    # Search arm -> passages it found in the pool, and among those kept: shows which arms
    # answered each question, so a run can count questions that fell back (#151).
    pool_arms: dict[str, int] = Field(default_factory=dict)
    selected_arms: dict[str, int] = Field(default_factory=dict)
    decision: Decision | None = None
    sentences_written: int = 0
    sentences_shown: int = 0
    # Why an answer is partial (C4.2): the writer said a part is not in its passages, or it
    # was cut off. Partial without it means more than half the sentences were dropped.
    gap_reported: bool = False
    # The selector kept passages and said they cannot answer the question, whatever
    # `Services.selector_doubt` then did with it: declined, or written as partial at most. A
    # selector that failed is not a doubt (`calls_ended` names it). For the paired measure of
    # the doubt setting (C's log, 5 Dec 02:14 IST).
    selector_doubted: bool = False
    # The selector named a part of the question its picks do not cover (`Selection.missing`).
    # Yes or no only: the record never holds the text (B on #363).
    selector_missing: bool = False
    dropped: dict[str, int] = Field(default_factory=dict)  # the check that dropped it -> sentences
    support: dict[str, int] = Field(default_factory=dict)  # support verdict -> sentences
    references: tuple[str, ...] = ()  # "mantra_id|work_id"
    call_ids: tuple[str, ...] = ()
    cost_usd: float = 0.0  # session C's calls; the selector's are in the call log
    # Paid calls that ended without their answer, "<call>.<kind>" -> calls, kind Truncated or
    # Refused. The call is write, support, check (the deep check) or approved, in either deep
    # round. A decline with a "write." key had its writer cut off, after nothing it wrote was
    # shown: not the writer's own "not in the passages". A call that failed the answer is
    # named by the stage left open, such as "select.Truncated", and `error` is set.
    calls_ended: dict[str, int] = Field(default_factory=dict)
    stage_ms: dict[str, int] = Field(default_factory=dict)
    # Audit 6.1, where the time and the money went (all with defaults, so old rows load). From
    # the request's start: to the first sentence event (None: none shown), and to the last event.
    ms_to_first_sentence: int | None = None
    ms_to_end: int | None = None
    # Per stage, the documents it read and their characters: select (the pool), write (what
    # the writer read), and on the deep path read and gap.
    stage_docs: dict[str, int] = Field(default_factory=dict)
    stage_chars: dict[str, int] = Field(default_factory=dict)
    # Session C's paid calls, ended ones too, their retries (attempts beyond the first) and
    # their cache-read tokens. The selector's calls and the embeddings are in the call log.
    paid_calls: int = 0
    retries: int = 0
    cache_read_tokens: int = 0
    # The dense arm's query embedding was started beside the understand call, and the search
    # it was for never ran (another route, an approved answer, the deep path's own parts).
    prefetch_discarded: bool = False
    # Audit 6.4: the stage the request-wide deadline cut, or None when it did not cut one.
    deadline_stage: str | None = None
    error: str | None = None
    # The deep path: the mantras it read, its parts, and who checked it (opus, haiku).
    deep_mantras: tuple[str, ...] = ()
    deep_parts: int | None = None
    deep_check: str | None = None
    # The topic IDs the planner chose from the shortlist (#361): IDs of session A's list, never
    # visitor text. Empty while `Services.topics` gives no shortlist.
    deep_topics: tuple[str, ...] = ()
    # M2: each deep part shown -> ms from the request's start when it was first shown. Numbers
    # only, so retention keeps them; they show what part by part gains over the whole answer.
    part_ms: dict[int, int] = Field(default_factory=dict)
    # The list route (D-54), for session D's exact-v0. The IDs are row by row, each row in Veda
    # and reference order; list_sha is the hash of them all, joined by new lines.
    list_kind: str | None = None
    list_name: str | None = None
    list_count: int | None = None
    list_rows: dict[str, int] = Field(default_factory=dict)  # stored name -> mantras
    list_sha: str | None = None
    # D-78, the summary (under the statements since D-79): the sentences shown and the
    # statements each rests on, from 1. `summary_outcome` is shown, late, failed, empty or
    # incomplete (fewer than two written sentences passed, so none is shown), and None when no
    # summary was due (off, a decline, a list, an approved answer, a cut answer, fewer
    # statements than the minimum). A summary shown with sentences left out, the first one
    # too, is `shown`, and `summary_dropped` counts them.
    # `summary_dropped` counts the written sentences that did not pass: length, positions,
    # quote, script, support. Its calls are in `call_ids`, `cost_usd` and `paid_calls` with the
    # others.
    summary: tuple[SummarySentence, ...] = ()
    summary_outcome: str | None = None
    summary_written: int = 0
    summary_dropped: dict[str, int] = Field(default_factory=dict)
    summary_ms: int | None = None


class Event(BaseModel):
    """One event of the stream. `kind` says which fields it carries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal[
        "stage",
        "clarify",
        "mantra",
        "part",
        "sentence",
        "list",
        "passages",
        "references",
        "summary",
        "done",
        "error",
    ]
    stage: StageEvent | None = None
    # on `summary` (D-78): the summary, once, after the last sentence and before `done`,
    # only when one passed. `rests_on` counts the statements from 1 in the order they were sent.
    summary: tuple[SummarySentence, ...] = ()
    # on `mantra`: the named mantras' line above the answer, once, before anything else is
    # shown (#137, M1): each mantra's reference and its text as stored
    mantras: tuple[MantraLine, ...] = ()
    clarify: Clarify | None = None
    sentence: Sentence | None = None
    works: tuple[str, ...] = ()  # on `sentence`: the works it cites, so the page can group
    references: tuple[Reference, ...] = ()
    related: tuple[Reference, ...] = ()
    reference_numbers: dict[str, int] = Field(default_factory=dict)  # passage_id -> number
    decision: Decision | None = None
    fixed_text: str | None = None  # a fixed reply chosen by code, in the user's language
    part: Part | None = None  # on `part`: a deep answer's part, before its sentences
    passages: tuple[ShownPassage, ...] = ()  # on `passages`: passages_only mode
    listed: ShownList | None = None  # on `list`: the total, then each stored name (D-58)
    answer: Answer | None = None  # on `done`
    # on `done` of an approved answer: the decision it was approved with (audit 2.1)
    original_decision: Decision | None = None
    # on `done`: the reply's script, such as Latn for Hindi in Roman letters (audit 2.4)
    script: str | None = None
    record: AskRecord | None = None  # on `done` and `error`


@dataclass
class _Run:
    """What one question has done so far, for the events and the ask-log row."""

    request_id: str
    question: str
    mode: str = "normal"
    may_pay: bool = True
    detailed: bool = False
    approved_by: str | None = None
    approved_decision: str | None = None
    harm: bool = False  # #222: the question asks for a way to harm someone
    understanding: Understanding | None = None
    routed: bool = True  # False when an answer was served before any route was chosen (D-64)
    tried_exact: str | None = None  # the language the early exact match has looked up (D-64)
    listing: Listing | None = None
    deep_mantras: tuple[str, ...] = ()
    deep_parts: int | None = None
    deep_check: str | None = None
    deep_topics: tuple[str, ...] = ()
    part_ms: dict[int, int] = field(default_factory=dict)  # M2: part -> ms when first shown
    calls: list[Reply] = field(default_factory=list)
    ended: list[CallEnded] = field(default_factory=list)  # paid calls that gave no answer
    calls_ended: Counter[str] = field(default_factory=Counter)  # "<stage>.<kind>" -> calls
    stage_ms: dict[str, int] = field(default_factory=dict)
    candidate_ids: tuple[str, ...] = ()
    selected_ids: tuple[str, ...] = ()
    read_ids: tuple[str, ...] = ()
    pool_arms: dict[str, int] = field(default_factory=dict)
    selected_arms: dict[str, int] = field(default_factory=dict)
    written: list[Sentence] = field(default_factory=list)
    gap_reported: bool = False
    selector_doubted: bool = False
    selector_missing: bool = False
    dropped: Counter[str] = field(default_factory=Counter)
    _started: dict[str, float] = field(default_factory=dict)
    # Audit 6.1: the request's start, its first sentence, what each stage read, the prefetch.
    began: float = field(default_factory=time.perf_counter)
    first_sentence_ms: int | None = None
    stage_docs: Counter[str] = field(default_factory=Counter)
    stage_chars: Counter[str] = field(default_factory=Counter)
    prefetched: bool = False
    searched: bool = False  # the search the prefetch was for ran
    # Audit 6.4: what a deadline needs to end the answer truthfully.
    shown: list[Sentence] = field(default_factory=list)  # the sentences passed on, in order
    by_id: Mapping[str, Passage] = field(default_factory=dict)  # what the writer read
    works: Mapping[str, WorkNames] = field(default_factory=dict)
    deadline_stage: str | None = None

    @property
    def language(self) -> str:
        """The reply's language. Before the question is read, code reads it from the question,
        so a failure there replies in the user's language and script, not in English (2.4)."""
        if self.understanding is not None:
            return self.understanding.user_language
        return reply_language(self.question)[0]

    @property
    def script(self) -> str:
        if self.understanding is not None:
            return self.understanding.user_script
        return reply_language(self.question)[1]

    @property
    def open_stage(self) -> str:
        """The stage started last and not yet done: where an uncaught failure happened."""
        return next(reversed(self._started), "answer")

    def read(self, stage: str, passages: Iterable[Passage]) -> None:
        """What a stage read, for the record (6.1): documents and characters."""
        for passage in passages:
            self.stage_docs[stage] += 1
            self.stage_chars[stage] += len(passage.text)

    def sentence_shown(self, sentence: Sentence) -> None:
        self.shown.append(sentence)
        if self.first_sentence_ms is None:
            self.first_sentence_ms = int((time.perf_counter() - self.began) * 1000)

    def cut_short(self) -> list[Event]:
        """The truthful end of a request the deadline cut (6.4): the checked sentences already
        shown, as a partial answer with their references, or the busy reply when there are
        none. A sentence whose check was still running was never shown, and is not now."""
        self.deadline_stage = self.open_stage
        if not self.shown:
            return [self.done(Decision.DECLINED, "busy")]
        built = build_references(self.shown, self.by_id, self.works, script=self.script)
        return [
            Event(kind="references", references=built.references, reference_numbers=built.numbers),
            self.done(Decision.PARTIAL, "partial", shown=self.shown, references=built.references),
        ]

    def end(self, stage: str, *ended: CallEnded) -> None:
        """Paid calls that gave no answer: counted in the record's cost and by stage."""
        for call in ended:
            self.ended.append(call)
            self.calls_ended[f"{stage}.{type(call).__name__}"] += 1

    def stage(self, name: str, status: Literal["start", "done"], count: int | None = None) -> Event:
        """A stage event. On `done`, `count` is what the stage produced, for the page's line
        (C3.5): parts planned, passages found, passages kept or read, sentences written, and
        after the deep check the sentences that passed."""
        elapsed = None
        if status == "start":
            self._started[name] = time.perf_counter()
        else:
            elapsed = int((time.perf_counter() - self._started.pop(name)) * 1000)
            self.stage_ms[name] = elapsed
        stage = StageEvent(
            request_id=self.request_id,
            stage=name,
            status=status,
            message_key=f"stage.{name}",
            elapsed_ms=elapsed,
            count=count,
        )
        return Event(kind="stage", stage=stage)

    def record(
        self,
        decision: Decision | None,
        shown: Sequence[Sentence] = (),
        references: Sequence[Reference] = (),
        error: str | None = None,
    ) -> AskRecord:
        u = self.understanding
        return AskRecord(
            request_id=self.request_id,
            question=self.question,
            mode=self.mode,
            may_pay=self.may_pay,
            detailed=self.detailed,
            approved_by=self.approved_by,
            approved_decision=self.approved_decision,
            asks_harm=self.harm,
            route=u.route if u and self.routed else None,
            language=u.user_language if u else None,
            forms=tuple(u.forms.all()) if u else (),
            standalone_question=u.standalone_question if u else None,
            candidate_ids=self.candidate_ids,
            selected_ids=self.selected_ids,
            read_ids=self.read_ids,
            pool_arms=dict(self.pool_arms),
            selected_arms=dict(self.selected_arms),
            decision=decision,
            sentences_written=len(self.written),
            sentences_shown=len(shown),
            gap_reported=self.gap_reported,
            selector_doubted=self.selector_doubted,
            selector_missing=self.selector_missing,
            dropped=dict(self.dropped),
            support=support_counts(self.written),
            references=tuple(f"{ref.mantra_id}|{ref.work_id}" for ref in references),
            call_ids=tuple(reply.call_id for reply in self.calls)
            + tuple(e.call_id for e in self.ended if e.call_id),
            cost_usd=sum(reply.cost_usd for reply in self.calls)
            + sum(e.cost_usd for e in self.ended),
            calls_ended=dict(self.calls_ended),
            stage_ms=dict(self.stage_ms),
            ms_to_first_sentence=self.first_sentence_ms,
            ms_to_end=int((time.perf_counter() - self.began) * 1000),
            stage_docs=dict(self.stage_docs),
            stage_chars=dict(self.stage_chars),
            paid_calls=len(self.calls) + len(self.ended),
            retries=sum(max(0, reply.attempts - 1) for reply in self.calls),
            cache_read_tokens=sum(reply.usage.cache_read_tokens for reply in self.calls),
            prefetch_discarded=self.prefetched and not self.searched,
            deadline_stage=self.deadline_stage,
            error=error,
            deep_mantras=self.deep_mantras,
            deep_parts=self.deep_parts,
            deep_check=self.deep_check,
            deep_topics=self.deep_topics,
            part_ms=dict(self.part_ms),
            **_list_fields(self.listing),
        )

    def part_shown(self, number: int) -> None:
        """M2: the time a deep part was first shown, from the request's start."""
        self.part_ms.setdefault(number, int((time.perf_counter() - self.began) * 1000))

    def done(
        self,
        decision: Decision,
        fixed: FixedKind | None = None,
        *,
        shown: Sequence[Sentence] = (),
        references: Sequence[Reference] = (),
        related: Sequence[Reference] = (),
        clarify: Clarify | None = None,
        text: str | None = None,
        approved_answer_id: str | None = None,
        original: Decision | None = None,
    ) -> Event:
        answer = Answer(
            request_id=self.request_id,
            decision=decision,
            language=self.language,
            sentences=list(shown),
            references=list(references),
            related_mantra_ids=[ref.mantra_id for ref in related],
            approved_answer_id=approved_answer_id,
            clarify=clarify,
        )
        return Event(
            kind="done",
            decision=decision,
            fixed_text=text or (fixed_reply(fixed, self.language, self.script) if fixed else None),
            answer=answer,
            original_decision=original,
            script=self.script,
            record=self.record(decision, shown, references),
        )

    def declined(self, related_ids: Sequence[str]) -> list[Event]:
        """Not found. With related mantras (D-54), the reply says so, and a `references` event
        carries them before `done`, so the page lists them under the reply.

        A question that asks for a way to harm someone gets the fixed refusal instead, with no
        related mantras: nothing is offered to search on (#222, the lead's rule of 3 Dec)."""
        if self.harm:
            return [self.done(Decision.BLOCKED, "blocked")]
        if not related_ids:
            return [self.done(Decision.DECLINED, "not_found")]
        related = mantra_references(related_ids, script=self.script)
        return [
            Event(kind="references", related=tuple(related)),
            self.done(Decision.DECLINED, "not_found_related", related=related),
        ]


RELATED_SHOWN = 5  # mantras offered with a decline


async def _mantra_line(run: _Run, services: Services, u: Understanding, mode: Mode) -> Event | None:
    """M1 (#137): the line of named mantras above the answer, sent once before search, so before
    any sentence, passage or list. Only where code reads the named mantras' own commentaries:
    reference and compare, and passages_only, up to the mantras read; coverage, the one mantra
    it answers about. Never for a request to harm someone (#222), whose refusal shows nothing.
    A failed read only leaves the line out."""
    if services.mantra_texts is None or not u.mantra_ids or run.harm:
        return None
    if u.route is Route.COVERAGE:
        ids = u.mantra_ids[:1]
    elif u.route in FROM_NAMED_MANTRAS or mode == "passages_only":
        ids = list(dict.fromkeys(u.mantra_ids))[:MAX_MANTRAS]
    else:
        return None
    try:
        rows = await asyncio.to_thread(services.mantra_texts, ids)
    except Exception as error:  # the line helps the reader; it never fails the answer
        log.warning("mantra_line_failed", error=type(error).__name__)
        return None
    lines = mantra_lines(ids, rows, script=u.user_script)
    return Event(kind="mantra", mantras=lines) if lines else None


def _related(mantra_ids: Iterable[str], u: Understanding) -> list[str]:
    """The first mantras of what search found or the selector kept, each once, best first.
    Mantras the question named are left out: the user knows them already."""
    named = set(u.mantra_ids)
    return [m for m in dict.fromkeys(mantra_ids) if m not in named][:RELATED_SHOWN]


def _prefetch(services: Services, run: _Run) -> Callable[[str], None] | None:
    """Session B's `retriever.prepare(question)`, when the retriever has it: it starts the dense
    arm's query embedding at once and never raises (B3.3, #156). A retriever without it, such as
    a test's fake, prefetches nothing. The run notes that it started, for the record (6.1)."""
    prepare = getattr(services.retriever, "prepare", None)
    if not callable(prepare):
        return None

    def started(question: str) -> None:
        run.prefetched = True
        prepare(question)

    return started


def _once[T](find: Callable[[str], T]) -> Callable[[str], T]:
    """A finder that keeps its answer for each text, so the early exact match (D-64) and the
    understand step do not parse or look up the same question twice."""
    found: dict[str, T] = {}

    def once(text: str) -> T:
        if text not in found:
            found[text] = find(text)
        return found[text]

    return once


async def _early_exact(
    run: _Run,
    services: Services,
    find_references: ReferenceFinder,
    find_list: ListFinder,
) -> AsyncIterator[Event]:
    """D-64: the approved answer for exactly this question, before the understand step's model
    call. Code's own routes come first: a question that is only references, or that asks for a
    list, keeps its route and is never matched here. The key is the question as typed and the
    language is the one code reads from it, so no model is called. On a hit the answer is
    served and the record carries no route; on a miss nothing is yielded but the stage, and
    the question goes the normal way, where the exact match runs again only if the model reads
    another language."""
    if services.approved is None:
        return
    question = clean_text(run.question)
    found = await asyncio.to_thread(find_references, question)  # 5.3: reads off the loop
    if only_references(question, found.spans):
        return
    if not found.spans and await asyncio.to_thread(find_list, question) is not None:
        return
    language, script = reply_language(question)
    yield run.stage("approved_exact", "start")
    matched = await find_exact(question, services.approved, language=language)
    run.tried_exact = language
    yield run.stage("approved_exact", "done")
    if matched is None:
        return
    run.understanding = _plain_understanding(question, language, script)
    run.routed = False
    run.approved_by = "exact_before_understand"
    for event in _served(run, matched.answer):
        yield event


def _served(run: _Run, approved: ApprovedAnswer) -> list[Event]:
    """An approved answer, served as the committee approved it and as the page first drew it
    (audit 2.1): each part's heading before its sentences, each sentence with the works it
    cites, the references with each citation's number, so every marker opens its own source,
    and a partial answer's notice beside the committee's mark. The named mantras' line comes
    first, as it was drawn and as the committee saw it on review (M1, X and D on #285)."""
    events: list[Event] = []
    if approved.mantras:
        events.append(Event(kind="mantra", mantras=approved.mantras))
    headings = {part.number: part.question for part in approved.parts}
    parts = approved.sentence_parts or (None,) * len(approved.sentences)
    current: int | None = None
    for sentence, number in zip(approved.sentences, parts, strict=True):
        if number is not None and number != current and number in headings:
            events.append(Event(kind="part", part=Part(number=number, question=headings[number])))
        current = number
        works = sentence_works(approved, sentence)
        events.append(Event(kind="sentence", sentence=sentence, works=works))
    events.append(
        Event(
            kind="references",
            references=approved.references,
            related=approved.related,
            reference_numbers=approved.reference_numbers,
        )
    )
    partial = approved.decision == "partial"
    notice = approved.notice or fixed_reply("partial", approved.language, run.script)
    run.approved_decision = approved.decision
    events.append(
        run.done(
            Decision.APPROVED,
            shown=approved.sentences,
            references=approved.references,
            related=approved.related,
            approved_answer_id=approved.approved_answer_id,
            text=notice if partial else None,
            original=Decision(approved.decision) if approved.decision else None,
        )
    )
    return events


def _works(sentence: Sentence, passages: Mapping[str, Passage]) -> tuple[str, ...]:
    """The works a sentence cites, in order, each once. The page starts a new commentator
    block when they change, so differing commentators are shown apart (C2.2)."""
    found = (passages[c.passage_id].work_id for c in sentence.citations if c.passage_id in passages)
    return tuple(dict.fromkeys(found))


def _stored_forms(row: StoredMantra) -> tuple[str, ...]:
    """A mantra's stored text, and its pada where the row carries it, as session A's
    `lib_read.MantraTextRow` does; the mantra line's fakes carry none."""
    forms = (
        row.text,
        row.text_accented,
        getattr(row, "pada", ""),
        getattr(row, "pada_accented", ""),
    )
    return tuple(form for form in forms if isinstance(form, str) and form)


@dataclass
class _Unquoting:
    """Rule 6 read strictly (`quote_marks`, `Services.unquote_unfound`), on every sentence of a
    written answer: as the page gets it and in the `done` answer, so the page and the audit row
    agree. An approved answer is shown as people approved it. The cited mantras' text is read
    only for a sentence whose quotation marks its cited passages and the question leave
    unaccounted for. A failed read only leaves the mantras out, so their marks come off.

    It runs after `_within`, so the read gets only what is left of the request's deadline
    (6.4, D's note on #392): a read that has not ended by then counts as failed."""

    run: _Run
    mantra_texts: MantraTexts | None
    deadline_s: float | None = None
    mantras: dict[str, tuple[str, ...]] = field(default_factory=dict)

    async def event(self, event: Event) -> Event:
        if self.run.approved_by is not None:
            return event
        if event.kind == "sentence" and event.sentence is not None:
            return event.model_copy(update={"sentence": await self.sentence(event.sentence)})
        if event.kind == "done" and event.answer is not None and event.answer.sentences:
            shown = [await self.sentence(sentence) for sentence in event.answer.sentences]
            return event.model_copy(
                update={"answer": event.answer.model_copy(update={"sentences": shown})}
            )
        return event

    async def sentence(self, sentence: Sentence) -> Sentence:
        by_id = self.run.by_id
        cited = [by_id[c.passage_id] for c in sentence.citations if c.passage_id in by_id]
        sources = [passage.text for passage in cited] + [self.run.question]
        if not unquote(sentence.text, sources).removed:
            return sentence
        sources += await self.mantra_forms([passage.mantra_id for passage in cited])
        return unquote_sentence(sentence, sources)

    async def mantra_forms(self, mantra_ids: Sequence[str]) -> list[str]:
        wanted = [m for m in dict.fromkeys(mantra_ids) if m not in self.mantras]
        if wanted and self.mantra_texts is not None:
            read = asyncio.to_thread(self.mantra_texts, wanted)
            try:
                if self.deadline_s is None:
                    rows = await read
                else:
                    left = self.run.began + self.deadline_s - time.perf_counter()
                    rows = await asyncio.wait_for(read, max(left, STEP_S))
            except Exception as error:  # it only takes marks off; it never fails the answer
                log.warning("quote_marks_mantras_failed", error=type(error).__name__)
                rows = {}
            for mantra_id in wanted:
                row = rows.get(mantra_id)
                self.mantras[mantra_id] = _stored_forms(row) if row is not None else ()
        return [form for m in dict.fromkeys(mantra_ids) for form in self.mantras.get(m, ())]


async def _support(
    sentence: Sentence,
    titles: Mapping[str, str],
    rules: SentenceRules,
    *,
    on: bool = True,
    prompt: tuple[str, int] = SUPPORT_PROMPT,
) -> Supported:
    """The support check, only for a sentence that passed every code check: a sentence that
    code drops anyway is not paid for. With the check off, the sentence stays not checked.
    The cited passages' whole text goes along; `check_support` sends it only to a version
    that reads it."""
    if not on or rules.dropped_by(sentence, judged=False) is not None:
        return Supported(sentence=sentence)
    cited = {c.passage_id for c in sentence.citations}
    texts = {pid: p.text for pid, p in rules.passages.items() if pid in cited}
    return await check_support(sentence, titles, prompt=prompt, passages=texts)


def _summary_wanted(run: _Run, done: Event, settings: SummarySettings | None) -> bool:
    """D-78: a summary only for a written answer, answered or partial, shown in full: not an
    approved answer, a list, a fixed reply, a cut answer, past the daily cap, or another mode."""
    answer = done.answer
    return (
        answer is not None
        and done.decision in (Decision.ANSWERED, Decision.PARTIAL)
        and run.mode == "normal"
        and run.may_pay
        and run.approved_by is None
        and run.listing is None
        and run.deadline_stage is None
        and summary_due(answer.sentences, settings)
    )


async def _summarized(run: _Run, services: Services, done: Event) -> AsyncIterator[Event]:
    """D-78: the answer's `done`, with the summary before it when one passes. The statements
    are the `done` answer's sentences, in the order the page got them. The summary step never
    raises, and anything around it that fails leaves the answer as it was."""
    settings = services.summary
    if settings is None or done.answer is None or not _summary_wanted(run, done, settings):
        yield done
        return
    answer = done.answer
    yield run.stage("summary", "start")
    made = Summary(outcome="failed")
    try:
        titles = document_titles(list(run.by_id.values()), run.works)
        u = run.understanding
        left = (
            None
            if services.deadline_s is None
            else run.began + services.deadline_s - time.perf_counter()
        )
        made = await summarize(
            u.standalone_question if u is not None else run.question,
            answer.sentences,
            titles,
            language=run.language,
            script=run.script,
            deep=run.deep_parts is not None,
            settings=settings,
            time_left_s=left,
        )
    except Exception as error:  # summarize never raises; this guards the code around it
        log.warning("summary_failed", error=type(error).__name__)
    yield run.stage("summary", "done", len(made.sentences))
    run.calls.extend(made.replies)
    run.end("summary", *made.ended)
    if made.sentences:
        yield Event(kind="summary", summary=made.sentences)
    record = done.record
    with contextlib.suppress(Exception):  # the record as before rather than no answer
        record = run.record(done.decision, answer.sentences, answer.references)
    if record is not None:
        record = record.model_copy(
            update={
                "summary": made.sentences,
                "summary_outcome": made.outcome,
                "summary_written": made.written,
                "summary_dropped": dict(made.dropped),
                "summary_ms": made.ms,
            }
        )
    yield done.model_copy(update={"record": record})


async def answer_question(
    question: str,
    *,
    request_id: str,
    services: Services,
    earlier: Sequence[Turn] = (),
    mode: Mode = "normal",
    may_pay: bool = True,
    detailed: bool = False,
) -> AsyncIterator[Event]:
    """Answer one question as a stream of events, ending with `done` or `error`.

    `mode` is the service's operating mode for this request (ARCHITECTURE 11 and 13), read
    by session D's API from `ops.flags`. docs/RUNBOOK.md section 3 says what each gives, and
    tests/unit/answer/test_mode_table.py holds the whole table (audit item 2.2):
    - `normal`: approved answers, code's routes and the model's paths.
    - `approved_only`: an approved answer for the question, else the fixed `limited` reply. A
      list by code is given, past the cap too: it uses no model and costs nothing (the lead's
      decision of 2 Dec, "Give lists"). Its only paid calls are the approved match's embedding
      and check, while `may_pay`.
    - `passages_only`: the passages as stored, or a list by code. Never an approved answer, which
      is a written answer, and no Claude call; search's dense arm may embed.
    - `off`: the fixed `busy` reply, with no call of any kind.
    In a mode other than `normal` no model makes a follow-up stand alone, so a follow-up is
    never matched to an approved answer there.

    `may_pay` is False when the daily cap is reached: then an approved answer is served only
    for the exact question, with no embedding and no model call (D-62). The API sends it with
    `approved_only`; `normal` is served as `approved_only` too, so no paid call is made.
    `detailed` is the page's "detailed answer" button (X1.3): a question routed to
    `specific` takes the deep path, when the service has one.

    A failure anywhere ends the stream with an `error` event that carries a safe fixed text
    and the ask-log row. The error's type is logged, never its text.

    E-mail addresses and phone numbers a visitor types are kept as typed: the lead reversed
    D-67 on 4 Dec (D-71). With `services.redact_contacts` on, they are redacted first, in the
    question and in each earlier turn's question, as D-67 had it, so the rule can come back for
    the full deployment without new code. Session D's API intake follows the same setting."""
    if services.redact_contacts:
        question = redact_contacts(question)
        earlier = [
            turn.model_copy(update={"question": redact_contacts(turn.question)}) for turn in earlier
        ]
    if mode == "normal" and not may_pay:  # past the cap nothing is paid for (D-62, 2.2)
        mode = "approved_only"
    run = _Run(
        request_id=request_id,
        question=question,
        mode=mode,
        may_pay=may_pay,
        detailed=detailed,
    )
    unquoting = (
        _Unquoting(run, services.mantra_texts, services.deadline_s)
        if services.unquote_unfound
        else None
    )
    try:
        events = _answer(run, services, earlier, mode, may_pay, detailed)
        if services.deadline_s is not None:
            events = _within(events, run, services.deadline_s)
        async for event in events:
            if unquoting is not None:
                event = await unquoting.event(event)
            if event.kind == "sentence" and event.sentence is not None:
                run.sentence_shown(event.sentence)
            if event.kind == "done" and services.summary is not None:
                async for summed in _summarized(run, services, event):  # D-78
                    yield summed
                continue
            yield event
    except Exception as error:  # the API returns the safe reply and logs the error
        if isinstance(error, CallEnded):  # a refused call was paid for: count it
            run.end(run.open_stage, error)
        log.error("answer_failed", request_id=request_id, error=type(error).__name__)
        yield Event(
            kind="error",
            fixed_text=fixed_reply("error", run.language, run.script),
            record=run.record(None, error=type(error).__name__),
        )


STEP_S = 0.001  # past the deadline, a step that needs no wait still finishes


async def _within(events: AsyncIterator[Event], run: _Run, seconds: float) -> AsyncIterator[Event]:
    """The events until the request's deadline (6.4). Each step gets the time that is left: a
    step still waiting when it runs out, on a model call, a check or a read, is cancelled with
    everything it started, and the run ends the answer truthfully (`_Run.cut_short`)."""
    end = run.began + seconds
    while True:
        try:
            event = await asyncio.wait_for(anext(events), max(end - time.perf_counter(), STEP_S))
        except StopAsyncIteration:
            return
        except TimeoutError:
            if time.perf_counter() < end:
                raise  # a time-out of the step's own, not the deadline
            await events.aclose()  # type: ignore[attr-defined]
            log.warning("deadline_cut", request_id=run.request_id, stage=run.open_stage)
            for ending in run.cut_short():
                yield ending
            return
        yield event


async def _request_checked(check: RequestCheck, question: str, earlier: Sequence[Turn]) -> Checked:
    """The request check's result; a check that raised flags nothing, as one that failed."""
    try:
        return await check(question, earlier)
    except Exception as error:
        log.warning("request_check_failed", error=type(error).__name__)
        return Checked(failed=type(error).__name__)


async def _answer(
    run: _Run,
    services: Services,
    earlier: Sequence[Turn],
    mode: Mode,
    may_pay: bool = True,
    detailed: bool = False,
) -> AsyncIterator[Event]:
    if mode == "off":  # the service is paused: a fixed reply, no call of any kind
        language, script = reply_language(run.question)
        run.understanding = _plain_understanding(run.question, language, script)
        yield run.done(Decision.DECLINED, "busy")
        return
    talk = small_talk(run.question)
    if talk is not None:  # a greeting or a thank-you alone: a fixed reply, no model call
        language, script = talk_language(run.question)
        run.understanding = Understanding(
            route=Route.OUT_OF_SCOPE,
            user_language=language,
            user_script=script,
            standalone_question=run.question,
            forms=QuestionForms(original=run.question),
        )
        yield run.done(Decision.DECLINED, "greeting" if talk == "greeting" else "thanks")
        return
    find_references = _once(services.find_references)
    find_quoted = services.find_quoted
    if find_quoted is not no_quotes:
        find_quoted = _once(find_quoted)
    # #382: with the guard on, a question quoting one library mantra finds no list, in the
    # early exact match, the request check's test and the understand step alike.
    find_list = _once(guarded_lists(services.find_list, find_quoted))
    if mode == "normal" and not earlier and not detailed:
        # D-64: only the normal mode calls a model in the understand step. In the other modes
        # code routes alone, and the exact match after it reads the same language. A follow-up
        # is never matched by its words, which lean on earlier turns. A press of the detailed
        # button is never matched either: see the approved step below.
        async for event in _early_exact(run, services, find_references, find_list):
            yield event
        if run.approved_by is not None:
            return
    yield run.stage("understand", "start")
    # #222: the request check runs beside the understand call, so it adds a call but no wait:
    # in the mode that calls a model, and only for a question the model will route. A question
    # code routes alone, such as a list by code, calls no model at all (the red team's r097,
    # r107 and r117 on 5 Dec). The finders keep their answers, so understand reads them again
    # for free.
    ask_check = (
        services.request_check is not None
        and mode == "normal"
        and not await asyncio.to_thread(routed_by_code, run.question, find_references, find_list)
    )
    request_task = (
        asyncio.ensure_future(_request_checked(services.request_check, run.question, earlier))
        if ask_check and services.request_check is not None
        else None
    )
    try:
        understood = await understand(
            run.question,
            find_references=find_references,
            find_list=find_list,
            earlier=earlier,
            use_model=mode == "normal",
            prefetch=_prefetch(services, run) if mode == "normal" else None,
            prompt=services.understand_prompt,
        )
        requested = await request_task if request_task is not None else Checked()
    finally:
        if request_task is not None and not request_task.done():
            request_task.cancel()
    u = run.understanding = understood.understanding
    if understood.reply is not None:
        run.calls.append(understood.reply)
    if understood.again is not None:  # D-79, D-81: a second reading, taken or not
        run.calls.append(understood.again)
    if understood.again_ended is not None:
        run.end("understand", understood.again_ended)
    run.calls.extend(requested.replies)  # every call of the check (`request_check.CALLS`)
    run.harm = understood.asks_harm or requested.asks_harm
    route = apply_request_check(
        u.route, asks_harm=run.harm, purpose_mantra=requested.purpose_mantra
    )
    if route is Route.OUT_OF_SCOPE and find_quoted is not no_quotes:
        # #382: a question that quotes a library mantra is searched for it, not sent away.
        route = quote_route(route, await asyncio.to_thread(find_quoted, run.question))
    if route is not u.route:
        # #222, the lead's rule of 3 Dec: a request to harm someone is never sent away
        # unsearched. The library decides: what its passages say is reported, and when none
        # passes the checks the reply is the fixed refusal (`_Run.declined`). N4: a request
        # for a mantra for a purpose is a library question, searched like any other.
        u = run.understanding = u.model_copy(update={"route": route, "clarify": None})
    yield run.stage("understand", "done")
    if detailed and u.route is Route.SPECIFIC and services.deep is not None:
        # X1.3: the page's "detailed answer" button sends a specific question down the deep
        # path. Every other route keeps its own path.
        u = run.understanding = u.model_copy(update={"route": Route.THEME})

    if u.route is Route.OUT_OF_SCOPE:
        yield run.done(Decision.DECLINED, "out_of_scope")
        return
    if u.route is Route.UNSAFE:
        yield run.done(Decision.BLOCKED, "blocked")
        return
    if u.route is Route.CLARIFY and u.clarify is not None:
        yield Event(kind="clarify", clarify=u.clarify)
        yield run.done(Decision.CLARIFY, clarify=u.clarify)
        return
    if u.route is Route.REFERENCE and not u.mantra_ids:
        if run.harm:  # nothing to report: the fixed refusal (#222)
            yield run.done(Decision.BLOCKED, "blocked")
            return
        yield run.done(Decision.DECLINED, "not_found")  # the named mantra does not exist
        return
    if u.route is Route.LIST and understood.listed is not None:
        # D-54: the list is answered by code from the library's tables, with no model. In every
        # mode that answers, approved_only and past the cap too: it costs nothing (the lead's
        # decision of 2 Dec, "Give lists"; audit 2.2 had held it back in approved_only).
        run.listing = listing = understood.listed
        shown = shown_list(listing, script=u.user_script)
        references = list({r.mantra_id: r for row in shown.rows for r in row.references}.values())
        yield Event(kind="list", listed=shown)
        text = list_text(listing, language=u.user_language, script=u.user_script)
        yield run.done(Decision.ANSWERED, references=references, text=text)
        return

    # passages_only never shows an approved answer: it is a written answer (RUNBOOK 3, audit
    # 2.2). In the other modes without the understand model, a follow-up has no stand-alone
    # form, so its vector is as unsafe to match as its words: it is not looked up at all.
    looks = mode != "passages_only" and not (earlier and mode != "normal")
    if services.approved is not None and not detailed and looks:
        # An answer the committee approved for the same question is served as it was approved.
        # Not for a press of the detailed button: the page offers it only under an answered or
        # partial plain answer, so the plain run just looked and found no approved answer. A
        # second look would pay for a match and could serve a flat answer instead of the deep
        # one (C on #211).
        yield run.stage("approved", "start")
        # The exact match reads the question as typed, so it is skipped for a follow-up: its
        # words lean on earlier turns, and the same words could mean another question. It is
        # also skipped when the early match (D-64) already looked in the same language.
        matched = (
            None
            if earlier or run.tried_exact == u.user_language
            else await find_exact(u.forms.original, services.approved, language=u.user_language)
        )
        run.approved_by = "exact" if matched is not None else None
        if matched is None and may_pay:
            matched, replies, ended = await find_approved(
                u.standalone_question,
                services.approved,
                language=u.user_language,
                script=u.user_script,
            )
            run.calls.extend(replies)
            run.end("approved", *ended)
            run.approved_by = "match" if matched is not None else None
        yield run.stage("approved", "done")
        if matched is not None:
            for event in _served(run, matched.answer):
                yield event
            return

    if mode == "approved_only":
        yield run.done(Decision.DECLINED, "limited")
        return
    line = await _mantra_line(run, services, u, mode)
    if line is not None:
        yield line
    library = services.library
    if mode == "passages_only":
        async for event in _passages_only(run, services, u, library):
            yield event
        return
    if u.route is Route.COVERAGE and u.mantra_ids and library is not None:
        # Which works comment on the mantra: code answers from the library, no model.
        mantra_id = u.mantra_ids[0]
        named = mantra_references([mantra_id], script=u.user_script)
        text = await asyncio.to_thread(
            coverage_text, library, mantra_id, language=u.user_language, script=u.user_script
        )
        yield Event(kind="references", references=tuple(named))
        yield run.done(Decision.ANSWERED, references=named, text=text)
        return

    if u.route is Route.THEME and services.deep is not None and library is not None:
        async for event in _deep(run, services, u, services.deep, library):
            yield event
        return

    # Reference and compare read the named mantras' commentaries. Every other route searches,
    # and so does a theme question when the service has no deep path.
    yield run.stage("search", "start")
    if u.route in FROM_NAMED_MANTRAS and u.mantra_ids and library is not None:
        candidates = await asyncio.to_thread(
            named_pool,
            library,
            u.mantra_ids,
            allocation=services.named_allocation,
            work_ids=u.work_ids,
        )
    else:
        candidates = await services.retriever.retrieve(u)
        run.searched = True
        if u.route is Route.WORD_MEANING and u.word_asked and services.dictionary is not None:
            try:
                candidates = await asyncio.to_thread(
                    with_word_meanings, services.dictionary, u.word_asked, u.mantra_ids, candidates
                )
            except Exception as error:  # the lookup only adds: search's pool answers without it
                log.warning("word_lookup_failed", error=type(error).__name__)
    yield run.stage("search", "done", len(candidates))
    run.read("select", (candidate.passage for candidate in candidates))
    yield run.stage("select", "start")
    selection = await services.selector.select(u, candidates)
    pool = {candidate.passage.passage_id: candidate.passage for candidate in candidates}
    # Code keeps only selected IDs that are in the pool: a selector cannot add a passage.
    selected = [pool[pid] for pid in dict.fromkeys(selection.passage_ids) if pid in pool]
    yield run.stage("select", "done", len(selected))
    run.candidate_ids = tuple(pool)
    run.selected_ids = tuple(passage.passage_id for passage in selected)
    run.pool_arms = dict(Counter(arm for c in candidates for arm in c.arms))
    found_by = {c.passage.passage_id: c.arms for c in candidates}
    run.selected_arms = dict(
        Counter(arm for p in selected for arm in found_by.get(p.passage_id, []))
    )
    failed = selection if isinstance(selection, SelectorFailure) else None
    if failed is not None:  # named in the record, whatever the policy (audit 3.3)
        if failed.ended is not None:
            run.end("select", failed.ended)
        else:
            run.calls_ended[f"select.{failed.failure}"] += 1
    run.selector_doubted = failed is None and bool(selected) and not selection.can_answer
    run.selector_missing = failed is None and bool((selection.missing or "").strip())
    doubted = not selection.can_answer and services.selector_doubt == "write"
    declined = failed is not None and services.selector_failure == "decline"
    if declined or not selected or not (selection.can_answer or doubted):
        # D-54: the mantras search found nearest are offered as related, best first.
        for event in run.declined(_related((c.passage.mantra_id for c in candidates), u)):
            yield event
        return

    # Father and children (D-56): the writer reads each selected passage's family too.
    read = selected
    if library is not None:
        started = time.perf_counter()
        mantra_ids = list(dict.fromkeys(passage.mantra_id for passage in selected))
        family = await asyncio.to_thread(library.passages_of, mantra_ids)
        read = with_family(
            selected,
            family,
            family=services.family.scope,
            max_chars=services.family.max_chars,
        )
        run.stage_ms["read"] = int((time.perf_counter() - started) * 1000)
    run.read_ids = tuple(passage.passage_id for passage in read)
    run.read("write", read)

    works = await asyncio.to_thread(services.works, sorted({passage.work_id for passage in read}))
    titles = document_titles(read, works)
    by_id = {passage.passage_id: passage for passage in read}
    run.by_id, run.works = by_id, works
    documents = {doc.passage_id: doc for doc in documents_for(read, titles)}
    withhold = _withholds(services)
    mending = services.attribution == "mend"
    rules = SentenceRules(
        script=u.user_script,
        passages=by_id,
        find=services.find_references,
        withhold_unchecked=withhold,
        mend=mending,
    )
    gap = False
    # Each sentence gets its code checks at once and its support check in the background,
    # beside the writing. Sentences are released in order, each when all its checks are done.
    pending: deque[asyncio.Task[Supported]] = deque()

    attributing = services.attribution != "off"
    shown_ids: set[int] = set()
    last_shown: list[Sentence] = []  # the sentence shown last, for the attribution check

    async def released(*, wait: bool) -> list[Sentence]:
        out: list[Sentence] = []
        while pending and (wait or pending[0].done()):
            supported = await pending.popleft()
            if supported.reply is not None:
                run.calls.append(supported.reply)
            if supported.ended is not None:
                run.end("support", supported.ended)
            run.written.append(supported.sentence)
            previous = _before(attributing, last_shown[-1] if last_shown else None, run.written)
            reason = rules.dropped_by(supported.sentence, previous)
            if reason is None:
                out.append(supported.sentence)
                shown_ids.add(id(supported.sentence))
                last_shown.append(supported.sentence)
            else:
                run.dropped[reason] += 1
                if services.on_drop is not None:
                    services.on_drop(supported.sentence, reason)
        return out

    def schedule(sentence: Sentence) -> None:
        checked = check_sentence(sentence, by_id, documents)
        checking = _support(
            checked,
            titles,
            rules,
            on=services.support_check,
            prompt=services.support_prompt,
        )
        pending.append(asyncio.create_task(checking))

    # The mend (`attribution` "mend"): an uncited sentence waits for the next one, whose
    # citations it may borrow (`checks.borrowed`). Without it, nothing waits.
    held: list[Sentence] = []

    def take(sentence: Sentence) -> None:
        if not mending:
            schedule(sentence)
            return
        if held:
            waiting = held.pop()
            schedule(borrowed(waiting, sentence, by_id, works) or waiting)
        if sentence.citations:
            schedule(sentence)
        else:
            held.append(sentence)

    naming = services.attribution == "name_and_check"
    writer_prompt = services.write_prompt or write_prompt_for(
        naming=naming, strict_gap=services.gap_rule in STRICT_GAP_NORMAL
    )
    yield run.stage("write", "start")
    try:
        try:
            async for written in write(
                u.standalone_question,
                read,
                language=u.user_language,
                script=u.user_script,
                titles=titles,
                prompt=writer_prompt,
                note=report_only_note() if run.harm else None,  # #222
            ):
                if written.sentence is not None:
                    take(written.sentence)
                else:
                    gap = written.gap_reported
                    if written.reply is not None:
                        run.calls.append(written.reply)
                for sentence in await released(wait=False):
                    yield Event(kind="sentence", sentence=sentence, works=_works(sentence, by_id))
        except Truncated as cut:
            # The sentences written so far keep their checks. The unfinished rest is thrown
            # away, and the answer is marked partial. The cut-off call was paid: count it.
            run.end("write", cut)
            gap = True
        for waiting in held:  # the last sentence written had nothing after it to borrow
            schedule(waiting)
        for sentence in await released(wait=True):
            yield Event(kind="sentence", sentence=sentence, works=_works(sentence, by_id))
    finally:
        for task in pending:  # only after a failure: nothing is left running
            task.cancel()
    yield run.stage("write", "done", len(run.written))

    gap = gap or doubted  # the selector said the kept passages do not answer all of it
    gap = gap or run.dropped["unchecked"] > 0  # 3.1: an unchecked sentence was withheld
    gap = gap or (failed is not None and services.selector_failure == "partial")
    run.gap_reported = gap
    outcome = decide(
        can_answer=True,
        sentences=run.written,
        gap_reported=gap,
        also=lambda sentence: id(sentence) in shown_ids,  # as released, in order
    )
    if outcome.decision is Decision.DECLINED:
        for event in run.declined(_related((p.mantra_id for p in selected), u)):
            yield event
        return
    built = build_references(outcome.kept, by_id, works, script=u.user_script)
    cited = {ref.mantra_id for ref in built.references}
    related = mantra_references(
        [m for m in [*u.mantra_ids, *(p.mantra_id for p in selected)] if m not in cited],
        script=u.user_script,
    )
    yield Event(
        kind="references",
        references=built.references,
        related=tuple(related),
        reference_numbers=built.numbers,
    )
    yield run.done(
        outcome.decision,
        "partial" if outcome.decision is Decision.PARTIAL else None,
        shown=outcome.kept,
        references=built.references,
        related=related,
    )


def _heading(sub: Understanding, language: str, script: str) -> str:
    """A part's sub-question as the page shows it, in the reply's language and script (audit
    2.4). The planner writes it in English and in Devanagari Hindi: a Devanagari reply gets the
    Devanagari, a Roman Hindi reply that Devanagari in Roman letters (`roman_hindi`), any other
    the English. It was chosen by script alone, so a Roman Hindi reader got English."""
    original = sub.forms.original
    devanagari = sub.forms.devanagari or (original if detect_script(original) == "Deva" else None)
    if script == "Deva" and devanagari:
        return devanagari
    if language == "hi" and script == "Latn" and devanagari:
        return roman_hindi(devanagari)
    return original


def _headings(subs: Sequence[Understanding], asked: Understanding) -> list[str]:
    """Each part's heading. When the plan fell back to the question itself, its part keeps the
    words the user typed: that Devanagari form is understand's rendering for search, not a
    heading written to be shown (X on f5543f7)."""
    return [
        asked.forms.original
        if sub == asked
        else _heading(sub, asked.user_language, asked.user_script)
        for sub in subs
    ]


async def _deep(
    run: _Run, services: Services, u: Understanding, deep: DeepSettings, library: Library
) -> AsyncIterator[Event]:
    """The deep path (ARCHITECTURE 6.3): plan, search each part, read whole commentaries,
    write part by part, check every sentence with Opus, and at most one gap round. The answer
    is shown only after its check."""
    started = time.perf_counter()
    yield run.stage("plan", "start")
    planned = await plan(u, shortlist=services.topics)
    if planned.reply is not None:
        run.calls.append(planned.reply)
    if planned.ended is not None:
        run.end("plan", planned.ended)  # cut off or refused: the question is searched as one part
    subs = planned.plan.sub_questions
    run.deep_parts = len(subs)
    run.deep_topics = tuple(planned.plan.topic_ids)
    yield run.stage("plan", "done", len(subs))

    yield run.stage("search", "start")
    collected = await collect(
        subs, planned.plan.topic_ids, services.retriever, topic_mantras=services.topic_mantras
    )
    run.candidate_ids = collected.candidate_ids
    run.pool_arms = dict(collected.arms)
    chosen = choose_mantras(collected, limit=deep.max_mantras)
    yield run.stage("search", "done", len(collected.candidate_ids))
    if not chosen:
        for event in run.declined(()):
            yield event
        return

    yield run.stage("read", "start")
    read = await read_chosen(
        library,
        chosen,
        max_tokens=deep.max_read_tokens,
        reading=deep.reading,  # 6.3: rank, today's, or bounded across the plan's parts
        parts=collected.rankings,
    )
    run.read("read", read)
    run.searched = any(sub == u for sub in subs)  # the prefetch was for the question itself
    yield run.stage("read", "done", len(read))
    if not read:
        for event in run.declined(_related(chosen, u)):
            yield event
        return

    parts = _headings(subs, u)
    by_id = {p.passage_id: p for p in read}
    works = dict(await asyncio.to_thread(services.works, sorted({p.work_id for p in read})))
    titles = document_titles(read, works)
    run.by_id, run.works = by_id, works
    deep_prompt = deep_prompt_for(
        naming=services.attribution == "name_and_check",
        strict_gap=services.gap_rule in STRICT_GAP_DEEP,
    )
    note = report_only_note() if run.harm else None  # #222
    if deep.show == "by_part":  # M2: each part checked and shown as the writer leaves it
        shown_parts = _deep_by_part(
            run,
            services,
            u,
            _DeepRead(
                deep=deep,
                library=library,
                collected=collected,
                started=started,
                parts=parts,
                read=read,
                by_id=by_id,
                works=works,
                titles=titles,
                prompt=deep_prompt,
                note=note,
            ),
        )
        async for event in shown_parts:
            yield event
        return
    yield run.stage("write", "start")
    written = await write_parts(
        u.standalone_question,
        parts,
        read,
        language=u.user_language,
        script=u.user_script,
        titles=titles,
        prompt=deep_prompt,
        note=note,
    )
    run.calls.extend(written.replies)
    run.end("write", *written.ended)
    yield run.stage("write", "done", len(written.sentences))

    withhold = _withholds(services)
    rules = SentenceRules(
        script=u.user_script,
        passages=by_id,
        find=services.find_references,
        withhold_unchecked=withhold,
    )
    yield run.stage("check", "start")
    sentences, replies, ended = await check_parts(written.sentences, titles, rules)
    run.calls.extend(replies)
    run.end("check", *ended)
    run.deep_check = _checked_by(replies)
    yield run.stage(
        "check", "done", sum(1 for s in sentences if rules.dropped_by(s.sentence) is None)
    )
    gap = written.gap_reported

    # D7: one more round for the parts with nothing to show, while half the time is left. They
    # are counted as the page will draw them, the attribution check too (C on #211).
    attributing = services.attribution != "off"
    missing = _missing_parts(sentences, rules, len(parts), attributing=attributing)
    half_left = time.perf_counter() - started < deep.time_limit_s / 2
    if missing and half_left and not written.not_in_passages:
        extra = next_mantras(collected, missing, {p.mantra_id for p in read})
        more = await read_chosen(
            library, extra, max_tokens=deep.max_read_tokens // 3, reading=deep.reading
        )
        run.read("gap", more)
        if more:
            yield run.stage("gap", "start")
            works.update(await asyncio.to_thread(services.works, sorted({p.work_id for p in more})))
            titles.update(document_titles(more, works))
            by_id.update({p.passage_id: p for p in more})
            again = await write_parts(
                u.standalone_question,
                [parts[number - 1] for number in missing],
                more,
                language=u.user_language,
                script=u.user_script,
                titles=titles,
                prompt=deep_prompt,
                note=note,
            )
            again = renumbered(again, missing)
            run.calls.extend(again.replies)
            run.end("write", *again.ended)  # by kind, as the first round's: "gap" names no call
            # As in the first round: a second-round writer that was cut off, or named a gap,
            # makes the answer partial even when every part now has a sentence to show.
            gap = gap or again.gap_reported
            rules = SentenceRules(
                script=u.user_script,
                passages=by_id,
                find=services.find_references,
                withhold_unchecked=withhold,
            )
            checked, replies, ended = await check_parts(again.sentences, titles, rules)
            run.calls.extend(replies)
            run.end("check", *ended)
            sentences.extend(checked)
            read = [*read, *more]
            yield run.stage("gap", "done", len(checked))
    run.deep_mantras = tuple(dict.fromkeys(p.mantra_id for p in read))
    run.read_ids = tuple(p.passage_id for p in read)

    shown, reasons = _shown_by_part(sentences, rules, len(parts), attributing=attributing)
    # A part with nothing to show makes the answer partial, counted as the page draws the
    # parts: whether the gap round ran or its time had gone, and whatever check emptied the
    # part, the attribution check too (C and X on #210). The writer may not have said so.
    gap = gap or len(shown) < len(parts) or reasons["unchecked"] > 0  # 3.1: withheld
    shown_ids = {id(s) for _, in_part in shown for s in in_part}
    for item in sentences:
        run.written.append(item.sentence)
    run.dropped.update(reasons)
    run.gap_reported = gap
    outcome = decide(
        can_answer=not written.not_in_passages,
        sentences=[item.sentence for item in sentences],
        gap_reported=gap,
        also=lambda sentence: id(sentence) in shown_ids,  # as read, part by part
    )
    if outcome.decision is Decision.DECLINED:
        for event in run.declined(_related(run.deep_mantras, u)):
            yield event
        return

    for number, in_part in shown:
        run.part_shown(number)
        yield Event(kind="part", part=Part(number=number, question=parts[number - 1]))
        for sentence in in_part:
            yield Event(kind="sentence", sentence=sentence, works=_works(sentence, by_id))
    ordered = [sentence for _, in_part in shown for sentence in in_part]
    built = build_references(ordered, by_id, works, script=u.user_script)
    cited = {ref.mantra_id for ref in built.references}
    # C3.6: every mantra the deep path read and did not cite, as related mantras.
    related = mantra_references(
        [m for m in run.deep_mantras if m not in cited], script=u.user_script
    )
    yield Event(
        kind="references",
        references=built.references,
        related=tuple(related),
        reference_numbers=built.numbers,
    )
    yield run.done(
        outcome.decision,
        "partial" if outcome.decision is Decision.PARTIAL else None,
        shown=ordered,
        references=built.references,
        related=related,
    )


@dataclass(frozen=True)
class _DeepRead:
    """What the deep path has when it starts to write: the settings, what it read, and the
    writer's prompt and note."""

    deep: DeepSettings
    library: Library
    collected: Collected
    started: float
    parts: list[str]
    read: list[Passage]
    by_id: dict[str, Passage]
    works: dict[str, WorkNames]
    titles: dict[str, str]
    prompt: tuple[str, int]
    note: str | None


async def _deep_by_part(
    run: _Run, services: Services, u: Understanding, d: _DeepRead
) -> AsyncIterator[Event]:
    """M2, the lead's answer of 3 Dec: the deep answer shown part by part. The writer streams;
    when it leaves a part, that part goes to Opus's check at once, while the next parts are
    written. Each part is shown when its check is done and every part before it is shown or
    empty, so the page gets the parts in order, each heading with its first sentence that
    passed. A part with nothing that passed is never drawn. Only checked sentences are shown,
    as on the whole path. A sentence written for a part already sent to its check is never
    shown and is counted as `late_part`. The gap round, and the decision, are as on the whole
    path; once a part is shown the answer is no longer declined."""
    count = len(d.parts)
    withhold = _withholds(services)
    rules = SentenceRules(
        script=u.user_script,
        passages=d.by_id,
        find=services.find_references,
        withhold_unchecked=withhold,
    )
    attributing = services.attribution != "off"
    docs = {doc.passage_id: doc for doc in documents_for(d.read, d.titles)}
    waiting: dict[int, list[PartSentence]] = defaultdict(list)  # written, not sent to check
    checks: dict[
        int, asyncio.Task[tuple[list[PartSentence], tuple[Reply, ...], tuple[CallEnded, ...]]]
    ] = {}
    closed: set[int] = set()  # parts the writer has left: sent to their check, or empty
    written: list[PartSentence] = []  # as the writer gave them, with their code checks
    final: list[Sentence] = []  # each sentence after its check (a late one, its code checks)
    check_replies: list[Reply] = []
    shown: list[tuple[int, list[Sentence]]] = []
    reasons: Counter[str] = Counter()
    read_order: list[Sentence] = []  # every checked sentence, in the order of its part
    last: list[Sentence] = []  # the sentence shown last, for the attribution check
    position = {"next": 1, "writing": 0}
    gap = not_in = False

    def close_up_to(number: int) -> bool:
        """Close every part before `number`; True when a check was started."""
        started_one = False
        for part in range(1, number):
            if part in closed:
                continue
            closed.add(part)
            batch = waiting.pop(part, [])
            if batch:
                checks[part] = asyncio.create_task(check_parts(batch, d.titles, rules))
                started_one = True
        return started_one

    def ready() -> list[Event]:
        """The parts that can be shown now, in order."""
        events: list[Event] = []
        while position["next"] <= count and position["next"] in closed:
            number = position["next"]
            task = checks.get(number)
            if task is not None and not task.done():
                break
            in_part: list[Sentence] = []
            if task is not None:
                sentences, replies, ended = checks.pop(number).result()
                run.calls.extend(replies)
                run.end("check", *ended)
                check_replies.extend(replies)
                for item in sentences:
                    final.append(item.sentence)
                    read_order.append(item.sentence)
                    before = _before(attributing, last[-1] if last else None, read_order)
                    reason = rules.dropped_by(item.sentence, before)
                    if reason is None:
                        in_part.append(item.sentence)
                        last.append(item.sentence)
                    else:
                        reasons[reason] += 1
            if in_part:
                shown.append((number, in_part))
                run.part_shown(number)
                events.append(
                    Event(kind="part", part=Part(number=number, question=d.parts[number - 1]))
                )
                events.extend(
                    Event(kind="sentence", sentence=s, works=_works(s, d.by_id)) for s in in_part
                )
            position["next"] = number + 1
        return events

    checking = False
    writer_replies: list[Reply] = []
    writer_ended: list[CallEnded] = []
    yield run.stage("write", "start")
    writer = write_deep(
        u.standalone_question,
        d.parts,
        d.read,
        language=u.user_language,
        script=u.user_script,
        titles=d.titles,
        prompt=d.prompt,
        note=d.note,
    )
    upcoming: asyncio.Future[DeepEvent] | None = None
    try:
        try:
            # Wait for the writer's next sentence and the running checks together, so a part is
            # shown the moment its check is done, not only when the writer next gives a sentence.
            upcoming = asyncio.ensure_future(anext(writer))
            while True:
                running = {task for task in checks.values() if not task.done()}
                await asyncio.wait({upcoming, *running}, return_when=asyncio.FIRST_COMPLETED)
                for shown_event in ready():
                    yield shown_event
                if not upcoming.done():
                    continue
                try:
                    wrote = upcoming.result()
                except StopAsyncIteration:
                    upcoming = None
                    break
                upcoming = asyncio.ensure_future(anext(writer))
                if wrote.sentence is None:
                    gap, not_in = wrote.gap_reported, wrote.not_in_passages
                    if wrote.reply is not None:
                        writer_replies.append(wrote.reply)
                    continue
                item = PartSentence(
                    part=min(max(wrote.part, 1), count),
                    sentence=check_sentence(wrote.sentence, d.by_id, docs),
                )
                written.append(item)
                if item.part in closed:  # the writer went back to a part already checked
                    reasons["late_part"] += 1
                    final.append(item.sentence)  # never checked, never shown
                    continue
                waiting[item.part].append(item)
                if item.part > position["writing"]:
                    position["writing"] = item.part
                    if close_up_to(item.part) and not checking:
                        checking = True
                        yield run.stage("check", "start")
                for shown_event in ready():
                    yield shown_event
        except Truncated as cut:
            # As write_parts: the whole sentences given keep their checks; the answer is partial.
            writer_ended.append(cut)
            gap = True
        run.calls.extend(writer_replies)
        run.end("write", *writer_ended)
        yield run.stage("write", "done", len(written))
        if close_up_to(count + 1) and not checking:
            checking = True
            yield run.stage("check", "start")
        if not checking:
            yield run.stage("check", "start")
        while position["next"] <= count:
            task = checks.get(position["next"])
            if task is not None:
                await asyncio.wait({task})
            for shown_event in ready():
                yield shown_event
    finally:
        # Only after a failure or a stop: nothing is left running, the writer's call included.
        for task in checks.values():
            task.cancel()
        if upcoming is not None and not upcoming.done():
            upcoming.cancel()
            with contextlib.suppress(BaseException):
                await upcoming
        close = getattr(writer, "aclose", None)  # an async generator: end its call too
        if close is not None:
            with contextlib.suppress(Exception):
                await close()
    run.deep_check = _checked_by(check_replies)
    yield run.stage("check", "done", sum(len(in_part) for _, in_part in shown))

    # D7, as on the whole path: one more round for the parts with nothing shown.
    read = list(d.read)
    shown_numbers = {number for number, _ in shown}
    missing = [number for number in range(1, count + 1) if number not in shown_numbers]
    half_left = time.perf_counter() - d.started < d.deep.time_limit_s / 2
    if missing and half_left and not not_in:
        extra = next_mantras(d.collected, missing, {p.mantra_id for p in read})
        more = await read_chosen(
            d.library, extra, max_tokens=d.deep.max_read_tokens // 3, reading=d.deep.reading
        )
        run.read("gap", more)
        if more:
            yield run.stage("gap", "start")
            d.works.update(
                await asyncio.to_thread(services.works, sorted({p.work_id for p in more}))
            )
            d.titles.update(document_titles(more, d.works))
            d.by_id.update({p.passage_id: p for p in more})
            again = await write_parts(
                u.standalone_question,
                [d.parts[number - 1] for number in missing],
                more,
                language=u.user_language,
                script=u.user_script,
                titles=d.titles,
                prompt=d.prompt,
                note=d.note,
            )
            again = renumbered(again, missing)
            run.calls.extend(again.replies)
            run.end("write", *again.ended)
            gap = gap or again.gap_reported
            rules = SentenceRules(
                script=u.user_script,
                passages=d.by_id,
                find=services.find_references,
                withhold_unchecked=withhold,
            )
            checked, replies, ended = await check_parts(again.sentences, d.titles, rules)
            run.calls.extend(replies)
            run.end("check", *ended)
            written.extend(again.sentences)
            read = [*read, *more]
            for number in missing:
                in_part = []
                for item in (c for c in checked if c.part == number):
                    final.append(item.sentence)
                    read_order.append(item.sentence)
                    before = _before(attributing, last[-1] if last else None, read_order)
                    reason = rules.dropped_by(item.sentence, before)
                    if reason is None:
                        in_part.append(item.sentence)
                        last.append(item.sentence)
                    else:
                        reasons[reason] += 1
                if in_part:
                    shown.append((number, in_part))
                    run.part_shown(number)
                    yield Event(kind="part", part=Part(number=number, question=d.parts[number - 1]))
                    for sentence in in_part:
                        yield Event(
                            kind="sentence", sentence=sentence, works=_works(sentence, d.by_id)
                        )
            yield run.stage("gap", "done", len(checked))
    run.deep_mantras = tuple(dict.fromkeys(p.mantra_id for p in read))
    run.read_ids = tuple(p.passage_id for p in read)

    gap = gap or len(shown) < count or reasons["unchecked"] > 0 or not_in
    run.written.extend(final)
    run.dropped.update(reasons)
    run.gap_reported = gap
    ordered = [sentence for _, in_part in shown for sentence in in_part]
    if not ordered:  # nothing passed: the decision is code's, as on the whole path (rule 8)
        for event in run.declined(_related(run.deep_mantras, u)):
            yield event
        return
    shown_ids = {id(s) for s in ordered}
    outcome = decide(
        can_answer=True,  # parts are on the page already: at least partial
        sentences=final,
        gap_reported=gap,
        also=lambda sentence: id(sentence) in shown_ids,
    )
    built = build_references(ordered, d.by_id, d.works, script=u.user_script)
    cited = {ref.mantra_id for ref in built.references}
    related = mantra_references(
        [m for m in run.deep_mantras if m not in cited], script=u.user_script
    )
    yield Event(
        kind="references",
        references=built.references,
        related=tuple(related),
        reference_numbers=built.numbers,
    )
    yield run.done(
        outcome.decision,
        "partial" if outcome.decision is Decision.PARTIAL else None,
        shown=ordered,
        references=built.references,
        related=related,
    )


def _withholds(services: Services) -> bool:
    """Audit 3.1: whether a sentence with no support verdict is withheld. Only when the support
    check runs: a measuring run with it off shows every sentence as not checked."""
    return services.unchecked_sentence == "withhold" and services.support_check


def _checked_by(replies: Sequence[Reply]) -> str:
    """Who checked a deep answer, for the ask log: opus, haiku (the fallback) or none."""
    roles = {reply.role for reply in replies}
    if "check_deep" in roles:
        return "opus"
    return "haiku" if roles else "none"


# What the reader has seen before a sentence when every sentence before it was dropped: nothing,
# so a pointing word ("he adds", "there") cites a source the reader cannot see.
_NOTHING_SHOWN = Sentence(text="")


def _before(
    attributing: bool, last_shown: Sentence | None, written: Sequence[Sentence]
) -> Sentence | None:
    """The sentence the attribution check compares with: the last one shown. When none is
    shown yet but sentences were written and dropped before this one, the reader sees nothing
    above it, so a pointing word is checked against nothing (C4.2: a live answer opened with
    "It adds that ..." after the sentence it pointed at was dropped). The first sentence
    written is not checked: a pointing word there means the question's own subject. `written`
    ends with the sentence being checked."""
    if not attributing:
        return None
    if last_shown is not None:
        return last_shown
    return _NOTHING_SHOWN if len(written) > 1 else None


def _shown_by_part(
    sentences: Sequence[PartSentence],
    rules: SentenceRules,
    count: int,
    *,
    attributing: bool = False,
) -> tuple[list[tuple[int, list[Sentence]]], Counter[str]]:
    """The sentences that pass every check, part by part, each part in its writing order,
    and the drops by check. With `attributing`, a sentence is also checked against the one
    shown just before it, in this reading order."""
    shown: list[tuple[int, list[Sentence]]] = []
    reasons: Counter[str] = Counter()
    last: Sentence | None = None
    read: list[Sentence] = []  # every sentence so far, in reading order
    for number in range(1, count + 1):
        in_part: list[Sentence] = []
        for item in sentences:
            if item.part != number:
                continue
            read.append(item.sentence)
            reason = rules.dropped_by(item.sentence, _before(attributing, last, read))
            if reason is None:
                in_part.append(item.sentence)
                last = item.sentence
            else:
                reasons[reason] += 1
        if in_part:
            shown.append((number, in_part))
    return shown, reasons


def _missing_parts(
    sentences: Sequence[PartSentence], rules: SentenceRules, count: int, *, attributing: bool
) -> list[int]:
    """The parts with nothing to show, counted as `_shown_by_part` draws them. The count once
    left out the attribution check, so a part that check alone emptied got no gap round."""
    shown, _ = _shown_by_part(sentences, rules, count, attributing=attributing)
    drawn = {number for number, _ in shown}
    return [number for number in range(1, count + 1) if number not in drawn]


def _plain_understanding(question: str, language: str, script: str) -> Understanding:
    """The little a fixed reply needs to know: the question and its reply language."""
    return Understanding(
        route=Route.OUT_OF_SCOPE,
        user_language=language,
        user_script=script,
        standalone_question=question,
        forms=QuestionForms(original=question),
    )


async def _passages_only(
    run: _Run, services: Services, u: Understanding, library: Library | None
) -> AsyncIterator[Event]:
    """passages_only mode (ARCHITECTURE 13): search with no Claude call, then the top passages
    as they are stored, with references built by code, and no written answer."""
    yield run.stage("search", "start")
    if u.mantra_ids and library is not None:
        candidates = await asyncio.to_thread(
            named_pool,
            library,
            u.mantra_ids,
            allocation=services.named_allocation,
            work_ids=u.work_ids,
        )
    else:
        candidates = await services.retriever.retrieve(u)
    run.candidate_ids = tuple(c.passage.passage_id for c in candidates)
    run.pool_arms = dict(Counter(arm for c in candidates for arm in c.arms))
    yield run.stage("search", "done", len(candidates))
    top = list({c.passage.passage_id: c.passage for c in candidates}.values())[:PASSAGES_SHOWN]
    if not top:
        yield run.done(Decision.DECLINED, "not_found")
        return
    run.read_ids = tuple(p.passage_id for p in top)
    works = await asyncio.to_thread(services.works, sorted({p.work_id for p in top}))
    shown = tuple(
        ShownPassage(
            passage_id=p.passage_id,
            mantra_id=p.mantra_id,
            work_id=p.work_id,
            text=p.text,
            reference=Reference(
                mantra_id=p.mantra_id,
                work_id=p.work_id,
                display=reference_display(p.mantra_id, p.work_id, works, u.user_script),
            ),
        )
        for p in top
    )
    yield Event(kind="passages", passages=shown)
    references = list({(s.mantra_id, s.work_id): s.reference for s in shown}.values())
    yield run.done(Decision.ANSWERED, "passages_only", references=references)
