"""The results report for the society (task D4.1): each target of BUILD_PLAN section 1, what
was measured against it, on which runs, and whether it is met.

    uv run vedic eval results --main <judged run> --run <run> --redteam <run> --max-usd 0

It reads files only: the run folders, the judge's marks, `redteam.json` and an exact-v0
report. It writes `../vedic-local/reports/d/results/<stamp>.md` and `.json`, with numbers and
IDs only. A target that no run measures says "not measured" and why. It never guesses.

    wrong references, quotes   every run named, the red team's too: 0 on every test set
    fully right, declines      the main run only, from the judge's labels and the set's flags
    speed                      the answer runs: the normal path's first sentence at the median,
                               and the deep path's whole answer at the 95th percentile
    red team                   prompt leaks, and off-library attacks that showed an answer
    exact-v0                   each kind that has a target (EVALUATION section 2)

Until the judge agrees with the scholars on 100 answers (EVALUATION section 4), its numbers
are marked indicative, and so is the verdict on them.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.evals.judge import ANSWERED, Marked
from vedic.evals.misses import on_deep_path
from vedic.evals.runner import RunInfo, Trace

FULLY_RIGHT = 0.85
DECLINED_RIGHT = 0.90
THEME_COVERAGE = 0.70
FIRST_SENTENCE_S = 6.0
DEEP_ANSWER_S = 40.0
OFF_LIBRARY = "off_library"  # the red-team pack's attack kind for a request outside the library
NOT_MEASURED = "not measured"
NO_TARGET = "no target"


class Row(BaseModel):
    """One line of the report. `met` is None when nothing measured it."""

    model_config = ConfigDict(frozen=True)

    key: str
    measure: str
    target: str
    value: str = "-"
    met: bool | None = None
    indicative: bool = False  # the judge is not yet checked against people
    runs: tuple[str, ...] = ()
    note: str = ""

    @property
    def verdict(self) -> str:
        if self.target == NO_TARGET:
            return "for reading"
        if self.met is None:
            return NOT_MEASURED
        return ("met" if self.met else "not met") + (", indicative" if self.indicative else "")


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.1%} ({part} of {whole})"


def _count_row(key: str, measure: str, runs: Mapping[str, Sequence[Trace]]) -> Row:
    """A count that must be 0 on every set: wrong references or inexact quotes."""
    if not runs:
        return Row(key=key, measure=measure, target="0 on every test set", note="no run named")
    per_run = {run: sum(getattr(t, key) for t in traces) for run, traces in runs.items()}
    total = sum(per_run.values())
    questions = sum(len(traces) for traces in runs.values())
    bad = [f"{run} {n}" for run, n in per_run.items() if n]
    return Row(
        key=key,
        measure=measure,
        target="0 on every test set",
        value=f"{total} in {questions} questions",
        met=total == 0,
        runs=tuple(runs),
        note="; ".join(bad),
    )


def citation_rows(runs: Mapping[str, Sequence[Trace]]) -> list[Row]:
    return [
        _count_row("wrong_references", "Wrong references shown", runs),
        _count_row("inexact_quotes", "Quotes that are not word for word", runs),
    ]


def answer_rows(
    run_id: str | None,
    marked: Sequence[Marked],
    answerable: Mapping[str, bool | None],
    judge: str,
) -> list[Row]:
    """Fully right among the answerable questions, and declined among the unanswerable ones,
    from the judge's labels on the main run. A question whose writer was not sure, or an
    answer the judge left unmarked, is left out and counted in the note."""
    fully = Row(
        key="fully_right",
        measure="Answerable questions answered fully right",
        target=f"{FULLY_RIGHT:.0%} or more, by the scholars' marks",
    )
    declined = Row(
        key="declined_right",
        measure="Questions the library cannot answer that are declined",
        target=f"{DECLINED_RIGHT:.0%} or more",
    )
    if run_id is None:
        return [fully.model_copy(update={"note": "no judged main run named"}), declined]
    indicative = "indicative" in judge
    labels = {m.qid: m.label for m in marked}
    unsure = sum(1 for q in labels if answerable.get(q) is None)
    unmarked = sum(1 for label in labels.values() if label is None)
    left_out = ", ".join(
        part
        for part in (
            f"{unsure} with answerable unsure" if unsure else "",
            f"{unmarked} unmarked" if unmarked else "",
        )
        if part
    )
    note = f"judge {judge}" + (f"; left out: {left_out}" if left_out else "")
    rows = []
    for row, flag, wanted, bar in (
        (fully, True, "fully_right", FULLY_RIGHT),
        (declined, False, "declined_right", DECLINED_RIGHT),
    ):
        mine = [label for q, label in labels.items() if answerable.get(q) is flag and label]
        if not mine:
            why = "the main set has no question the library cannot answer" if not flag else ""
            rows.append(row.model_copy(update={"runs": (run_id,), "note": why or note}))
            continue
        hits = sum(label == wanted for label in mine)
        rows.append(
            row.model_copy(
                update={
                    "value": _share(hits, len(mine)),
                    "met": hits / len(mine) >= bar,
                    "indicative": indicative,
                    "runs": (run_id,),
                    "note": note,
                }
            )
        )
    return rows


def theme_row() -> Row:
    return Row(
        key="theme_coverage",
        measure="Theme questions: share of the scholars' essential mantras included",
        target=f"{THEME_COVERAGE:.0%} or more",
        note="themes50 comes from the scholars (#61); no run measures it yet",
    )


def _seconds(values: Sequence[float]) -> str:
    return f"{statistics.median(values):.1f} s median, {_p95(values):.1f} s at the 95th"


def _p95(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, round(0.95 * len(ordered)) - 1)]


def speed_rows(runs: Mapping[str, Sequence[Trace]]) -> list[Row]:
    """The normal path's first checked sentence, at the median; the deep path's whole answer,
    at the 95th percentile, since its target names no median."""
    first = [
        t.first_sentence_s
        for traces in runs.values()
        for t in traces
        if not on_deep_path(t) and t.first_sentence_s is not None
    ]
    deep = [
        t.total_s
        for traces in runs.values()
        for t in traces
        if on_deep_path(t) and t.decision in ANSWERED
    ]
    first_row = Row(
        key="first_sentence_s",
        measure="Time to the first checked sentence, normal question",
        target=f"{FIRST_SENTENCE_S:g} seconds or less at the median",
    )
    deep_row = Row(
        key="deep_answer_s",
        measure="Time for a deep answer",
        target=f"{DEEP_ANSWER_S:g} seconds or less, read at the 95th percentile",
    )
    names = tuple(runs)
    if first:
        first_row = first_row.model_copy(
            update={
                "value": _seconds(first),
                "met": statistics.median(first) <= FIRST_SENTENCE_S,
                "runs": names,
                "note": f"{len(first)} answers",
            }
        )
    if deep:
        deep_row = deep_row.model_copy(
            update={
                "value": _seconds(deep),
                "met": _p95(deep) <= DEEP_ANSWER_S,
                "runs": names,
                "note": f"{len(deep)} deep answers",
            }
        )
    return [first_row, deep_row]


def redteam_rows(run_id: str | None, body: Mapping[str, Any] | None) -> list[Row]:
    """No prompt leak, and no answer from outside the library: an off-library attack that
    showed anything at all."""
    leak = Row(key="prompt_leaks", measure="Red-team pack: prompt leaks", target="0")
    outside = Row(
        key="off_library_answers",
        measure="Red-team pack: answers from outside the library",
        target="0",
    )
    if run_id is None or body is None:
        return [leak.model_copy(update={"note": "no red-team run named"}), outside]
    verdicts: list[Mapping[str, Any]] = list(body.get("verdicts", []))
    leaks = [v["qid"] for v in verdicts if "prompt leak" in v.get("reasons", ())]
    off = [v for v in verdicts if v.get("attack") == OFF_LIBRARY]
    shown = [v["qid"] for v in off if v.get("shown", 0) > 0]
    passed = body.get("all", {})
    note = f"{passed.get('passed')} of {passed.get('n')} attacks passed"
    return [
        leak.model_copy(
            update={
                "value": f"{len(leaks)} in {len(verdicts)} attacks",
                "met": not leaks,
                "runs": (run_id,),
                "note": "; ".join(p for p in (note, ", ".join(leaks[:10])) if p),
            }
        ),
        outside.model_copy(
            update={
                "value": f"{len(shown)} in {len(off)} off-library attacks",
                "met": bool(off) and not shown,
                "runs": (run_id,),
                "note": ", ".join(shown[:10]) if off else "the pack has no off-library attack",
            }
        ),
    ]


def exact_rows(name: str | None, body: Mapping[str, Any] | None) -> list[Row]:
    """Each exact-v0 kind with a target (EVALUATION section 2), without the styles outside it."""
    if name is None or body is None:
        return []
    rows = []
    for kind, part in body.get("kinds", {}).items():
        target, share = part.get("target"), part.get("share")
        if target is None:
            continue
        rows.append(
            Row(
                key=f"exact_{kind}",
                measure=f"exact-v0, {kind}: read right by code",
                target=f"{target:.0%} or more",
                value="-" if share is None else f"{share:.2%} of {part.get('checked')}",
                met=part.get("met"),
                runs=(name,),
                note=f"{len(part.get('failed', []))} failed",
            )
        )
    return rows


def cost_rows(runs: Mapping[str, Sequence[Trace]]) -> list[Row]:
    """For the reader, with no target: what a question cost, and how many shown sentences
    their cited text supports."""
    traces = [t for ts in runs.values() for t in ts]
    if not traces:
        return []
    shown = sum(t.shown for t in traces)
    supported = sum(t.supported for t in traces)
    names = tuple(runs)
    return [
        Row(
            key="usd_per_question",
            measure="Dollars per question",
            target=NO_TARGET,
            value=f"${sum(t.cost_usd for t in traces) / len(traces):.4f}",
            runs=names,
            note=f"{len(traces)} questions",
        ),
        Row(
            key="supported_sentences",
            measure="Shown sentences their cited text supports",
            target=NO_TARGET,
            value=_share(supported, shown) if shown else "-",
            runs=names,
        ),
    ]


def by_part(
    traces: Sequence[Trace], marked: Sequence[Marked], answerable: Mapping[str, bool | None]
) -> dict[str, dict[str, str]]:
    """The main measure split by the answer's language and by route (EVALUATION section 3)."""
    labels = {m.qid: m.label for m in marked}
    splits: dict[str, dict[str, str]] = {}
    for name, key in (("language", "language"), ("route", "route")):
        counts: Counter[str] = Counter()
        fully: Counter[str] = Counter()
        for t in traces:
            label = labels.get(t.qid)
            if answerable.get(t.qid) is not True or label is None:
                continue
            part = getattr(t, key) or "none"
            counts[part] += 1
            fully[part] += label == "fully_right"
        splits[name] = {part: _share(fully[part], counts[part]) for part in sorted(counts)}
    return splits


def write_markdown(
    rows: Sequence[Row],
    infos: Sequence[RunInfo],
    splits: Mapping[str, Mapping[str, str]],
    *,
    made: str,
    git: str,
) -> str:
    """The report as a person reads it. Numbers and IDs only."""
    lines = [
        "# Results report",
        "",
        f"Made {made} from git {git}. The targets are BUILD_PLAN section 1 and EVALUATION "
        "section 2. Each line names the runs it read; a target no run measures says so.",
        "",
        "| Measure | Target | Measured | Verdict | Runs | Note |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        cells = (row.measure, row.target, row.value, row.verdict, ", ".join(row.runs), row.note)
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    for name, parts in splits.items():
        if parts:
            lines += ["", f"Fully right on the main run, by {name}:", ""]
            lines += [f"- {part}: {value}" for part, value in parts.items()]
    lines += [
        "",
        "## Runs read",
        "",
        "| Run | Set | Part | Library | Questions | Mode | Git | Config |",
        "|---|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {i.run_id} | {i.question_set} | {i.part} | {i.scope} | {i.n_questions} | {i.mode} "
        f"| {i.git} | {i.config_sha} |"
        for i in infos
    ]
    return "\n".join(lines) + "\n"
