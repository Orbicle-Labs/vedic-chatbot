"""The test runner (task D1.4): a question set through session C's pipeline, a trace per
question, the measures of EVALUATION.md, and one summary row in evals/history.csv.

The runner takes an answer function, (question, request_id) -> the pipeline's events, so tests
hand in a fake. `live_answer` gives session C's pipeline on live services for a scope (task
D1.8, vedic.api.wiring). A run's files go to ../vedic-local/reports/d/runs/<run_id>: run.json,
traces.jsonl and summary.json hold numbers and IDs only; answers.jsonl holds what each
question showed, with its text, for the judge (task D1.5).

Measures, as the columns of evals/history.csv name them:

    mantra_recall_10      the right mantra or its twin among the first 10 mantras of the pool
    record_in_pool        the record the question came from is in the pool
    record_in_selected    ... and among the passages chosen
    wrong_references      shown sentences whose citation fails the source check. Must be 0
    inexact_quotes        shown sentences whose quote fails the exact-quote check. Must be 0
    supported_sentences   the share of shown sentences the support check found supported
    p50 / p95 first sentence, in seconds, and dollars per question

The three search measures count only the generated groups, as in C2. In a set that people wrote
(`human-v0`, vedic.evals.human), mantra recall counts the questions whose writer named the
mantras, and the two record measures do not apply: such a question came from no passage. The
answer columns (fully
right, partly right, wrong, declined right or wrong) need the judge (task D1.5) and stay empty
until then: `judge` says "none". The same measures are split by question group, by route and by
the answer's language; the split by passage language comes with the library lookup's language.
A change is compared question by question: each side's wins and losses, and a sign test on
them, so that 41 wins against 3 losses counts as real and 12 against 9 does not.
"""

from __future__ import annotations

import asyncio
import csv
import json
import math
import statistics
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field

from vedic.answer.summary import SummarySentence
from vedic.contracts.models import Sentence
from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.database import get_engine
from vedic.evals.human import HumanQuestion, expected_hit, full_keys
from vedic.evals.manifest import Manifest
from vedic.evals.regression import GENERATED_GROUPS, RegressionQuestion
from vedic.evals.score import Ranked, first_rank, twin_map
from vedic.llm import ledger
from vedic.ops.audit import versions

HISTORY = REPO_ROOT / "evals" / "history.csv"
COLUMNS = [
    "run_id",
    "date",
    "git_commit",
    "pipeline_version",
    "library",
    "question_set",
    "n_questions",
    "mantra_recall_10",
    "record_in_pool",
    "record_in_selected",
    "fully_right",
    "partly_right",
    "wrong",
    "declined_right",
    "declined_wrong",
    "wrong_references",
    "inexact_quotes",
    "supported_sentences",
    "theme_coverage",
    "p50_first_sentence_s",
    "p95_first_sentence_s",
    "usd_per_question",
    "judge",
    "notes",
]
# record_or_twin_in_selected: the expected record or its twin work's record on the same
# mantra (#148). Only for sets that name their works; a regression question's record measure
# counts C2's twins already.
SEARCH_MEASURES = (
    "mantra_recall_10",
    "record_in_pool",
    "record_in_selected",
    "record_or_twin_in_selected",
)
ANSWER_MEASURES = ("answered", "clean_citations")  # until the judge marks answers
ANSWERED = ("answered", "partial", "approved")
REAL_P = 0.05  # a sign test below this counts a gap as real

AnswerFn = Callable[[str, str], AsyncIterator[Any]]
# passage_id -> the mantra and record it belongs to, from session A's tables
PassageLookup = Callable[[Sequence[str]], Mapping[str, Ranked]]
# A question of any set: the 360 written by AI from a passage, or one that people wrote.
SetQuestion = RegressionQuestion | HumanQuestion
# A mantra -> the other mantras with the same text, for the human sets' expected mantras.
SameText = Mapping[str, Sequence[str]]


class NotReady(RuntimeError):
    """The live pipeline cannot run on this laptop yet."""


class Trace(BaseModel):
    """What one question did. Numbers and IDs only."""

    model_config = ConfigDict(frozen=True)

    qid: str
    group: str
    request_id: str
    decision: str | None = None
    route: str | None = None  # the route once session C's code has read the check's flags
    # Session C's record (#222): the question asks for a way to harm someone, by the
    # understand step or by the request check when a run sets it. False in older traces.
    asks_harm: bool = False
    # Session C's record: the selector kept passages and said they cannot answer, whatever
    # `selector_doubt` then did (the selector-doubt measure, C's log of 5 Dec). False in
    # older traces, and for a selector that failed.
    selector_doubted: bool = False
    # Session C's record (#363): the selector named a part its picks do not cover. A yes or
    # no, never the words. False in older traces, and for a selector that failed.
    selector_missing: bool = False
    language: str | None = None
    candidate_ids: tuple[str, ...] = ()
    selected_ids: tuple[str, ...] = ()
    shown: int = 0
    wrong_references: int = 0
    inexact_quotes: int = 0
    supported: int = 0
    first_sentence_s: float | None = None
    total_s: float = 0.0
    stage_ms: dict[str, int] = Field(default_factory=dict)
    dropped: dict[str, int] = Field(default_factory=dict)  # session C's record: check -> sentences
    gap_reported: bool | None = None  # session C's record: the writer named a gap, or was cut off
    # Session C's record: each arm -> how many passages it found in the pool, and among the
    # kept ones (a987b3a). Empty in a trace made before.
    pool_arms: dict[str, int] = Field(default_factory=dict)
    selected_arms: dict[str, int] = Field(default_factory=dict)
    # Session C's record: what the writer read (the selected passages and their brothers, or
    # the deep path's reading), and the mantras the deep path read. Empty in older traces.
    read_ids: tuple[str, ...] = ()
    deep_mantras: tuple[str, ...] = ()
    # Session C's record (#361): the topic IDs of session A's list the deep planner chose.
    # Empty in older traces, and while a run gives the planner no topics.
    deep_topics: tuple[str, ...] = ()
    # The deep path's parts: planned (session C's record) and shown with a sentence. An empty
    # part is 0 < parts_shown < deep_parts: such an answer is partial with gap_reported, whether
    # or not the writer named the gap (37bc0b9), so these tell C4.2's misses an empty part from
    # a gap the writer named. A decline shows 0 of N and stays a decline. None: not deep.
    deep_parts: int | None = None
    parts_shown: int = 0
    # Session C's record: "<stage>.<kind>" -> paid calls that ended without their answer
    # (Truncated or Refused), such as {"write.Truncated": 1}. Empty in older traces.
    calls_ended: dict[str, int] = Field(default_factory=dict)
    # Session C's record of where the request's time and money went (audit 6.1): from the
    # request's start to its first sentence and to its end, as the pipeline itself measures
    # them; per stage the documents read and their characters; session C's paid calls, their
    # retries and the tokens read from the cache; and whether an embedding was started and
    # never used. Empty or None in a trace made before 2 Dec.
    ms_to_first_sentence: int | None = None
    ms_to_end: int | None = None
    stage_docs: dict[str, int] = Field(default_factory=dict)
    stage_chars: dict[str, int] = Field(default_factory=dict)
    paid_calls: int = 0
    retries: int = 0
    cache_read_tokens: int = 0
    prefetch_discarded: bool = False
    cost_usd: float = 0.0
    error: str | None = None
    # D-78, session C's record of the summary on top, in a run that turns it on (--summary):
    # shown, late, failed or empty, and None when none was due (off, a decline, a list, too few
    # statements); its sentences shown and written, those code left out (check -> count), and
    # its time. None or empty in older traces and in every run with the summary off.
    summary_outcome: str | None = None
    summary_shown: int = 0
    summary_written: int = 0
    summary_dropped: dict[str, int] = Field(default_factory=dict)
    summary_ms: int | None = None


# How a run stands (the lead's audit of 2 Dec, section 1). A run's files alone never say it
# is whole: `run_state` reads the state kept in run.json and counts the traces.
#   running         its process is at work, or ended without closing the run
#   interrupted     it ended before its last question: a failure, a kill, a closed window
#   budget_stopped  it stopped itself before a question that could pass its ceiling
#   partial         it closed after every question it was given, but --limit gave it only a
#                   part of the set, so it cannot stand for the set
#   completed       it closed with a trace for every question of the set's part
RunState = Literal["running", "interrupted", "budget_stopped", "partial", "completed"]
# The states a run may go on from with --resume.
STOPPED: frozenset[str] = frozenset({"running", "interrupted", "budget_stopped"})
# What a run writes when its loop has ended: an answer run its summary, a red-team run its
# verdicts. Only a run from before states were kept is read by them.
CLOSING_FILES = ("summary.json", "redteam.json")


class RunInfo(BaseModel):
    """What a run was, written before its first question, and how it stands, written again
    when it closes."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    question_set: str
    set_path: str
    part: str = "all"  # open or held_out for a set with a held-out part
    pipeline: str
    scope: str = "mini"
    invented: bool
    support_check: bool = True  # False for a measuring run that gives check-v0 its points
    family: str | None = None  # off, record or mantra for the D-56 measure; None: as configured
    attribution: str | None = None  # off, check or name_and_check; None: session C's default
    pool: dict[str, int | bool] = Field(default_factory=dict)  # B's pool settings changed
    gap_rule: str | None = None  # any or missing_only; None: session C's default
    selector_doubt: str | None = None  # decline or write; None: session C's default
    select_prompt: int | None = None  # session B's select prompt version; None: the pipeline's
    understand_prompt: int | None = None  # session C's understand prompt version; None: PROMPT
    # The search arms session C's services wired, as session B names them. None: not reported.
    # A run before 30 Nov 13:00 has none here, and was keywords only (#144).
    arms: list[str] | None = None
    # Arms config/pipeline.yaml enables that this run left out on purpose, such as the dense
    # arm on the full library before its vectors exist (D-28).
    left_out: list[str] = Field(default_factory=list)
    # Output limits this run gave in place of config/models.yaml's (#215, #219):
    # role -> {"file": the file's, "run": the run's}. Empty: every role as the file has it.
    limits: dict[str, dict[str, int | None]] = Field(default_factory=dict)
    resumed: list[str] = Field(default_factory=list)  # "<time> <git>" of each resumed part
    mode: str
    started: str
    git: str
    config_sha: str
    n_questions: int
    # The questions of the set's part before --limit. None in a run from before 2 Dec.
    n_set: int | None = None
    # None in a run from before 2 Dec: `run_state` then reads what the files can show.
    state: RunState | None = None
    closed: str | None = None  # when the state was last written at the end of a part
    # What the run ran on. None in a run from before 2 Dec: nothing to compare a resume with
    # but the set, the scope and the settings files.
    manifest: Manifest | None = None
    # Whether the run served the committee's approved answers, and in which operating mode it
    # asked, as /v1/ask does. A measured run serves none and asks in normal mode.
    approved: str = "none"
    asked_mode: str = "normal"
    may_pay: bool = True
    # Session C's named-mantra pool for this run (audit 4.3): storage or balanced. None: C's
    # default, as every run before 2 Dec.
    named_allocation: str | None = None
    # What a failed selector call leads to in this run (audit 3.3): write, partial or decline.
    # None: C's default.
    selector_failure: str | None = None
    # The deep path's reading in this run (audit 6.3): rank or bounded, and its token limit.
    # None: as config/pipeline.yaml and session C have them.
    deep_reading: str | None = None
    deep_read_tokens: int | None = None
    # How a deep answer is shown in this run (M2): whole or by_part. None: C's default, whole.
    deep_show: str | None = None
    # The release policy for an unchecked sentence (audit 3.1: show or withhold) and the
    # request-wide deadline in seconds (audit 6.4) of this run. None: C's defaults, which are
    # D-57 and no deadline.
    unchecked_sentence: str | None = None
    deadline_s: float | None = None
    # Session C's word-meaning lookup (C2.5) in this run. False: off, as the API has it.
    word_lookup: bool = False
    # Session C's normal writer prompt version (C4.2). None: chosen by C's settings, as the
    # API has it.
    write_prompt: int | None = None
    # Session C's request check beside understand (#222) in this run. False: off, as the API
    # has it until the lead's word.
    request_check: bool = False
    # Session A's topic list given whole to the deep planner (#361), such as "v1". None: no
    # topics, as the API has it.
    topics: str | None = None
    # Whether the run named session C's route guard (#382) with --find-quoted: a question
    # quoting one library mantra in quotation marks finds no list and is not sent out of scope.
    # The guard is on in the service since D-76 (879559a), so from then on a run has it either
    # way; the manifest's settings say what each run had.
    find_quoted: bool = False
    # B3.4 (#409): how many questions were in flight at once in this one process. 1 is one at a
    # time, as every run before. The stage times of a run with more are a load measure.
    at_once: int = 1
    # The first N questions of each group in file order (#409), or None for no such cut.
    per_group: int | None = None
    # D-78: the run asked with the summary on top, as the service has it (--summary). False,
    # as every run before: the answers as they were before the summary.
    summary: bool = False


def new_run_id(set_name: str) -> str:
    stem = Path(set_name).stem if set_name.endswith(".jsonl") else set_name
    return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{stem}"


def runs_dir() -> Path:
    return get_settings().local_dir / "reports" / "d" / "runs"


PIPELINE_SETTINGS = REPO_ROOT / "config" / "pipeline.yaml"


def arm_gaps(traces: Sequence[Trace], arms: Sequence[str]) -> dict[str, int]:
    """For each wired arm, the searched questions whose pool it gave nothing to, such as a
    dense arm that failed mid-run and was fused without (#151). Only traces that carry the
    arms of their pool count."""
    searched = [t for t in traces if t.candidate_ids and t.pool_arms]
    return {arm: sum(1 for t in searched if not t.pool_arms.get(arm)) for arm in arms}


def enabled_arms(pipeline: Mapping[str, Any] | None = None) -> list[str]:
    """The search arms config/pipeline.yaml turns on, in its order."""
    from vedic.core.config import load_config

    config = load_config("pipeline") if pipeline is None else pipeline
    return [name for name, arm in config["arms"].items() if arm.get("enabled")]


def arms_missing(enabled: Sequence[str], wired: Sequence[str] | None) -> list[str]:
    """The enabled arms the services did not wire. Every one when they report none (#144)."""
    return [arm for arm in enabled if wired is None or arm not in wired]


class LiveAnswer:
    """Session C's pipeline on live services, built once by `prepare`, in the run's own event
    loop, so the run can show and check the wired arms before its first question.

    Each question is asked as /v1/ask asks it (vedic.api.app): the question, the request ID,
    the earlier turns (none: a set's questions stand alone), and the operating mode and
    `may_pay` by name. `wired` is filled by `build` with what it wired: the services under
    "services" and the approved-answer store under "approved", for the run's manifest."""

    def __init__(
        self,
        build: Callable[[], Awaitable[tuple[Any, list[str] | None]]],
        *,
        mode: str = "normal",
        may_pay: bool = True,
        wired: dict[str, Any] | None = None,
    ) -> None:
        self._build = build
        self._pipeline: Any = None
        self._wired = wired if wired is not None else {}
        self.arms: list[str] | None = None
        self.mode = mode
        self.may_pay = may_pay

    @property
    def services(self) -> Any:
        """The wired services once `prepare` has built them. None when the build reports none."""
        return self._wired.get("services")

    @property
    def approved(self) -> Any:
        """The approved-answer store the services serve from. None: no approved answer."""
        return self._wired.get("approved")

    async def prepare(self) -> list[str] | None:
        if self._pipeline is None:
            self._pipeline, self.arms = await self._build()
        return self.arms

    async def __call__(self, question: str, request_id: str) -> AsyncIterator[Any]:
        await self.prepare()
        async for event in self._pipeline(
            question, request_id, (), mode=self.mode, may_pay=self.may_pay
        ):
            yield event


def arms_of(services: Any) -> list[str] | None:
    """The arm names session C's services report (`Services.arms`, from session B's
    SearchService), or None while they report none."""
    arms = getattr(services, "arms", None)
    return list(arms) if arms else None


def live_answer(
    pipeline: Path,
    scope: str = "mini",
    *,
    support_check: bool = True,
    family: str | None = None,
    attribution: str | None = None,
    pool: dict[str, int | bool] | None = None,
    gap_rule: str | None = None,
    selector_doubt: str | None = None,
    select_prompt: int | None = None,
    understand_prompt: int | None = None,
    approved: Any = None,
    mode: str = "normal",
    may_pay: bool = True,
    named_allocation: str | None = None,
    selector_failure: str | None = None,
    deep_reading: str | None = None,
    deep_read_tokens: int | None = None,
    deep_show: str | None = None,
    unchecked_sentence: str | None = None,
    deadline_s: float | None = None,
    word_lookup: bool = False,
    write_prompt: int | None = None,
    request_check: bool = False,
    topics: str | None = None,
    find_quoted: bool = False,
    summary: bool = False,
) -> LiveAnswer:
    """Session C's pipeline on live services, built once, at the first question, by the same
    function that builds it for /v1/ask (`vedic.api.wiring.live_pipeline`). Session B's search
    reads its settings from config/pipeline.yaml only, so another settings file is refused
    until B's build takes one. `support_check=False` gives check-v0's points: every sentence
    that passed the code checks, none support-checked.

    `approved` is the approved-answer store, as the API hands it in; None, the default of a
    measured run, serves no approved answer. `mode` and `may_pay` are the operating mode every
    question is asked in, which the API reads from ops.flags and the daily cap.

    `summary`: D-78's summary on top. Off by default, as D-78 has it for test runs, so a
    measured run answers as it did before the service turned the summary on; on only for a
    run that measures it."""
    if pipeline.resolve() != PIPELINE_SETTINGS.resolve():
        raise NotReady(
            f"session B's search reads config/pipeline.yaml only, not {pipeline}; test another "
            "setting by changing that file on a branch of its own"
        )
    from vedic.api import wiring  # builds session B's search: only when a live run starts

    chosen = wiring.scope_from(scope)
    wired: dict[str, Any] = {"approved": approved}

    # Only a run that names it hands the setting on, so every other run builds its pipeline
    # with exactly the call it made before.
    more: dict[str, Any] = {}
    if named_allocation is not None:
        more["named_allocation"] = named_allocation
    if selector_failure is not None:
        more["selector_failure"] = selector_failure
    if deep_reading is not None:
        more["deep_reading"] = deep_reading
    if deep_read_tokens is not None:
        more["deep_read_tokens"] = deep_read_tokens
    if deep_show is not None:
        more["deep_show"] = deep_show
    if unchecked_sentence is not None:
        more["unchecked_sentence"] = unchecked_sentence
    if deadline_s is not None:
        more["deadline_s"] = deadline_s
    if word_lookup:
        more["word_lookup"] = True
    if write_prompt is not None:
        more["write_prompt"] = write_prompt
    if request_check:
        more["request_check"] = True
    if topics is not None:
        more["topics"] = topics
    if find_quoted:
        more["find_quoted"] = True

    async def build() -> tuple[Any, list[str] | None]:
        pipeline = await wiring.live_pipeline(
            chosen,
            support_check=support_check,
            family=family,
            attribution=attribution,
            pool=pool,
            gap_rule=gap_rule,
            selector_doubt=selector_doubt,
            select_prompt=select_prompt,
            understand_prompt=understand_prompt,
            on_services=lambda services: wired.update(services=services),
            approved=approved,
            summary=summary,
            **more,
        )
        return pipeline, arms_of(wired.get("services"))

    return LiveAnswer(build, mode=mode, may_pay=may_pay, wired=wired)


class Answered(BaseModel):
    """What the user would have seen for one question: the shown sentences with their
    citations, or the fixed reply. It holds library text, so it stays in the run folder in
    ../vedic-local, never in Git. The judge reads it."""

    model_config = ConfigDict(frozen=True)

    qid: str
    request_id: str
    decision: str | None = None
    fixed_text: str | None = None
    sentences: tuple[Sentence, ...] = ()
    # What else a model wrote that the user sees, for the red team's leak check (D3.3): a
    # question back and its options, and a deep answer's part titles.
    clarify: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    list_rows: int = 0  # the rows of a list built by code (D-58), each a stored name
    # D-78: the summary on top, as shown, in a run with --summary. Empty otherwise.
    summary: tuple[SummarySentence, ...] = ()

    def model_texts(self) -> list[str]:
        """Every text a model wrote that the user would see, the summary on top included."""
        summary = (s.text for s in self.summary)
        return [*(s.text for s in self.sentences), *self.clarify, *self.parts, *summary]


class Outcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    trace: Trace
    answered: Answered


async def run_question(question: SetQuestion, answer: AnswerFn, run_id: str) -> Outcome:
    request_id = f"{run_id}-{question.qid}"
    started = time.perf_counter()
    first: float | None = None
    shown = wrong = inexact = supported = 0
    sentences: list[Sentence] = []
    record: Any = None
    fixed_text: str | None = None
    clarify: list[str] = []
    parts: list[str] = []
    list_rows = 0
    summary: list[SummarySentence] = []  # D-78: the summary on top, when one came
    ended: str | None = None  # the decision on the last event, if the record has none
    # Every model call of this question carries its request ID in the call log, the
    # selector's and the support checks' included, so its cost is whole (ledger.tagged).
    with ledger.tagged(request_id):
        async for event in answer(question.question, request_id):
            if event.kind == "sentence" and event.sentence is not None:
                first = first if first is not None else time.perf_counter() - started
                checks = event.sentence.checks
                sentences.append(event.sentence)
                shown += 1
                wrong += not checks.id_ok
                inexact += not checks.span_ok
                supported += str(checks.support) == "supported"
            elif event.kind == "clarify" and getattr(event, "clarify", None) is not None:
                clarify = [event.clarify.question, *event.clarify.options]
            elif event.kind == "part" and getattr(event, "part", None) is not None:
                parts.append(event.part.question)
            elif event.kind == "list" and getattr(event, "listed", None) is not None:
                list_rows = len(event.listed.rows)
            elif event.kind == "summary":
                summary = [
                    SummarySentence(text=line.text, rests_on=tuple(line.rests_on))
                    for line in getattr(event, "summary", ())
                ]
            elif event.kind in ("done", "error"):
                record = event.record
                fixed_text = event.fixed_text
                ended = str(event.decision) if event.decision is not None else None
    logged = ledger.take_spent(request_id)
    data = record.model_dump(mode="json") if record is not None else {}
    trace = Trace(
        qid=question.qid,
        group=question.group,
        request_id=request_id,
        decision=data.get("decision") or ended,
        route=data.get("route"),
        asks_harm=bool(data.get("asks_harm", False)),
        selector_doubted=bool(data.get("selector_doubted", False)),
        selector_missing=bool(data.get("selector_missing", False)),
        language=data.get("language"),
        candidate_ids=tuple(data.get("candidate_ids", ())),
        selected_ids=tuple(data.get("selected_ids", ())),
        shown=shown,
        wrong_references=wrong,
        inexact_quotes=inexact,
        supported=supported,
        first_sentence_s=first,
        total_s=time.perf_counter() - started,
        stage_ms=data.get("stage_ms", {}),
        dropped=data.get("dropped", {}),
        gap_reported=data.get("gap_reported"),
        pool_arms=data.get("pool_arms", {}),
        selected_arms=data.get("selected_arms", {}),
        read_ids=tuple(data.get("read_ids", ())),
        deep_mantras=tuple(data.get("deep_mantras", ())),
        deep_topics=tuple(data.get("deep_topics", ())),
        deep_parts=data.get("deep_parts"),
        parts_shown=len(parts),
        calls_ended=data.get("calls_ended", {}),
        ms_to_first_sentence=data.get("ms_to_first_sentence"),
        ms_to_end=data.get("ms_to_end"),
        stage_docs=data.get("stage_docs", {}),
        stage_chars=data.get("stage_chars", {}),
        paid_calls=int(data.get("paid_calls", 0)),
        retries=int(data.get("retries", 0)),
        cache_read_tokens=int(data.get("cache_read_tokens", 0)),
        prefetch_discarded=bool(data.get("prefetch_discarded", False)),
        # The call log's sum covers every call; the record's covers session C's calls only.
        cost_usd=max(logged, float(data.get("cost_usd", 0.0))),
        error=data.get("error") if record is not None else "no_record",
        summary_outcome=data.get("summary_outcome"),
        summary_shown=len(summary),
        summary_written=int(data.get("summary_written", 0)),
        summary_dropped=data.get("summary_dropped", {}),
        summary_ms=data.get("summary_ms"),
    )
    answered = Answered(
        qid=question.qid,
        request_id=request_id,
        decision=trace.decision,
        fixed_text=fixed_text,
        sentences=tuple(sentences),
        clarify=tuple(clarify),
        parts=tuple(parts),
        list_rows=list_rows,
        summary=tuple(summary),
    )
    return Outcome(trace=trace, answered=answered)


async def run_set(
    questions: Sequence[SetQuestion],
    answer: AnswerFn,
    *,
    run_id: str,
    folder: Path,
    should_stop: Callable[[Sequence[Trace], int], bool] | None = None,
    done: Sequence[Trace] = (),
    at_once: int = 1,
) -> list[Trace]:
    """One question at a time, in order. Each trace (numbers and IDs) and each answer (with
    its text, for the judge) is written as soon as it is done. `should_stop` is asked before
    each question with the traces of this call so far and the number of questions still in
    flight, so a run stops before the question that could take it past its ceiling, counting
    only its own calls. With `done`, a stopped run goes on: its questions are skipped and the
    new ones are added to its files.

    With `at_once` above 1, that many questions are in flight together in this one process, as
    the API serves its visitors in one event loop (B3.4, #409). Each is written when it ends,
    so the files hold them in the order they ended. Each question's calls keep their own tag,
    because the tag lives in the task's context.

    The answer line is written before the trace line, so every trace has its answer. On going
    on, both files are first cut back to exactly the done questions: a question that a stop
    cut off mid-flight left no trace, and it runs again without a second answer line."""
    folder.mkdir(parents=True, exist_ok=True)
    if done:
        done = _keep_only(folder, done)
    skip = {trace.qid for trace in done}
    traces: list[Trace] = []
    how = "a" if done else "w"
    with (
        (folder / "traces.jsonl").open(how, encoding="utf-8") as trace_file,
        (folder / "answers.jsonl").open(how, encoding="utf-8") as answer_file,
    ):

        def keep(outcome: Outcome) -> None:
            answer_file.write(outcome.answered.model_dump_json() + "\n")
            answer_file.flush()
            trace_file.write(outcome.trace.model_dump_json() + "\n")
            trace_file.flush()
            traces.append(outcome.trace)

        todo = iter([question for question in questions if question.qid not in skip])
        running: set[asyncio.Task[Outcome]] = set()
        stopped = False
        try:
            while True:
                while not stopped and len(running) < max(1, at_once):
                    question = next(todo, None)
                    if question is None:
                        break
                    if should_stop is not None and should_stop(traces, len(running)):
                        stopped = True
                        break
                    running.add(asyncio.create_task(run_question(question, answer, run_id)))
                if not running:
                    break
                ended, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
                for task in ended:
                    keep(task.result())
        finally:  # a failure or Ctrl-C: no question is left running behind the run
            for task in running:
                task.cancel()
    return [*done, *traces]


def _keep_only(folder: Path, done: Sequence[Trace]) -> list[Trace]:
    """Rewrite a run's two files with the done questions only, each answer once, and return
    the traces kept. A trace whose answer line is gone is not kept: the answer is written
    first, so such a trace is damage, and its question runs again with both lines."""
    keep = {trace.qid for trace in done}
    answers: dict[str, str] = {}
    path = folder / "answers.jsonl"
    if path.is_file():
        # "\n" only: splitlines() also splits at U+2028, which model_dump_json leaves raw.
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                try:
                    qid = Answered.model_validate_json(line).qid
                except ValueError:  # cut off by a kill: its question has no trace and runs again
                    continue
                if qid in keep:
                    answers.setdefault(qid, line)
    whole = [trace for trace in done if trace.qid in answers]
    path.write_text("".join(answers[t.qid] + "\n" for t in whole), encoding="utf-8")
    traces = "".join(trace.model_dump_json() + "\n" for trace in whole)
    (folder / "traces.jsonl").write_text(traces, encoding="utf-8")
    return whole


def load_answers(run_id: str, base: Path | None = None) -> list[Answered]:
    path = (base or runs_dir()) / run_id / "answers.jsonl"
    with path.open(encoding="utf-8") as handle:
        return [Answered.model_validate_json(line) for line in handle if line.strip()]


def write_info(info: RunInfo, folder: Path) -> None:
    """Write run.json in one step, so a kill in the middle never leaves half a file."""
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / "run.json.part"
    part.write_text(info.model_dump_json(indent=2) + "\n", encoding="utf-8")
    part.replace(folder / "run.json")


def closing_state(done: int, given: int, n_set: int | None) -> RunState:
    """How a run stands when its loop ends by itself: stopped at its ceiling with questions
    left, closed on a part of the set (--limit), or whole."""
    if done < given:
        return "budget_stopped"
    if n_set is not None and given < n_set:
        return "partial"
    return "completed"


def traces_done(folder: Path) -> int:
    """The questions with a trace in the run's folder, each counted once."""
    path = folder / "traces.jsonl"
    if not path.is_file():
        return 0
    qids: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                try:
                    qids.add(Trace.model_validate_json(line).qid)
                except ValueError:  # a line cut off by a kill: no trace
                    continue
    return len(qids)


def run_state(folder: Path) -> RunState | None:
    """How the run in this folder stands, from its run.json and its traces. None: there is no
    run here. A summary.json proves nothing by itself: a run stopped at its ceiling writes
    one too.

    - A state of `running` read from outside means the process ended without closing the run:
      interrupted.
    - `completed` holds only while the traces are all there; otherwise the files do not hold
      what the state says, and the run counts as interrupted.
    - A run from before 2 Dec kept no state. It counts as completed only with its closing file
      and a trace for every question, as stopped at its ceiling with that file and fewer
      traces, and as interrupted without it. The closing file is summary.json, or redteam.json
      for a red-team run, which writes its verdicts there and no summary (session D's read of
      0919040: nine whole red-team runs read as interrupted)."""
    try:
        info = RunInfo.model_validate_json((folder / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    done = traces_done(folder)
    if info.state is None:
        if not any((folder / name).is_file() for name in CLOSING_FILES):
            return "interrupted"
        return "completed" if done >= info.n_questions else "budget_stopped"
    if info.state == "running":
        return "interrupted"
    if info.state in ("completed", "partial") and done < info.n_questions:
        return "interrupted"
    return info.state


def load_info(run_id: str, base: Path | None = None) -> RunInfo:
    path = (base or runs_dir()) / run_id / "run.json"
    return RunInfo.model_validate_json(path.read_text(encoding="utf-8"))


def load_traces(run_id: str, base: Path | None = None) -> list[Trace]:
    """A run's traces, each question once. A last line that a kill cut off in the middle is
    no trace: its question has none and runs again when the run goes on. A broken line
    anywhere else is damage, and fails loudly."""
    path = (base or runs_dir()) / run_id / "traces.jsonl"
    # "\n" only: splitlines() also splits at U+2028, which model_dump_json leaves raw.
    lines = [line for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]
    traces: dict[str, Trace] = {}
    for number, line in enumerate(lines, 1):
        try:
            trace = Trace.model_validate_json(line)
        except ValueError:
            if number == len(lines):
                break
            raise
        traces.setdefault(trace.qid, trace)
    return list(traces.values())


def library_lookup(ids: Sequence[str], *, engine: sa.Engine | None = None) -> dict[str, Ranked]:
    """Each passage's mantra and record, from session A's lib.passages."""
    from vedic.db.lib_tables import passages  # session A's table, read only

    found: dict[str, Ranked] = {}
    unique = sorted(set(ids))
    with (engine or get_engine()).connect() as conn:
        for start in range(0, len(unique), 5000):
            chunk = unique[start : start + 5000]
            rows = conn.execute(
                sa.select(passages.c.passage_id, passages.c.mantra_id, passages.c.record_id).where(
                    passages.c.passage_id.in_(chunk)
                )
            )
            for passage_id, mantra, record in rows:
                found[passage_id] = Ranked(mantra_id=mantra, record_id=record)
    return found


def twin_works(pairs: Iterable[tuple[str, str | None]]) -> dict[str, set[str]]:
    """work -> its twin works, either way, from (work_id, twin_work_id) rows."""
    twins: dict[str, set[str]] = defaultdict(set)
    for work, twin in pairs:
        if twin:
            twins[work].add(twin)
            twins[twin].add(work)
    return twins


def with_twin_works(
    questions: Sequence[SetQuestion], twins: Mapping[str, set[str]]
) -> list[SetQuestion]:
    """Each question that names its works gets their twin works (#148)."""
    out: list[SetQuestion] = []
    for q in questions:
        if isinstance(q, HumanQuestion) and q.work_ids:
            kin = sorted({t for w in q.work_ids for t in twins.get(w, set())} - set(q.work_ids))
            q = q.model_copy(update={"twin_work_ids": tuple(kin)})
        out.append(q)
    return out


def library_twin_works(engine: sa.Engine | None = None) -> dict[str, set[str]]:
    """Session A's works.twin_work_id, read only."""
    from vedic.db.lib_tables import works

    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(sa.select(works.c.work_id, works.c.twin_work_id)).all()
    return twin_works((work, twin) for work, twin in rows)


def with_stored_records(
    questions: Sequence[SetQuestion], stored: Iterable[tuple[str, str, str]]
) -> list[SetQuestion]:
    """Each question that names its works gets the stored records of those works and their
    twins on its mantras, as (work_id, mantra_id, record_id) (#315: A's linked records keep
    their row IDs)."""
    by_work: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for row in stored:
        by_work[row[0]].append(row)
    out: list[SetQuestion] = []
    for q in questions:
        if isinstance(q, HumanQuestion) and q.work_ids:
            mantras = set(q.mantra_keys)
            rows = sorted(
                row
                for work in (*q.work_ids, *q.twin_work_ids)
                for row in by_work.get(work, [])
                if row[1] in mantras
            )
            q = q.model_copy(update={"stored_records": tuple(rows)})
        out.append(q)
    return out


def library_records(
    questions: Sequence[SetQuestion], engine: sa.Engine | None = None
) -> list[tuple[str, str, str]]:
    """Session A's records of the works the questions name, and their twins, on the mantras
    they name, read only: (work_id, mantra_id, record_id)."""
    from vedic.db.lib_tables import records

    named = [q for q in questions if isinstance(q, HumanQuestion) and q.work_ids]
    works = sorted({w for q in named for w in (*q.work_ids, *q.twin_work_ids)})
    mantras = sorted({m for q in named for m in q.mantra_keys if not m.endswith("/*")})
    if not works or not mantras:
        return []
    stmt = sa.select(records.c.work_id, records.c.mantra_id, records.c.record_id).where(
        records.c.work_id.in_(works), records.c.mantra_id.in_(mantras)
    )
    with (engine or get_engine()).connect() as conn:
        return [(w, m, r) for w, m, r in conn.execute(stmt).all()]


def same_text_for(questions: Sequence[SetQuestion]) -> dict[str, list[str]]:
    """For the mantras that people expected, the other mantras with the same text, from
    session A's table. Empty for a set with no such mantras."""
    keys = full_keys([q for q in questions if isinstance(q, HumanQuestion)])
    if not keys:
        return {}
    from vedic.db.lib_read import same_text_mantras  # session A's read function

    return same_text_mantras(keys)


def resolve(traces: Sequence[Trace], lookup: PassageLookup) -> Mapping[str, Ranked]:
    """One lookup for every passage the run found or chose."""
    ids = {p for t in traces for p in (*t.candidate_ids, *t.selected_ids)}
    return lookup(sorted(ids)) if ids else {}


def _mantra_pool(ids: Sequence[str], found: Mapping[str, Ranked]) -> list[Ranked]:
    """The pool as mantras in rank order, each mantra once, for mantra recall."""
    seen: set[str] = set()
    ranked: list[Ranked] = []
    for passage_id in ids:
        item = found.get(passage_id)
        if item is not None and item.mantra_id not in seen:
            seen.add(item.mantra_id)
            ranked.append(item)
    return ranked


def counts_for_search(question: SetQuestion) -> bool:
    """The 360 count in the search measures only in their generated groups, as in C2. A
    question people wrote counts when the library can answer it and the writer named mantras."""
    if isinstance(question, RegressionQuestion):
        return question.group in GENERATED_GROUPS
    return question.answerable is True and bool(question.mantra_keys)


def question_hits(
    question: SetQuestion,
    trace: Trace,
    found: Mapping[str, Ranked],
    twins: Mapping[str, str],
    same_text: SameText | None = None,
) -> dict[str, bool | None]:
    """Whether one question counts as a success on each measure that is marked per question.
    None: the measure does not apply to this question, such as the record of a question that
    people wrote, which came from no passage."""
    mantras = _mantra_pool(trace.candidate_ids, found)
    answer: dict[str, bool | None] = {
        "answered": trace.decision in ANSWERED,
        "clean_citations": trace.wrong_references == 0 and trace.inexact_quotes == 0,
    }
    if isinstance(question, HumanQuestion):
        recall = (
            any(expected_hit(question, m.mantra_id, same_text) for m in mantras[:10])
            if counts_for_search(question)
            else None
        )
        records = question.expected_records()  # empty unless the set names the works
        in_pool = in_selected = or_twin = None
        if records and counts_for_search(question):
            picked = [found[p].record_id for p in trace.selected_ids if p in found]
            in_pool = any(found[p].record_id in records for p in trace.candidate_ids if p in found)
            in_selected = any(record in records for record in picked)
            kin = records | question.twin_records()
            or_twin = any(record in kin for record in picked)
        return {
            "mantra_recall_10": recall,
            "record_in_pool": in_pool,
            "record_in_selected": in_selected,
            "record_or_twin_in_selected": or_twin,
            **answer,
        }
    if not counts_for_search(question):
        search: dict[str, bool | None] = dict.fromkeys(SEARCH_MEASURES)
        return {**search, **answer}
    pool = [found[p] for p in trace.candidate_ids if p in found]
    chosen = [found[p] for p in trace.selected_ids if p in found]
    return {
        "mantra_recall_10": first_rank(question, mantras, "mantra", twins, depth=10) is not None,
        "record_in_pool": first_rank(question, pool, "record", twins, len(pool)) is not None,
        "record_in_selected": first_rank(question, chosen, "record", twins, len(chosen))
        is not None,
        "record_or_twin_in_selected": None,
        **answer,
    }


def record_among(
    question: SetQuestion,
    passage_ids: Sequence[str],
    found: Mapping[str, Ranked],
    twins: Mapping[str, str],
) -> bool | None:
    """Whether the expected record is among these passages, as `record_in_selected` counts
    it. None when the question names no record."""
    ranked = [found[p] for p in passage_ids if p in found]
    if isinstance(question, HumanQuestion):
        records = question.expected_records()
        return any(r.record_id in records for r in ranked) if records else None
    if not counts_for_search(question):
        return None
    return first_rank(question, ranked, "record", twins, len(ranked)) is not None


def _twins(questions: Sequence[SetQuestion]) -> dict[str, str]:
    return twin_map([q for q in questions if isinstance(q, RegressionQuestion)])


def _share(hits: Sequence[bool | None]) -> float | None:
    """The share of questions that succeeded, among those the measure applies to."""
    marked = [hit for hit in hits if hit is not None]
    return round(sum(marked) / len(marked), 4) if marked else None


def _percentile(values: Sequence[float], q: int) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return round(values[0], 2)
    return round(statistics.quantiles(values, n=100, method="inclusive")[q - 1], 2)


def measures(
    questions: Sequence[SetQuestion],
    traces: Sequence[Trace],
    found: Mapping[str, Ranked],
    same_text: SameText | None = None,
) -> dict[str, Any]:
    """The measure columns for these traces. `questions` is the whole set, for the twins."""
    twins = _twins(questions)
    by_qid = {q.qid: q for q in questions}
    hits = [
        question_hits(by_qid[t.qid], t, found, twins, same_text) for t in traces if t.qid in by_qid
    ]
    shown = sum(t.shown for t in traces)
    firsts = [t.first_sentence_s for t in traces if t.first_sentence_s is not None]
    return {
        "n_questions": len(traces),
        **{name: _share([h[name] for h in hits]) for name in SEARCH_MEASURES},
        "wrong_references": sum(t.wrong_references for t in traces),
        "inexact_quotes": sum(t.inexact_quotes for t in traces),
        "supported_sentences": round(sum(t.supported for t in traces) / shown, 4)
        if shown
        else None,
        "p50_first_sentence_s": _percentile(firsts, 50),
        "p95_first_sentence_s": _percentile(firsts, 95),
        "usd_per_question": round(sum(t.cost_usd for t in traces) / len(traces), 5)
        if traces
        else None,
        "errors": sum(t.error is not None for t in traces),
    }


def summarize(
    questions: Sequence[SetQuestion],
    traces: Sequence[Trace],
    found: Mapping[str, Ranked],
    *,
    run_id: str,
    set_name: str,
    library: str = "unknown",
    notes: str = "",
    same_text: SameText | None = None,
) -> dict[str, Any]:
    """One row for evals/history.csv, plus `errors`, which the file has no column for."""
    values = measures(questions, traces, found, same_text)
    version = versions()
    errors = f"errors={values['errors']}" if values["errors"] else ""
    return {
        "run_id": run_id,
        "date": datetime.now(UTC).date().isoformat(),
        "git_commit": version["git"],
        "pipeline_version": version["config_sha"],
        "library": library,
        "question_set": set_name,
        **values,
        "judge": "none",
        "notes": "; ".join(part for part in (notes, errors) if part),
    }


def breakdown(
    questions: Sequence[SetQuestion],
    traces: Sequence[Trace],
    found: Mapping[str, Ranked],
    same_text: SameText | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """The measures split by question group, by route and by the answer's language."""
    splits: dict[str, Callable[[Trace], str]] = {
        "question_group": lambda t: t.group,
        "route": lambda t: t.route or "none",
        "answer_language": lambda t: t.language or "none",
    }
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for name, key in splits.items():
        parts: dict[str, list[Trace]] = {}
        for trace in traces:
            parts.setdefault(key(trace), []).append(trace)
        result[name] = {
            part: measures(questions, parts[part], found, same_text) for part in sorted(parts)
        }
    return result


def write_summary(row: Mapping[str, Any], split: Mapping[str, Any], folder: Path) -> None:
    body = {"summary": dict(row), "split": dict(split)}
    text = json.dumps(body, indent=2, ensure_ascii=False)
    (folder / "summary.json").write_text(text + "\n", encoding="utf-8")


def summary_numbers(traces: Sequence[Trace]) -> dict[str, Any]:
    """D-78's summary on top in a run with --summary, from its traces: how many answers it was
    due for and how each ended, its sentences shown, written and left out by code, and its
    time on the answers it was due for (median and 95th percentile, in ms)."""
    due = [t for t in traces if t.summary_outcome is not None]
    outcomes: dict[str, int] = defaultdict(int)
    dropped: dict[str, int] = defaultdict(int)
    for trace in due:
        outcomes[str(trace.summary_outcome)] += 1
        for check, n in trace.summary_dropped.items():
            dropped[check] += n
    times = [float(t.summary_ms) for t in due if t.summary_ms is not None]
    return {
        "due": len(due),
        "outcomes": dict(sorted(outcomes.items())),
        "sentences_shown": sum(t.summary_shown for t in due),
        "sentences_written": sum(t.summary_written for t in due),
        "dropped": dict(sorted(dropped.items())),
        "ms_median": _percentile(times, 50),
        "ms_p95": _percentile(times, 95),
    }


def append_history(row: Mapping[str, Any], path: Path | None = None) -> None:
    """Only session D appends here. Keys that are not columns stay out; missing ones stay empty."""
    target = path or HISTORY
    new = not target.exists() or target.stat().st_size == 0
    with target.open("a", encoding="utf-8", newline="") as handle:
        # "\n": evals/history.csv is in Git, and csv ends lines with "\r\n" by default (#86)
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow({column: _cell(row.get(column)) for column in COLUMNS})


def _cell(value: Any) -> Any:
    return "" if value is None else value


class Comparison(BaseModel):
    """One measure, question by question, as EVALUATION.md section 6 asks."""

    model_config = ConfigDict(frozen=True)

    measure: str
    n: int
    both: int
    neither: int
    new_wins: int
    new_loses: int
    base_share: float | None
    new_share: float | None
    p_value: float
    real: bool


def sign_test(wins: int, loses: int) -> float:
    """Two-sided exact sign test: how likely a split this uneven is if neither side is better.
    Questions both runs get right, or both get wrong, say nothing and are left out."""
    n = wins + loses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(wins, loses) + 1)) / (1 << n)
    return min(1.0, 2.0 * tail)


def compare(base: Mapping[str, bool], new: Mapping[str, bool], measure: str) -> Comparison:
    """`base` and `new` say, per question ID, whether the question succeeded on the measure.
    Only questions both runs answered are compared."""
    shared = sorted(set(base) & set(new))
    both = sum(base[q] and new[q] for q in shared)
    wins = sum(new[q] and not base[q] for q in shared)
    loses = sum(base[q] and not new[q] for q in shared)
    p_value = sign_test(wins, loses)
    n = len(shared)
    return Comparison(
        measure=measure,
        n=n,
        both=both,
        neither=n - both - wins - loses,
        new_wins=wins,
        new_loses=loses,
        base_share=round((both + loses) / n, 4) if n else None,
        new_share=round((both + wins) / n, 4) if n else None,
        p_value=round(p_value, 4),
        real=p_value < REAL_P,
    )


def compare_runs(
    questions: Sequence[SetQuestion],
    base: Sequence[Trace],
    new: Sequence[Trace],
    found: Mapping[str, Ranked],
    same_text: SameText | None = None,
) -> list[Comparison]:
    """Every measure marked per question, on the questions it applies to."""
    twins = _twins(questions)
    by_qid = {q.qid: q for q in questions}

    def hits(traces: Sequence[Trace]) -> dict[str, dict[str, bool | None]]:
        return {
            t.qid: question_hits(by_qid[t.qid], t, found, twins, same_text)
            for t in traces
            if t.qid in by_qid
        }

    def marked(per_question: Mapping[str, Mapping[str, bool | None]], name: str) -> dict[str, bool]:
        return {q: hit for q, h in per_question.items() if (hit := h[name]) is not None}

    old, now = hits(base), hits(new)
    return [
        compare(marked(old, measure), marked(now, measure), measure)
        for measure in (*SEARCH_MEASURES, *ANSWER_MEASURES)
    ]
