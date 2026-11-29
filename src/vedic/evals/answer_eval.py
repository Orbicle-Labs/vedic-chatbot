"""Answer runs: the full pipeline over a question set, graded by code and then by the judge.

Each question's trace (with the points as shown) goes to ``vedic-local/reports/<run>/``,
because it quotes library text. The summary holds numbers only.
"""

from __future__ import annotations

import asyncio
import json
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vedic.answer.pipeline import AnswerRun, Services, Trace
from vedic.contracts import Decision
from vedic.llm import LLMError, load_prompt
from vedic.ops.asklog import answer_json

from .sets import Question

LABELS = ("fully_right", "partly_right", "wrong", "declined_correctly", "declined_wrongly")


@dataclass
class AnswerOutcome:
    question: Question
    trace: Trace
    first_point_ms: int | None
    code_problems: list[str] = field(default_factory=list)
    label: str | None = None
    reason: str | None = None


def code_problems(trace: Trace) -> list[str]:
    """What code can grade without a model: every shown quote and id is genuine."""
    problems = []
    for draft in trace.drafts:
        if not draft.code_ok and draft.supported:
            problems.append("a point that failed code checks was marked supported")
    for point in trace.points:
        if not point.quotes:
            problems.append("a point with no quote was shown")
    return problems


def label_from_decision(question: Question, trace: Trace) -> str | None:
    """Labels that need no judge: declines are right or wrong by whether the set says so."""
    if trace.decision in (Decision.DECLINED, Decision.CLARIFY):
        return "declined_wrongly" if question.answerable else "declined_correctly"
    if trace.decision in (Decision.ANSWERED, Decision.APPROVED) and not question.answerable:
        return "wrong"
    return None


async def judge(question: Question, trace: Trace, services: Services) -> tuple[str, str]:
    prompt = load_prompt("judge")
    points = "\n\n".join(
        f"Point {n}: {point.claim}\n"
        + "\n".join(
            f"  Quote ({q.commentator}, {q.reference.display}): {q.text}" for q in point.quotes
        )
        for n, point in enumerate(trace.points, start=1)
    )
    user = (
        f"Question: {question.question}\n"
        + (f"Notes on a good answer: {question.notes}\n" if question.notes else "")
        + f"\nAnswer:\n{points or '(no points)'}"
    )
    reply = await services.gateway.generate(
        "judge", system=prompt.text, user=user, schema=prompt.schema, prompt=prompt.id
    )
    return str(reply.parsed["label"]), str(reply.parsed.get("reason", ""))


async def run_answers(
    questions: Sequence[Question],
    services: Services,
    *,
    use_judge: bool,
    concurrency: int = 3,
    progress: Callable[[int, int], None] | None = None,
) -> list[AnswerOutcome]:
    gate = asyncio.Semaphore(concurrency)
    outcomes: list[AnswerOutcome] = []

    async def one(question: Question) -> None:
        async with gate:
            run = AnswerRun(
                question.question, history=[], services=services, request_id=f"eval-{question.qid}"
            )
            first: int | None = None
            begun = asyncio.get_running_loop().time()
            async for event in run.events():
                if event.type == "point" and first is None:
                    first = int((asyncio.get_running_loop().time() - begun) * 1000)
            outcome = AnswerOutcome(question, run.trace, first, code_problems(run.trace))
            outcome.label = label_from_decision(question, run.trace)
            if outcome.label is None and use_judge and run.trace.points:
                try:
                    outcome.label, outcome.reason = await judge(question, run.trace, services)
                except LLMError as error:
                    outcome.reason = f"judge failed: {type(error).__name__}"
            outcomes.append(outcome)
            if progress:
                progress(len(outcomes), len(questions))

    await asyncio.gather(*(one(q) for q in questions))
    return sorted(outcomes, key=lambda o: o.question.qid)


def summarise(outcomes: Sequence[AnswerOutcome]) -> dict[str, Any]:
    labels = Counter(o.label or "unlabelled" for o in outcomes)
    answerable = [o for o in outcomes if o.question.answerable]
    unanswerable = [o for o in outcomes if not o.question.answerable]
    ends = [o.trace.timings_ms.get("end", 0) for o in outcomes]
    firsts = [o.first_point_ms for o in outcomes if o.first_point_ms is not None]
    drafts = [d for o in outcomes for d in o.trace.drafts]
    return {
        "n": len(outcomes),
        "labels": {label: labels.get(label, 0) for label in (*LABELS, "unlabelled")},
        "declined_correctly_share": _share(unanswerable, lambda o: o.label == "declined_correctly"),
        "declined_wrongly_share": _share(answerable, lambda o: o.label == "declined_wrongly"),
        "points_dropped_by_code": sum(1 for d in drafts if not d.code_ok),
        "points_dropped_by_check": sum(1 for d in drafts if d.code_ok and d.supported is False),
        "points_shown": sum(len(o.trace.points) for o in outcomes),
        "code_problems": sum(len(o.code_problems) for o in outcomes),
        "median_first_point_ms": int(statistics.median(firsts)) if firsts else None,
        "median_total_ms": int(statistics.median(ends)) if ends else None,
    }


def _share(items: Sequence[AnswerOutcome], test: Callable[[AnswerOutcome], bool]) -> float | None:
    return round(sum(1 for o in items if test(o)) / len(items), 3) if items else None


def write_traces(outcomes: Sequence[AnswerOutcome], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "traces.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for o in outcomes:
            row = {
                "qid": o.question.qid,
                "question": o.question.question,
                "answerable": o.question.answerable,
                "decision": o.trace.decision.value if o.trace.decision else None,
                "label": o.label,
                "reason": o.reason,
                "first_point_ms": o.first_point_ms,
                "timings_ms": o.trace.timings_ms,
                "error": o.trace.error,
                **answer_json(o.trace),
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path
