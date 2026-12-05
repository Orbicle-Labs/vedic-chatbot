"""Session C's deep check, replayed over a judged run's deep answers (C4.2, C's line c033bd4).

The deep path's wrongs of 5 Dec were single sentences about how passages stand to each other,
which `check_deep` passed. A new prompt version for it is measured without a new run: each
deep answer's shown sentences go to `check_deep` again, once per answer, with the titles the
live path gives (`document_titles` of the cited passages). In reading order a sentence drops
when its new verdict is `partly` or `not_supported`, when the call gave it no verdict (D-68
withholds an unchecked sentence), or when it points elsewhere beside the last sentence kept
(`points_elsewhere`, with `replay`'s rule for the first). The decision is taken again by
`replay.decided`, on whole counts: a run's answers keep a deep answer's sentences flat, with
no part number, so a part left with nothing cannot be seen (C's rule, q2033).

A call that fails is counted and its answer kept as the run showed it. It does not fall back
to Haiku as the live path does, so two prompt versions stay comparable (C, 5 Dec).

What this module keeps and writes holds IDs, positions, verdict words and counts, never text.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from vedic.answer.checks import points_elsewhere
from vedic.answer.deep_check import ROLE, CheckOut, user_message
from vedic.contracts.models import Passage, Sentence
from vedic.evals.misses import on_deep_path
from vedic.evals.replay import NOTHING_SHOWN, REPLAYED, decided
from vedic.evals.runner import Answered, Trace
from vedic.llm import GatewayError, SpendCapReached
from vedic.llm.gateway import complete_structured

Verdict = Literal["supported", "partly", "not_supported"]
DROPPING: frozenset[str] = frozenset({"partly", "not_supported"})
# What one check of a deep answer is estimated at, before it is asked: about the 95th
# percentile of 301 `check_deep` calls in the call log of 3 to 5 Dec (median $0.0255,
# 95th $0.0471, highest $0.0752).
USD_PER_CHECK = 0.05
TOKENS_PER_CHECK = 9_000
AT_ONCE = 4  # checks in flight together


class Checked(BaseModel):
    """One answer's verdicts by sentence number (from 1), or the failure of its call."""

    model_config = ConfigDict(frozen=True)

    qid: str
    verdicts: dict[int, Verdict] = Field(default_factory=dict)
    failed: str | None = None  # the gateway error's class name


class DeepReplayed(BaseModel):
    """One deep answer after the replay: its new decision, the positions of the shown
    sentences that drop (1-based), why each dropped, and the sentences kept."""

    model_config = ConfigDict(frozen=True)

    qid: str
    decision: str
    dropped: tuple[int, ...]
    why: dict[str, int]  # support, unchecked, attribution -> sentences
    sentences: tuple[Sentence, ...]


def deep_answers(answers: Sequence[Answered], traces: Mapping[str, Trace]) -> list[Answered]:
    """The answers the deep path wrote and showed: an answer or a partial one."""
    return [
        a
        for a in answers
        if a.qid in traces
        and on_deep_path(traces[a.qid])
        and a.decision in REPLAYED
        and a.sentences
    ]


async def check(answer: Answered, titles: Mapping[str, str], prompt: tuple[str, int]) -> Checked:
    """One `check_deep` call on the answer's shown sentences, with no fallback. A full daily
    cap stops the replay (batch jobs fail loudly); any other failure is counted."""
    try:
        out = await complete_structured(
            ROLE, prompt, user_message(answer.sentences, titles), CheckOut
        )
    except SpendCapReached:
        raise
    except GatewayError as error:
        return Checked(qid=answer.qid, failed=type(error).__name__)
    verdicts: dict[int, Verdict] = {v.n: v.verdict for v in out.value.verdicts}
    return Checked(qid=answer.qid, verdicts=verdicts)


async def check_all(
    answers: Sequence[Answered],
    titles: Mapping[str, str],
    prompt: tuple[str, int],
    at_once: int = AT_ONCE,
) -> list[Checked]:
    """Every answer checked, a few at a time, in the answers' order."""
    gate = asyncio.Semaphore(at_once)

    async def one(answer: Answered) -> Checked:
        async with gate:
            return await check(answer, titles, prompt)

    return list(await asyncio.gather(*(one(a) for a in answers)))


def replay(
    answer: Answered,
    trace: Trace,
    checked: Checked,
    passages: Mapping[str, Passage],
) -> DeepReplayed | None:
    """The answer after its new verdicts, or None when its call failed: it keeps its mark."""
    if checked.failed is not None:
        return None
    kept: list[Sentence] = []
    dropped: list[int] = []
    why: Counter[str] = Counter()
    for n, sentence in enumerate(answer.sentences, start=1):
        verdict = checked.verdicts.get(n)
        if verdict is None:
            reason: str | None = "unchecked"
        elif verdict in DROPPING:
            reason = "support"
        else:
            previous = kept[-1] if kept else (NOTHING_SHOWN if n > 1 else None)
            pointing = previous is not None and points_elsewhere(sentence, previous, passages)
            reason = "attribution" if pointing else None
        if reason is None:
            kept.append(sentence)
        else:
            dropped.append(n)
            why[reason] += 1
    return DeepReplayed(
        qid=answer.qid,
        decision=decided(answer, trace, kept=len(kept), dropped=len(dropped)),
        dropped=tuple(dropped),
        why=dict(why),
        sentences=tuple(kept),
    )


def verdict_counts(checked: Sequence[Checked], answers: Mapping[str, Answered]) -> dict[str, int]:
    """Every shown sentence's new verdict counted, "none" for a sentence the call left out,
    and the failed calls apart."""
    out: Counter[str] = Counter()
    for c in checked:
        if c.failed is not None:
            out["failed_calls"] += 1
            continue
        for n in range(1, len(answers[c.qid].sentences) + 1):
            out[c.verdicts.get(n, "none")] += 1
    return dict(sorted(out.items()))
