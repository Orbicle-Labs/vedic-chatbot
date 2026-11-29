"""The deep path's writing and checking (ARCHITECTURE 6.3, steps D5 to D7, tasks C3.3 and C3.4).

The pipeline runs the steps and sends the events. This module holds what lies between:

- `write_parts`: the deep writer on the passages read, with the code checks on each sentence
  as it comes (source, exact quote, language, a mantra named but not cited).
- `check_parts`: one Opus call on every sentence that passed the code checks (`check_deep`).
- `gap_parts`: the parts with nothing left to show after the checks. They get one more round:
  the next mantras of their own sub-question's search, read and written again (D7, once).

A deep answer is shown only after its check, so nothing here streams to the page.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from vedic.answer.checks import SentenceRules, check_sentence
from vedic.answer.collect import Collected
from vedic.answer.deep_check import check_deep
from vedic.answer.deep_writer import PROMPT as DEEP_PROMPT
from vedic.answer.deep_writer import write_deep
from vedic.answer.writer import documents_for
from vedic.contracts.models import Passage, Sentence
from vedic.llm import CallEnded, Document, Reply, Truncated

GAP_MANTRAS = 5  # the next mantras of a part's own search, read in the gap round


class PartSentence(BaseModel):
    """A written sentence and the number of the part it belongs to."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    part: int
    sentence: Sentence


class Written(BaseModel):
    """What the deep writer gave, with every sentence's code checks done."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    sentences: tuple[PartSentence, ...] = ()
    replies: tuple[Reply, ...] = ()
    ended: tuple[CallEnded, ...] = ()
    gap_reported: bool = False
    not_in_passages: bool = False


async def write_parts(
    question: str,
    parts: Sequence[str],
    passages: Sequence[Passage],
    *,
    language: str,
    script: str,
    titles: Mapping[str, str],
    documents: Mapping[str, Document] | None = None,
    prompt: tuple[str, int] = DEEP_PROMPT,
) -> Written:
    """Write the parts from these passages and set each sentence's source and exact-quote
    checks. A cut-off writer keeps the whole sentences it gave and reports a gap."""
    by_id = {p.passage_id: p for p in passages}
    docs = documents or {d.passage_id: d for d in documents_for(passages, titles)}
    out: list[PartSentence] = []
    replies: list[Reply] = []
    ended: list[CallEnded] = []
    gap = not_in = False
    try:
        async for event in write_deep(
            question,
            parts,
            passages,
            language=language,
            script=script,
            titles=titles,
            prompt=prompt,
        ):
            if event.sentence is not None:
                checked = check_sentence(event.sentence, by_id, docs)
                out.append(PartSentence(part=event.part, sentence=checked))
            else:
                gap, not_in = event.gap_reported, event.not_in_passages
                if event.reply is not None:
                    replies.append(event.reply)
    except Truncated as cut:
        ended.append(cut)
        gap = True
    return Written(
        sentences=tuple(out),
        replies=tuple(replies),
        ended=tuple(ended),
        gap_reported=gap,
        not_in_passages=not_in,
    )


async def check_parts(
    written: Sequence[PartSentence], titles: Mapping[str, str], rules: SentenceRules
) -> tuple[list[PartSentence], tuple[Reply, ...], tuple[CallEnded, ...]]:
    """Opus's check on every sentence that passed the code checks. The others keep their
    failed checks and are not sent, so they are not paid for."""
    to_check = [i for i, w in enumerate(written) if rules.dropped_by(w.sentence) is None]
    checked = await check_deep([written[i].sentence for i in to_check], titles)
    result = list(written)
    for index, sentence in zip(to_check, checked.sentences, strict=True):
        result[index] = PartSentence(part=written[index].part, sentence=sentence)
    return result, checked.replies, checked.ended


def gap_parts(written: Sequence[PartSentence], count: int, rules: SentenceRules) -> list[int]:
    """The parts with no sentence left to show (before the attribution check, which needs
    the reading order)."""
    shown = {w.part for w in written if rules.dropped_by(w.sentence) is None}
    return [part for part in range(1, count + 1) if part not in shown]


def next_mantras(
    collected: Collected, parts: Sequence[int], read: set[str], *, per_part: int = GAP_MANTRAS
) -> list[str]:
    """For each part of the gap round, the next mantras of its own search not read yet."""
    chosen: dict[str, None] = {}
    for part in parts:
        ranking = collected.rankings[part - 1] if part - 1 < len(collected.rankings) else ()
        fresh = [m for m in ranking if m not in read and m not in chosen]
        chosen.update(dict.fromkeys(fresh[:per_part]))
    return list(chosen)


def renumbered(written: Written, parts: Sequence[int]) -> Written:
    """The gap round writes only the missing parts, numbered from 1. Give each sentence the
    number of its part in the whole answer."""
    moved = tuple(
        PartSentence(part=parts[min(w.part, len(parts)) - 1], sentence=w.sentence)
        for w in written.sentences
    )
    return written.model_copy(update={"sentences": moved})
