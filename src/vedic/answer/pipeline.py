"""The answer pipeline: one question in, a stream of events out.

    run = AnswerRun(question, history=[], services=services, request_id="r1")
    async for event in run.events():
        ...                      # StageEvent, MantrasEvent, PointEvent, RelatedEvent, DoneEvent
    run.trace                    # everything that happened, for the question log and evaluations

Stages, each seeing only what it needs (docs/ARCHITECTURE.md):

1. resolve   code: references, pasted mantra text, list questions
2. plan      Haiku: language, standalone question, Hindi and English forms, queries, flags
3. approved  an approved answer that asks the same thing is served as it is
4. search    keywords and vectors, fused by rank; select (Haiku) keeps a few mantras
5. read      the kept mantras' commentary as numbered sentences, within a token budget
6. write     Sonnet streams points that cite sentence ids
7. check     code checks each point, then one support check (Sonnet) per point
8. release   each supported point, in order, with quotes and references built by code
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass, field

from vedic.contracts import (
    Decision,
    DoneEvent,
    ErrorEvent,
    MantraCard,
    MantrasEvent,
    Plan,
    Point,
    PointDeltaEvent,
    PointEvent,
    Record,
    Reference,
    RelatedEvent,
    StageEvent,
    StreamEvent,
)
from vedic.core.config import AppConfig, PipelineConfig
from vedic.core.log import get_logger
from vedic.library.read import Library
from vedic.llm import Gateway, LLMError, ModelRefusal, SpendCapReached, load_prompt
from vedic.search.indexes import Indexes
from vedic.search.search import Candidate, search
from vedic.search.vectors import VectorStore

from . import messages
from .approved import ApprovedAnswer, ApprovedStore
from .cite import build_point, check_point, reference_for
from .read import ReadSet, build_read_set, render_passages
from .resolve import Resolution, resolve
from .steps import (
    Turn,
    plan_question,
    query_forms,
    same_question,
    select_mantras,
    selector_cards,
    verify_point,
)
from .write import DraftPoint, LineParser

log = get_logger(__name__)

LIST_CARDS_SHOWN = 50
RELATED_SHOWN = 5


@dataclass
class Services:
    """Everything the pipeline needs, built once per process."""

    gateway: Gateway
    library: Library
    indexes: Indexes
    pipeline: PipelineConfig
    app: AppConfig
    vectors: VectorStore | None = None
    vector_model: str | None = None
    approved: ApprovedStore | None = None
    url_pattern: str | None = None
    approved_only: bool = False  # operating mode: approved answers and exact replies only


@dataclass
class DraftTrace:
    claim: str
    ids: tuple[str, ...]
    code_ok: bool
    supported: bool | None
    reason: str | None


@dataclass
class Trace:
    request_id: str
    question: str
    started: float = field(default_factory=time.perf_counter)
    resolution: str | None = None
    plan: Plan | None = None
    queries: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    can_answer: bool | None = None
    read_tokens: int = 0
    header: str | None = None
    drafts: list[DraftTrace] = field(default_factory=list)
    points: list[Point] = field(default_factory=list)
    approved_answer_id: int | None = None
    decision: Decision | None = None
    language: str | None = None
    timings_ms: dict[str, int] = field(default_factory=dict)
    error: str | None = None

    def mark(self, stage: str) -> None:
        self.timings_ms[stage] = int((time.perf_counter() - self.started) * 1000)


class AnswerRun:
    def __init__(
        self,
        question: str,
        *,
        history: Sequence[Turn],
        services: Services,
        request_id: str,
    ) -> None:
        self.question = question.strip()
        self.history = list(history)
        self.services = services
        self.request_id = request_id
        self.trace = Trace(request_id=request_id, question=self.question)
        self.voice: messages.Voice = messages.guess_voice(self.question)

    # ------------------------------------------------------------ entry point

    async def events(self) -> AsyncGenerator[StreamEvent]:
        try:
            async for event in self._run():
                yield event
        except SpendCapReached:
            yield self._done(Decision.BLOCKED, messages.text("busy", self.voice))
        except ModelRefusal:
            yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
        except Exception as error:  # the visitor gets a safe message; the log gets the kind
            self.trace.error = f"{type(error).__name__}: {error}"[:500]
            log.error("answer_failed", request_id=self.request_id, error=type(error).__name__)
            self.trace.decision = None
            yield ErrorEvent(request_id=self.request_id, message=messages.text("error", self.voice))
        finally:
            self.trace.mark("end")

    # ------------------------------------------------------------ the stages

    async def _run(self) -> AsyncGenerator[StreamEvent]:
        services = self.services
        indexes = services.indexes

        resolution = await asyncio.to_thread(resolve, self.question, indexes)
        self.trace.resolution = resolution.kind if resolution.settled else None
        if resolution.kind in ("list", "missing", "ambiguous"):
            for event in self._exact_reply(resolution):
                yield event
            return

        yield StageEvent(stage="plan", status="start")
        plan, follow_up = await plan_question(
            self.question, self.history, gateway=services.gateway, request_id=self.request_id
        )
        self.trace.plan = plan
        self.trace.language = plan.language
        self.voice = messages.voice_for(plan.language, plan.script)
        self.trace.mark("plan")
        yield StageEvent(stage="plan", status="done")

        if plan.out_of_scope:
            yield self._done(Decision.DECLINED, messages.text("out_of_scope", self.voice))
            return
        named = list(resolution.mantra_ids or follow_up)
        if plan.unclear and not named:
            yield self._done(Decision.CLARIFY, plan.clarify_question or "")
            return

        if not named and services.approved is not None:
            approved = await self._approved(plan)
            if approved is not None:
                for event in self._serve_approved(approved):
                    yield event
                return

        if services.approved_only:
            yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
            return

        candidates: list[Candidate] = []
        if named:
            kept = named
            records = await services.library.records(kept)
        else:
            yield StageEvent(stage="search", status="start")
            forms = query_forms(plan, self.question)
            self.trace.queries = forms
            result = await search(
                forms,
                indexes=indexes,
                vectors=services.vectors,
                gateway=services.gateway if services.vectors is not None else None,
                config=services.pipeline.search,
                vector_model=services.vector_model,
                request_id=self.request_id,
            )
            candidates = list(result.candidates)
            self.trace.candidates = [c.mantra_id for c in candidates]
            self.trace.mark("search")
            yield StageEvent(stage="search", status="done")
            if not candidates:
                yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
                return
            records = await services.library.records([c.mantra_id for c in candidates])
            limit = (
                services.pipeline.read.mantras_broad
                if plan.broad
                else services.pipeline.read.mantras_default
            )
            if services.pipeline.select.enabled:
                yield StageEvent(stage="select", status="start")
                kept, can_answer = await self._select(plan, candidates, records, limit)
                self.trace.can_answer = can_answer
                self.trace.mark("select")
                yield StageEvent(stage="select", status="done")
                if not can_answer:
                    yield self._related([c.mantra_id for c in candidates])
                    yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
                    return
            else:
                kept = [c.mantra_id for c in candidates[:limit]]
        self.trace.kept = kept

        note = messages.text("broad", self.voice) if plan.broad and not named else None
        yield MantrasEvent(mantras=tuple(self._card(m) for m in kept), note=note)

        read_set = build_read_set(
            kept,
            records,
            reply_language=plan.language,
            wording=plan.wording or bool(named),
            config=services.pipeline.read,
        )
        self.trace.read_tokens = read_set.tokens
        self.trace.mark("read")
        if read_set.is_empty:
            yield self._related([c.mantra_id for c in candidates] or kept)
            yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
            return

        released = 0
        async for event in self._write_and_check(plan, read_set):
            if isinstance(event, PointEvent):
                released += 1
            yield event

        others = [c.mantra_id for c in candidates if c.mantra_id not in kept]
        if released == 0:
            yield self._related(kept + others)
            yield self._done(Decision.DECLINED, messages.text("decline", self.voice))
            return
        if others:
            yield self._related(others)
        yield self._done(Decision.ANSWERED)

    # ------------------------------------------------------------ write and check

    async def _write_and_check(self, plan: Plan, read_set: ReadSet) -> AsyncGenerator[StreamEvent]:
        services = self.services
        works = await services.library.works()
        reference = {m: self._reference(m).display for m in read_set.mantra_ids}
        mantra_text = {
            m: services.indexes.mantras[m].text
            for m in read_set.mantra_ids
            if m in services.indexes.mantras
        }
        prompt = load_prompt("write")
        user = (
            f"Question: {plan.standalone_question}\n"
            f"Reply language: {_language_name(plan.language, plan.script)}\n"
            f"Broad question: {'yes' if plan.broad else 'no'}\n\n"
            "Passages:\n\n"
            + render_passages(read_set, works=works, reference=reference, mantra_text=mantra_text)
        )
        tokens_mode = services.app.stream.mode == "tokens"
        parser = LineParser()
        tasks: list[asyncio.Task[tuple[DraftPoint, bool, str | None]]] = []
        next_release = 0
        shown = 0

        def release(result: tuple[DraftPoint, bool, str | None]) -> PointEvent | None:
            nonlocal shown
            draft, ok, _reason = result
            if not ok:
                return None
            point = build_point(
                draft,
                read_set,
                works=works,
                language="hi" if self.voice == "hi" else "en",
                url_pattern=services.url_pattern,
            )
            self.trace.points.append(point)
            event = PointEvent(index=shown, point=point)
            shown += 1
            return event

        yield StageEvent(stage="write", status="start")
        try:
            async for piece in services.gateway.stream(
                "write",
                system=prompt.text,
                user=user,
                request_id=self.request_id,
                prompt=prompt.id,
            ):
                for draft in parser.feed(piece):
                    tasks.append(asyncio.create_task(self._check(draft, read_set)))
                while next_release < len(tasks) and tasks[next_release].done():
                    event = release(tasks[next_release].result())
                    next_release += 1
                    if event is not None:
                        yield event
                if tokens_mode and parser.partial:
                    yield PointDeltaEvent(index=len(tasks), text=parser.partial)
            for draft in parser.close():
                tasks.append(asyncio.create_task(self._check(draft, read_set)))
            self.trace.header = parser.header
            self.trace.mark("write")
            yield StageEvent(stage="write", status="done")
            if tasks[next_release:]:
                yield StageEvent(stage="check", status="start")
            for task in tasks[next_release:]:
                event = release(await task)
                if event is not None:
                    yield event
            self.trace.mark("check")
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()

    async def _check(
        self, draft: DraftPoint, read_set: ReadSet
    ) -> tuple[DraftPoint, bool, str | None]:
        """Code checks, then the support check. A point that fails either is dropped."""
        result = check_point(draft, read_set, self.services.indexes.has_mantra)
        trace = DraftTrace(draft.claim, draft.ids, result.ok, None, result.reason)
        self.trace.drafts.append(trace)
        if not result.ok:
            return draft, False, result.reason
        if not self.services.pipeline.verify.enabled:
            return draft, True, None
        try:
            supported, reason = await verify_point(
                draft,
                read_set,
                neighbours=self.services.pipeline.verify.neighbour_sentences,
                gateway=self.services.gateway,
                request_id=self.request_id,
            )
        except LLMError as error:
            supported, reason = False, f"check failed: {type(error).__name__}"
        trace.supported = supported
        trace.reason = reason or None
        return draft, supported, reason or None

    # ------------------------------------------------------------ selection

    async def _select(
        self,
        plan: Plan,
        candidates: Sequence[Candidate],
        records: Mapping[str, Sequence[Record]],
        limit: int,
    ) -> tuple[list[str], bool]:
        config = self.services.pipeline.select
        snippets = {c.mantra_id: _snippet(c, records.get(c.mantra_id, ())) for c in candidates}
        reference = {c.mantra_id: self._reference(c.mantra_id).display for c in candidates}
        cards = selector_cards(
            candidates, self.services.indexes, snippets, reference, config.card_snippet_chars
        )
        return await select_mantras(
            plan,
            candidates,
            cards,
            keep_at_most=min(limit, config.max_keep),
            gateway=self.services.gateway,
            request_id=self.request_id,
        )

    # ------------------------------------------------------------ approved answers

    async def _approved(self, plan: Plan) -> ApprovedAnswer | None:
        store = self.services.approved
        model = self.services.vector_model
        if store is None or model is None or await store.count() == 0:
            return None
        [vector] = await self.services.gateway.embed(
            [plan.standalone_question], purpose="query", request_id=self.request_id
        )
        for candidate in await store.nearest(vector, model=model, k=3):
            if await same_question(
                plan.standalone_question,
                candidate.question,
                gateway=self.services.gateway,
                request_id=self.request_id,
            ):
                return candidate
        return None

    def _serve_approved(self, approved: ApprovedAnswer) -> list[StreamEvent]:
        self.trace.approved_answer_id = approved.answer_id
        self.trace.kept = list(approved.mantra_ids)
        events: list[StreamEvent] = []
        if approved.mantra_ids:
            cards = tuple(self._card(m) for m in approved.mantra_ids if self._known(m))
            events.append(MantrasEvent(mantras=cards))
        for index, point in enumerate(approved.points):
            self.trace.points.append(point)
            events.append(PointEvent(index=index, point=point))
        events.append(self._done(Decision.APPROVED))
        return events

    # ------------------------------------------------------------ exact replies

    def _exact_reply(self, resolution: Resolution) -> list[StreamEvent]:
        if resolution.kind == "missing":
            return [
                self._done(
                    Decision.DECLINED,
                    messages.text("missing", self.voice, ref=resolution.detail or ""),
                )
            ]
        if resolution.kind == "ambiguous":
            options = " / ".join(self._reference(m).display for m in resolution.mantra_ids)
            self.trace.kept = list(resolution.mantra_ids)
            return [
                MantrasEvent(mantras=tuple(self._card(m) for m in resolution.mantra_ids)),
                self._done(
                    Decision.CLARIFY, messages.text("ambiguous", self.voice, options=options)
                ),
            ]
        ids = resolution.mantra_ids
        self.trace.kept = list(ids[:LIST_CARDS_SHOWN])
        label = resolution.list_label or ""
        return [
            MantrasEvent(
                mantras=tuple(self._card(m) for m in ids[:LIST_CARDS_SHOWN]),
                note=messages.text("list", self.voice, count=len(ids), label=label),
                total=len(ids),
            ),
            self._done(Decision.LISTED),
        ]

    # ------------------------------------------------------------ small helpers

    def _known(self, mantra_id: str) -> bool:
        return self.services.indexes.has_mantra(mantra_id)

    def _reference(self, mantra_id: str) -> Reference:
        return reference_for(
            mantra_id,
            language="hi" if self.voice == "hi" else "en",
            url_pattern=self.services.url_pattern,
        )

    def _card(self, mantra_id: str) -> MantraCard:
        info = self.services.indexes.mantras.get(mantra_id)
        return MantraCard(
            mantra_id=mantra_id,
            reference=self._reference(mantra_id),
            text=info.text if info else "",
            devata=(info.devata or None) if info else None,
        )

    def _related(self, mantra_ids: Sequence[str]) -> RelatedEvent:
        unique = list(dict.fromkeys(mantra_ids))[:RELATED_SHOWN]
        return RelatedEvent(references=tuple(self._reference(m) for m in unique))

    def _done(self, decision: Decision, message: str | None = None) -> DoneEvent:
        self.trace.decision = decision
        return DoneEvent(request_id=self.request_id, decision=decision, message=message)


def _snippet(candidate: Candidate, records: Sequence[Record]) -> str:
    """Subject line and the start of the purport, from the nearest record when known."""
    by_id = {record.record_id: record for record in records}
    chosen = next((by_id[r] for r in candidate.record_ids if r in by_id), None)
    if chosen is None and records:
        chosen = records[0]
    if chosen is None:
        return ""
    parts = [f.text for f in chosen.fields if f.role.value in ("subject", "purport")]
    return " | ".join(parts) or chosen.fields[0].text


def _language_name(language: str, script: str) -> str:
    if language == "hi":
        return "Hindi, in Roman letters" if script == "Latn" else "Hindi, in Devanagari"
    names = {"en": "English", "sa": "Sanskrit, in Devanagari"}
    return names.get(language, f"the language with ISO code '{language}'")
