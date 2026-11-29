"""The model steps of the pipeline: plan, select, verify, approved-answer match.

Each builds the user message from typed values, calls the gateway with its role and
prompt, and returns a typed value. Prompts live in ``prompts/<role>/``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vedic.contracts import Plan
from vedic.llm import Gateway, load_prompt
from vedic.search.indexes import Indexes
from vedic.search.search import Candidate

from .cite import cited_context
from .read import ReadSet
from .write import DraftPoint

MAX_QUERIES = 3


@dataclass(frozen=True, slots=True)
class Turn:
    """An earlier turn of the conversation, as the plan step sees it."""

    question: str
    mantra_ids: tuple[str, ...] = ()


async def plan_question(
    question: str, history: Sequence[Turn], *, gateway: Gateway, request_id: str | None
) -> tuple[Plan, tuple[str, ...]]:
    """The plan, and the mantra ids a follow-up refers to (checked against the history)."""
    prompt = load_prompt("plan")
    lines = []
    for number, turn in enumerate(history, start=1):
        shown = ", ".join(turn.mantra_ids) if turn.mantra_ids else "none"
        lines.append(f"Earlier question {number}: {turn.question}\nMantras shown: {shown}")
    lines.append(f"Question: {question}")
    reply = await gateway.generate(
        "plan",
        system=prompt.text,
        user="\n\n".join(lines),
        schema=prompt.schema,
        request_id=request_id,
        prompt=prompt.id,
    )
    data = reply.parsed
    shown_before = {m for turn in history for m in turn.mantra_ids}
    follow_up = tuple(m for m in data.get("mantra_ids", []) if m in shown_before)
    plan = Plan(
        language=str(data["language"] or "en"),
        script=str(data["script"] or "Latn"),
        standalone_question=str(data["standalone_question"] or question),
        hindi=data.get("hindi") or None,
        english=data.get("english") or None,
        queries=tuple(q for q in data.get("queries", []) if q)[:MAX_QUERIES],
        out_of_scope=bool(data["out_of_scope"]),
        unclear=bool(data["unclear"]),
        clarify_question=data.get("clarify_question") or None,
        broad=bool(data["broad"]),
        wording=bool(data["wording"]),
    )
    return plan, follow_up


def query_forms(plan: Plan, question: str) -> list[str]:
    forms = [question, plan.standalone_question, plan.hindi, plan.english, *plan.queries]
    return list(dict.fromkeys(f.strip() for f in forms if f and f.strip()))


def selector_cards(
    candidates: Sequence[Candidate],
    indexes: Indexes,
    snippets: Mapping[str, str],
    reference: Mapping[str, str],
    snippet_chars: int,
) -> str:
    lines = []
    for number, candidate in enumerate(candidates, start=1):
        info = indexes.mantras.get(candidate.mantra_id)
        deity = info.devata if info else ""
        snippet = snippets.get(candidate.mantra_id, "")[:snippet_chars]
        lines.append(
            f"[{number}] {reference.get(candidate.mantra_id, candidate.mantra_id)}"
            f" | deity: {deity or '-'}\n{snippet}"
        )
    return "\n\n".join(lines)


async def select_mantras(
    plan: Plan,
    candidates: Sequence[Candidate],
    cards: str,
    *,
    keep_at_most: int,
    gateway: Gateway,
    request_id: str | None,
) -> tuple[list[str], bool]:
    prompt = load_prompt("select")
    user = (
        f"Question: {plan.standalone_question}\n"
        + (f"In English: {plan.english}\n" if plan.english else "")
        + f"Keep at most {keep_at_most}.\n\nResults:\n\n{cards}"
    )
    reply = await gateway.generate(
        "select",
        system=prompt.text,
        user=user,
        schema=prompt.schema,
        request_id=request_id,
        prompt=prompt.id,
    )
    keep: list[str] = []
    for number in reply.parsed.get("keep", []):
        if isinstance(number, int) and 1 <= number <= len(candidates):
            mantra_id = candidates[number - 1].mantra_id
            if mantra_id not in keep:
                keep.append(mantra_id)
    return keep[:keep_at_most], bool(reply.parsed.get("can_answer")) and bool(keep)


async def verify_point(
    point: DraftPoint,
    read_set: ReadSet,
    *,
    neighbours: int,
    gateway: Gateway,
    request_id: str | None,
) -> tuple[bool, str]:
    prompt = load_prompt("verify")
    user = f"Point: {point.claim}\n\nCited sentences:\n{cited_context(point, read_set, neighbours)}"
    reply = await gateway.generate(
        "verify",
        system=prompt.text,
        user=user,
        schema=prompt.schema,
        request_id=request_id,
        prompt=prompt.id,
    )
    return bool(reply.parsed.get("supported")), str(reply.parsed.get("reason") or "")


async def same_question(
    question: str, approved_question: str, *, gateway: Gateway, request_id: str | None
) -> bool:
    prompt = load_prompt("approved_match")
    reply = await gateway.generate(
        "approved_match",
        system=prompt.text,
        user=f"First question: {question}\nSecond question: {approved_question}",
        schema=prompt.schema,
        request_id=request_id,
        prompt=prompt.id,
    )
    return bool(reply.parsed.get("same"))
