"""Session C's attribution check, replayed over a judged run's shown sentences (C4.2).

C's NEED of 4 Dec: a change that only drops sentences can be read without a new run. Each
answer's shown sentences are checked again in order with today's `points_elsewhere`, the
decision is taken again by the rule of `decide`, and only the answers that change go to the
judge. Every other answer keeps the mark it has in the run.

The first shown sentence is not checked. Live, when a sentence was written and dropped before
it, it is checked against nothing shown, and a pointing word there drops it; a run's files
cannot tell whether that happened. So the questions C names are replayed a second time
without their first shown sentence, each later sentence checked as the pipeline would, and
the reading is given at both ends.

What this module keeps and writes holds IDs, positions and counts, never text.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from vedic.answer.checks import points_elsewhere
from vedic.contracts.models import Decision, Passage, Sentence
from vedic.evals.runner import Answered, Trace

# The judge's question ID of an answer's second version, without its first shown sentence.
WITHOUT = "~without_first"
REPLAYED = (Decision.ANSWERED.value, Decision.PARTIAL.value)
ENDS = ("with_first", "without_first")
NOTHING_SHOWN = Sentence(text="")  # cites nothing, so every cited source is new beside it


class Replayed(BaseModel):
    """One answer after the replay: its new decision, the positions of the shown sentences
    the check drops (1-based, as answers.jsonl holds them), and the sentences kept."""

    model_config = ConfigDict(frozen=True)

    qid: str
    decision: str
    dropped: tuple[int, ...]
    sentences: tuple[Sentence, ...]


def replay(
    answer: Answered,
    trace: Trace,
    passages: Mapping[str, Passage],
    *,
    without_first: bool = False,
) -> Replayed | None:
    """None for an answer the check cannot change: a decline, a reply by code, an error.

    The decision follows `decide` (ARCHITECTURE 8.4): written is the shown sentences plus the
    ones the run's checks dropped (the trace's counts). Nothing kept is a decline; more than
    half dropped, or a gap the writer reported, is partial. A partial answer stays partial.
    A deep answer is decided the same way, on its whole counts: a part left with nothing
    would start a second writing round live, which a replay cannot (C's rule, q2033)."""
    if answer.decision not in REPLAYED or not answer.sentences:
        return None
    kept: list[Sentence] = []
    dropped: list[int] = []
    for n, sentence in enumerate(answer.sentences, start=1):
        if without_first and n == 1:
            dropped.append(n)
            continue
        # As the pipeline's `_before`: the last sentence shown; with none shown yet after a
        # sentence was dropped, nothing, so a pointing word points at nothing; the very first
        # sentence is not checked.
        previous = kept[-1] if kept else (NOTHING_SHOWN if n > 1 else None)
        if previous is not None and points_elsewhere(sentence, previous, passages):
            dropped.append(n)
        else:
            kept.append(sentence)
    return Replayed(
        qid=answer.qid,
        decision=decided(answer, trace, kept=len(kept), dropped=len(dropped)),
        dropped=tuple(dropped),
        sentences=tuple(kept),
    )


def decided(answer: Answered, trace: Trace, *, kept: int, dropped: int) -> str:
    """The decision again, by `decide`'s table on the answer's whole counts: written is the
    shown sentences plus the ones the run's checks dropped (the trace's counts). Nothing kept
    is a decline; more than half dropped, or a gap the writer reported, is partial; a partial
    answer stays partial."""
    before = sum(trace.dropped.values())
    written = len(answer.sentences) + before
    if not kept:
        return Decision.DECLINED.value
    if (
        answer.decision == Decision.PARTIAL.value
        or (before + dropped) * 2 > written
        or trace.gap_reported is True
    ):
        return Decision.PARTIAL.value
    return Decision.ANSWERED.value


def positions(dropped: tuple[int, ...]) -> str:
    """'3-5,8' for (3, 4, 5, 8): C's form, so two lists compare by eye."""
    runs: list[list[int]] = []
    for n in dropped:
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    return ",".join(f"{r[0]}-{r[-1]}" if len(r) > 2 else ",".join(map(str, r)) for r in runs)


NO_LABEL = "no_label"  # an answer by code, one the judge left unmarked, or an error


def counts(
    labels: Mapping[str, str | None], groups: Mapping[str, str], names: Sequence[str] = ()
) -> dict[str, dict[str, int]]:
    """Each group's labels counted, and every question under "all". Every name in `names` is
    there, at 0 when no question has it, and so is NO_LABEL."""
    out: dict[str, Counter[str]] = {"all": Counter()}
    for qid, label in labels.items():
        name = label or NO_LABEL
        out["all"][name] += 1
        out.setdefault(groups.get(qid) or "unknown", Counter())[name] += 1
    fixed = (*names, NO_LABEL) if names else ()
    return {
        group: {name: c[name] for name in fixed} | dict(sorted(c.items()))
        for group, c in sorted(out.items())
    }


def flips(run: Mapping[str, str | None], again: Mapping[str, str | None]) -> dict[str, int]:
    """For answers marked again: "same" and each "before -> after" pair, most first."""
    pairs = Counter(
        "same" if run.get(q) == label else f"{run.get(q) or NO_LABEL} -> {label or NO_LABEL}"
        for q, label in again.items()
    )
    return dict(pairs.most_common())


def labels_of(
    qids: Sequence[str],
    run: Mapping[str, str | None],
    ends: Mapping[str, Mapping[str, str | None]],
) -> dict[str, dict[str, str | None]]:
    """Each question's label in the run and at each end, so a reader sees which answers moved
    a count and whether a few of them alone decide it."""
    return {
        qid: {"run": run.get(qid), **{end: labels.get(qid) for end, labels in ends.items()}}
        for qid in sorted(set(qids))
    }


def readings(
    run: Mapping[str, str | None],
    with_first: Mapping[str, str | None],
    without_first: Mapping[str, str | None],
) -> dict[str, dict[str, str | None]]:
    """The labels at both ends: the run's, with the replayed answers' labels over them, and at
    the second end also the labels of the answers replayed without their first sentence."""
    first = {**run, **with_first}
    return {"with_first": first, "without_first": {**first, **without_first}}
