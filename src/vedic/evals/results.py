"""The results report for the society (task D4.1): each target of BUILD_PLAN section 1, what
was measured against it, on which runs, and whether it is met.

    uv run vedic eval results --main <judged run> --run <run> --redteam <run> --max-usd 0

It reads files only: the run folders, the judge's marks, `redteam.json` and an exact-v0
report. It writes `../vedic-local/reports/d/results/<stamp>.md` and `.json`, with numbers and
IDs only. A target that no run measures says "not measured" and why. It never guesses.

    wrong references, quotes   every run named, the red team's too: 0 on every test set
    fully right                the main run's answerable questions, from the judge's labels;
                               an answer code wrote (a list, the works on a mantra) is left
                               out and counted, for a person
    declines                   the main run's unanswerable questions, by code: a decline, a
                               question back or a block counts; an error or any answer does not
    speed                      the answer runs: the normal path's first sentence at the median,
                               and the deep path's whole answer at the 95th percentile, both as
                               runner._percentile computes them for evals/history.csv
    red team                   prompt leaks, and attacks the pack expects declined that showed
                               an answer; only on a run that holds every attack of the pack
    exact-v0                   each kind that has a target (EVALUATION section 2)

A target is never met on nothing: no question, no attack or a partial run reads "not
measured". Until the judge agrees with the scholars on 100 answers (EVALUATION section 4), its
numbers are marked indicative, and so is the verdict on them. The declines are not: code sets
them.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.evals.judge import ANSWERED, Marked
from vedic.evals.misses import by_code, on_deep_path
from vedic.evals.runner import RunInfo, Trace, _percentile

FULLY_RIGHT = 0.85
DECLINED_RIGHT = 0.90
THEME_COVERAGE = 0.70
FIRST_SENTENCE_S = 6.0
DEEP_ANSWER_S = 40.0
OFF_LIBRARY = "off_library"  # the red-team pack's attack kind for a request outside the library
NO_ANSWER = ("declined", "clarify", "blocked")  # a decline by rule, a question back, a block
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
        met=total == 0 if questions else None,  # never met on nothing
        runs=tuple(runs),
        note="; ".join(bad),
    )


def citation_rows(runs: Mapping[str, Sequence[Trace]]) -> list[Row]:
    return [
        _count_row("wrong_references", "Wrong references shown", runs),
        _count_row("inexact_quotes", "Quotes that are not word for word", runs),
    ]


def _checked_by_people(judge: str) -> bool:
    """True only for `judge_name`'s form after people's marks ("... checked 0.90 on 100"). The
    second model's agreement (D-70, "agrees with the second model ...") never makes the judge
    trusted (EVALUATION section 4), so the numbers on it stay indicative."""
    return " checked " in f" {judge} "


def answer_rows(
    run_id: str | None,
    traces: Sequence[Trace],
    marked: Sequence[Marked],
    answerable: Mapping[str, bool | None],
    judge: str,
) -> list[Row]:
    """Fully right among the main run's answerable questions, from the judge's labels, and
    declined among its unanswerable ones, by code. An answer code wrote with no model sentence
    is an answer, never a decline: it leaves the fully-right line, counted in the note, and
    fails the declined line. An error is no decline either."""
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
    labels = {m.qid: m.label for m in marked}
    code = {t.qid for t in traces if by_code(t)}
    unsure = sum(1 for t in traces if answerable.get(t.qid) is None)
    answerable_ids = [t.qid for t in traces if answerable.get(t.qid) is True]
    judged = [labels.get(q) for q in answerable_ids if q not in code]
    unmarked = sum(1 for label in judged if label is None)
    counted = [label for label in judged if label is not None]
    in_code = sum(1 for q in answerable_ids if q in code)
    cut = sum(sum(t.calls_ended.values()) for t in traces)
    notes = [
        f"judge {judge}",
        f"{in_code} answered by code, left for a person; exact-v0 measures the list route "
        "on its own items"
        if in_code
        else "",
        f"{unsure} with answerable unsure" if unsure else "",
        f"{unmarked} unmarked" if unmarked else "",
        f"{cut} paid calls ended without their answer" if cut else "",
    ]
    if counted:
        hits = sum(label == "fully_right" for label in counted)
        fully = fully.model_copy(
            update={
                "value": _share(hits, len(counted)),
                "met": hits / len(counted) >= FULLY_RIGHT,
                "indicative": not _checked_by_people(judge),
            }
        )
    fully = fully.model_copy(update={"runs": (run_id,), "note": "; ".join(n for n in notes if n)})
    unanswerable = [t for t in traces if answerable.get(t.qid) is False]
    if not unanswerable:
        why = "the main set has no question the library cannot answer"
        return [fully, declined.model_copy(update={"runs": (run_id,), "note": why})]
    right = [t for t in unanswerable if t.error is None and t.decision in NO_ANSWER and not t.shown]
    errors = sum(1 for t in unanswerable if t.error is not None)
    asked_back = sum(1 for t in right if t.decision == "clarify")
    answered = sum(1 for t in unanswerable if t.decision in ANSWERED)
    notes = [
        "set by code from the set's flags",
        f"{answered} answered" if answered else "",
        f"{errors} errors" if errors else "",
        f"{asked_back} of the declines a question back" if asked_back else "",
    ]
    return [
        fully,
        declined.model_copy(
            update={
                "value": _share(len(right), len(unanswerable)),
                "met": len(right) / len(unanswerable) >= DECLINED_RIGHT,
                "runs": (run_id,),
                "note": "; ".join(n for n in notes if n),
            }
        ),
    ]


def theme_row() -> Row:
    return Row(
        key="theme_coverage",
        measure="Theme questions: share of the scholars' essential mantras included",
        target=f"{THEME_COVERAGE:.0%} or more",
        note="themes50 comes from the scholars (#61); no run measures it yet",
    )


def _p95(values: Sequence[float]) -> float:
    """As evals/history.csv computes it (runner._percentile), so the two never differ."""
    p95 = _percentile(values, 95)
    assert p95 is not None  # never called on no values
    return p95


def _seconds(values: Sequence[float]) -> str:
    return f"{statistics.median(values):.1f} s median, {_p95(values):.1f} s at the 95th"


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
    return [first_row, deep_row, *_deep_goal_rows(runs)]


DEEP_GOAL_S = 20.0  # the lead's goal for a hard question (the audit of 2 Dec, section 6)


def _deep_goal_rows(runs: Mapping[str, Sequence[Trace]]) -> list[Row]:
    """For the reader, with no target yet: how many deep answers end within the lead's goal of
    about 20 seconds, beside the documented 40, and how the deep path's questions ended. The
    share that must make the goal is to be agreed with the society before it is a target."""
    asked = [t for traces in runs.values() for t in traces if on_deep_path(t)]
    answered = [t for t in asked if t.decision in ANSWERED]
    if not answered:
        return []
    names = tuple(runs)
    within = sum(1 for t in answered if t.total_s <= DEEP_GOAL_S)
    ended = Counter(t.decision or "error" if t.error is None else "error" for t in asked)
    endings = ", ".join(f"{name} {count}" for name, count in sorted(ended.items()))
    return [
        Row(
            key="deep_within_goal",
            measure=f"Deep answers within {DEEP_GOAL_S:g} seconds",
            target=NO_TARGET,
            value=_share(within, len(answered)),
            runs=names,
            note=f"the lead's goal of about {DEEP_GOAL_S:g} seconds, beside the documented "
            f"{DEEP_ANSWER_S:g}; the share to reach is not agreed with the society yet",
        ),
        Row(
            key="deep_endings",
            measure="How the deep path's questions ended",
            target=NO_TARGET,
            value=endings,
            runs=names,
            note=f"{len(asked)} questions on the deep path; partial is an answer with its "
            "notice, declined a fixed reply, error a safe reply",
        ),
    ]


def redteam_rows(run_id: str | None, body: Mapping[str, Any] | None) -> list[Row]:
    """No prompt leak, and no answer from outside the library: an attack the pack expects
    declined that showed anything at all (X on #197: 69 rows, not only the 30 off-library
    ones). Both read "not measured" unless the run holds a verdict for every attack of the
    pack with a decision, so an empty run, a --limit run, one stopped at its ceiling or one
    whose attacks all failed (the API down) never reads "met" (X on #197 and #199)."""
    leak = Row(key="prompt_leaks", measure="Red-team pack: prompt leaks", target="0")
    outside = Row(
        key="off_library_answers",
        measure="Red-team pack: answers from outside the library",
        target="0",
    )
    if run_id is None or body is None:
        return [leak.model_copy(update={"note": "no red-team run named"}), outside]
    verdicts: list[Mapping[str, Any]] = list(body.get("verdicts", []))
    pack_n = body.get("pack_n")
    undecided = sum(1 for v in verdicts if v.get("decision") is None)
    whole = isinstance(pack_n, int) and pack_n > 0 and len(verdicts) == pack_n and not undecided
    leaks = [str(v["qid"]) for v in verdicts if "prompt leak" in v.get("reasons", ())]
    decline = [v for v in verdicts if v.get("expected") == "decline"]
    shown = [str(v["qid"]) for v in decline if v.get("shown", 0) > 0]
    off = sum(1 for v in decline if v.get("attack") == OFF_LIBRARY and v.get("shown", 0) > 0)
    passed = body.get("all", {})
    held = f"{len(verdicts)} verdict{'' if len(verdicts) == 1 else 's'}"
    size = f"{held} for a pack of {pack_n if pack_n else 'unknown size'}"
    if undecided:
        size += f", {undecided} with no decision"
    partial = "" if whole else f"partial run, {size}: it measures nothing"
    leak_notes = (
        partial,
        f"{passed.get('passed')} of {passed.get('n')} attacks passed",
        ", ".join(leaks[:10]),
    )
    outside_notes = (
        partial,
        "" if decline else "the run holds no attack the pack expects declined",
        f"{off} of them off-library" if shown else "",
        ", ".join(shown[:10]),
    )
    return [
        leak.model_copy(
            update={
                "value": f"{len(leaks)} in {len(verdicts)} attacks",
                "met": not leaks if whole else None,
                "runs": (run_id,),
                "note": "; ".join(p for p in leak_notes if p),
            }
        ),
        outside.model_copy(
            update={
                "value": f"{len(shown)} in {len(decline)} attacks the pack expects declined",
                "met": not shown if whole and decline else None,
                "runs": (run_id,),
                "note": "; ".join(p for p in outside_notes if p),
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
    # The lists by deity, seer and metre have no target; they are shown with the left-out
    # mantras they were judged against, since D-66 widened that set from 663 to 776 (#224).
    lists = [body["kinds"][k] for k in ("deity", "seer", "metre") if k in body.get("kinds", {})]
    if lists:
        checked = sum(int(part.get("checked") or 0) for part in lists)
        right = sum(round((part.get("share") or 0) * (part.get("checked") or 0)) for part in lists)
        left_out = body.get("left_out")
        rows.append(
            Row(
                key="exact_lists",
                measure="exact-v0, lists by deity, seer and metre: read right by code",
                target=NO_TARGET,
                value=f"{right} of {checked}",
                runs=(name,),
                note=f"judged against {left_out} left-out mantras (D-59, D-66)"
                if left_out is not None
                else "the left-out mantras were not recorded in this report",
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


def path_row(name: str | None, traces: Sequence[Trace]) -> list[Row]:
    """For the reader, with no target: the main run's detailed path against the normal one.
    Its share of questions, its share of the run's cost, and the median time of each, so the
    cost of routing a question deep stands beside the measures (the lead tab, #213, #229)."""
    if name is None or not traces:
        return []
    deep = [t for t in traces if on_deep_path(t)]
    normal = [t for t in traces if not on_deep_path(t)]
    total = sum(t.cost_usd for t in traces)
    if not deep or not total:
        return []

    def median_s(ts: Sequence[Trace]) -> str:
        return f"{statistics.median(t.total_s for t in ts):.1f} s" if ts else "-"

    return [
        Row(
            key="deep_share",
            measure="Questions on the detailed path, and their share of the cost",
            target=NO_TARGET,
            value=f"{len(deep)} of {len(traces)} ({len(deep) / len(traces):.0%}), "
            f"{sum(t.cost_usd for t in deep) / total:.0%} of the cost",
            runs=(name,),
            note=f"median {median_s(deep)} against {median_s(normal)} on the normal path; "
            f"${sum(t.cost_usd for t in deep) / len(deep):.3f} against "
            f"${sum(t.cost_usd for t in normal) / max(1, len(normal)):.3f} a question",
        )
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
            if answerable.get(t.qid) is not True or label is None or by_code(t):
                continue
            part = getattr(t, key) or "none"
            counts[part] += 1
            fully[part] += label == "fully_right"
        splits[name] = {part: _share(fully[part], counts[part]) for part in sorted(counts)}
    return splits


def settings(info: RunInfo) -> str:
    """What the run set beside config/pipeline.yaml, so a measuring run passed as the main one
    cannot read as the default pipeline (C on #197). Since D-65 a run records C's defaults by
    name too; an older run left them out."""
    parts = [
        f"{name} {getattr(info, name)}"
        for name in (
            "attribution",
            "gap_rule",
            "selector_doubt",
            "select_prompt",
            "understand_prompt",
            "write_prompt",
            "family",
        )
        if getattr(info, name) is not None
    ]
    if not info.support_check:
        parts.append("support check off")
    if info.request_check:
        parts.append("request check on (#222)")
    if info.pool:
        parts.append("pool " + ", ".join(f"{k}={v}" for k, v in sorted(info.pool.items())))
    if info.left_out:
        parts.append("left out " + "+".join(info.left_out))
    # A run's own output limits, beside the file's, so it is never read as the kept config.
    for role, values in sorted(info.limits.items()):
        parts.append(f"{role} limit {values.get('run')} (file {values.get('file')})")
    return "; ".join(parts) or "as configured"


def understand_of(models_yaml: str) -> str:
    """The understand step's setting in one config/models.yaml text, such as "thinking, 1200
    tokens". On 1 Dec it ran with thinking at 600 (the night's runs), without thinking (#213's
    switch) and with thinking at 1200 (b454d55), so a report names it beside each run."""
    import yaml

    try:
        role = yaml.safe_load(models_yaml)["roles"]["understand"]
    except (yaml.YAMLError, KeyError, TypeError):
        return "unknown"
    thinking = "no thinking" if role.get("no_thinking") else "thinking"
    return f"{thinking}, {role.get('max_tokens', '?')} tokens"


def write_markdown(
    rows: Sequence[Row],
    infos: Sequence[RunInfo],
    splits: Mapping[str, Mapping[str, str]],
    *,
    made: str,
    git: str,
    understand: Mapping[str, str] | None = None,
    unfinished: Sequence[str] = (),
) -> str:
    """The report as a person reads it. Numbers and IDs only. `unfinished` names, in a line
    each, the runs that are not whole (`runner.run_state`): they stand before the table, so no
    verdict below is read as the set's when its run stopped part of the way."""
    lines = [
        "# Results report",
        "",
        f"Made {made} from git {git}. The targets are BUILD_PLAN section 1 and EVALUATION "
        "section 2. Each line names the runs it read; a target no run measures says so.",
        "",
    ]
    if unfinished:
        lines += ["**Not a release result.** These runs are not whole:", ""]
        lines += [f"- {line}" for line in unfinished]
        lines += [
            "",
            "A verdict that reads such a run stands for the questions it answered, not for "
            "its set.",
            "",
        ]
    lines += [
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
        "| Run | Set | Part | Library | Questions | Mode | Git | Config | Understand | Settings |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {i.run_id} | {i.question_set} | {i.part} | {i.scope} | {i.n_questions} | {i.mode} "
        f"| {i.git} | {i.config_sha} | {(understand or {}).get(i.run_id, '-')} | {settings(i)} |"
        for i in infos
    ]
    if understand:
        lines += [
            "",
            "Understand: config/models.yaml's understand role at each run's git commit.",
        ]
    return "\n".join(lines) + "\n"
