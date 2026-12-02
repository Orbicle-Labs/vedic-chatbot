"""Which stage lost each answer the judge did not mark fully right (for session C's C4.2).

One judged run: its traces, the judge's marks (marks.jsonl) and the record measures. No model
call. Each miss gets the first stage on its path that failed:

    error           the pipeline failed: whatever search found, no answer came
    code route      a list or the works on a mantra: code answered, for a person to read
    routing         a person who read the question says it belongs on another path (a review)
    search          the expected record was not in the pool
    selector        it was in the pool and not selected; "its call failed" when the selector's
                    reply did not fit, was refused or was cut off (calls_ended "select.*")
    deep path       a theme question: the deep path, which has no selector, did not read it
    selector doubt  the record was selected, the selector said the passages cannot answer, and
                    the writer never ran
    support check   the support check dropped sentences (a decline, or a partial answer)
    code checks     the checks by code dropped sentences: attribution, a mantra named and not
                    cited, a mantra the library does not hold, the reply's language
    decline rule    the record was selected and the answer still declined
    writer          the judge found it unfaithful or incomplete, the writer's paid call was cut
                    off or refused (calls_ended), or the writer reported a gap
    judge           every stage did its part: for a person to check the judge's mark

A review (the audit of 2 Dec, 3.5) is what a person adds after reading a miss: another record
that truly answers the question, which then counts as the expected one, and the path the
question should have taken. Reviews live in a file under ../vedic-local, one JSON line a
question; `vedic eval misses --reviews <file>` reads it.

The result holds IDs, stages and signals, never text, so it can be shared by its path.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.evals.runner import Trace

CODE_DECISION = "answered"  # how session C's list and coverage routes end (pipeline.py)

ERROR = "error (the pipeline failed)"
WRITER_CUT = "writer (cut off)"  # what it wrote before the cut may have been dropped
CODE_ROUTE = "code route (a list or the works on a mantra, for a person)"
ROUTING = "routing (a person names another path)"
SELECTOR_DOUBT = "selector doubt (kept the record, said it cannot answer)"
SELECTOR_FAILED = "selector (its call failed)"
CODE_CHECKS = "code checks"
STAGES = (
    ERROR,
    CODE_ROUTE,
    ROUTING,
    "search",
    "selector",
    SELECTOR_FAILED,
    "deep path",
    WRITER_CUT,
    SELECTOR_DOUBT,
    "support check",
    CODE_CHECKS,
    "decline rule",
    "writer (unfaithful, passed the support check)",
    "writer (reported a gap)",
    "writer (incomplete)",
    "judge (for a person to check)",
)


class Review(BaseModel):
    """What a person says of one question after reading its answer. IDs and labels only."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    qid: str
    # Records, other than the set's own, that truly answer the question ("work|mantra|n").
    record_ids: tuple[str, ...] = ()
    route: str | None = None  # the path the question should take: specific, theme, ...
    by: str = ""  # the reader's label, as on the marked sheets


def load_reviews(path: Path) -> dict[str, Review]:
    """The reviews of a file, by question. A later line for a question replaces an earlier."""
    found: dict[str, Review] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                review = Review.model_validate_json(line)
                found[review.qid] = review
    return found


def with_accepted(
    hits: Mapping[str, bool | None],
    review: Review | None,
    pool_records: Sequence[str],
    selected_records: Sequence[str],
) -> dict[str, bool | None]:
    """The record measures of one question, counting a record a person accepted as the
    expected one: found in the pool or selected, it is no search or selector miss."""
    out = dict(hits)
    if review is None or not review.record_ids:
        return out
    accepted = set(review.record_ids)
    if any(record in accepted for record in pool_records):
        out["record_in_pool"] = True
    if any(record in accepted for record in selected_records):
        out["record_in_pool"] = True
        out["record_in_selected"] = True
    return out


def on_deep_path(trace: Trace) -> bool:
    """The deep path runs no selector: a theme question, or one that read deep mantras."""
    return trace.route == "theme" or bool(trace.deep_mantras)


def by_code(trace: Trace) -> bool:
    """Answered by code with no model sentence: a list (D-54) or the works on a mantra. Such a
    question never reached search or the selector, so it is no search miss (C on #197)."""
    return trace.decision == CODE_DECISION and trace.shown == 0


def writer_cut(trace: Trace) -> bool:
    """A writer's paid call ended without its answer (C's calls_ended, "write.<kind>")."""
    return any(key.startswith("write.") for key in trace.calls_ended)


def stage_of(
    label: str | None,
    hits: Mapping[str, bool | None],
    trace: Trace,
    marks: Mapping[str, Any],
    deep_read: bool | None = None,
    review: Review | None = None,
) -> str:
    """The first stage on the answer's path that failed. `deep_read`: for a deep-path
    question, whether the expected record was among what the deep path read or cited.
    `review`: what a person said of the question, if anyone read it."""
    if trace.error is not None:
        return ERROR  # whatever search found, the answer never came (C on #199)
    if review is not None and review.route and trace.route and review.route != trace.route:
        return ROUTING  # the first loss: everything after ran on the wrong path
    if by_code(trace):
        return CODE_ROUTE  # no search or selector ran: code answered from the tables
    dropped = trace.dropped or {}
    support = int(dropped.get("support", 0))
    by_checks = sum(int(n) for check, n in dropped.items() if check != "support")
    if on_deep_path(trace):
        if not deep_read:
            return "deep path"
    elif not hits.get("record_in_pool"):
        return "search"
    elif not hits.get("record_in_selected"):
        # A selector whose call failed sends the pool's first passages on (audit 3.3): the
        # record was lost there, by a failure and not by a choice.
        failed = any(key.startswith("select.") for key in trace.calls_ended)
        return SELECTOR_FAILED if failed else "selector"
    if label == "declined_wrong":
        if writer_cut(trace):
            return WRITER_CUT  # not the writer's own "not in the passages" (C on #201)
        if support:
            return "support check"
        if by_checks:
            return CODE_CHECKS
        # The selector ran and the writer did not: the selector kept passages and said they
        # cannot answer. An older trace keeps no stage times and stays with the decline rule.
        stages = trace.stage_ms or {}
        if "select" in stages and "write" not in stages and not on_deep_path(trace):
            return SELECTOR_DOUBT
        return "decline rule"
    if marks.get("faithful") == "no" or marks.get("unsupported") == "major":
        return "writer (unfaithful, passed the support check)"
    if support:
        return "support check"
    if by_checks:
        return CODE_CHECKS
    if writer_cut(trace):
        return WRITER_CUT  # C's gap_reported also means "was cut off" (C on #203)
    if trace.gap_reported:
        return "writer (reported a gap)"
    if marks.get("answers") in ("partly", "no"):
        return "writer (incomplete)"
    return "judge (for a person to check)"


def label_misses(
    marked: Mapping[str, Mapping[str, Any]],
    traces: Mapping[str, Trace],
    hits: Mapping[str, Mapping[str, bool | None]],
    deep_read: Mapping[str, bool | None] | None = None,
    reviews: Mapping[str, Review] | None = None,
) -> dict[str, Any]:
    """`marked`: qid -> the judge's row (label, marks); `hits`: qid -> the record measures;
    `deep_read`: qid -> whether the deep path read the expected record; `reviews`: qid -> what
    a person said of the question."""
    items: list[dict[str, Any]] = []
    for qid, row in sorted(marked.items()):
        label = row["label"]
        if label == "fully_right" or qid not in traces:
            continue
        trace, measures, marks = traces[qid], hits[qid], row.get("marks") or {}
        review = (reviews or {}).get(qid)
        items.append(
            {
                "qid": qid,
                "label": label,
                "stage": stage_of(
                    label, measures, trace, marks, (deep_read or {}).get(qid), review
                ),
                # A person read this miss: who, the path named, and how many other records
                # were accepted as answering it. None: nobody has.
                "review": None
                if review is None
                else {
                    "by": review.by,
                    "route": review.route,
                    "accepted_records": len(review.record_ids),
                },
                "deep_path": on_deep_path(trace),
                "decision": trace.decision,
                "route": trace.route,
                "mantra_recall_10": measures.get("mantra_recall_10"),
                "record_in_pool": measures.get("record_in_pool"),
                "record_in_selected": measures.get("record_in_selected"),
                "dropped": dict(trace.dropped or {}),
                "calls_ended": dict(trace.calls_ended),
                "gap_reported": trace.gap_reported,
                # 0 < parts_shown < deep_parts: a part left empty, whoever named the gap
                # (37bc0b9); a decline shows 0 of N
                "deep_parts": trace.deep_parts,
                "parts_shown": trace.parts_shown,
                "judge": {k: marks.get(k) for k in ("faithful", "answers", "unsupported", "clear")},
            }
        )
    counts = Counter(item["stage"] for item in items)
    return {
        "misses": len(items),
        "by_stage": dict(counts.most_common()),
        "ids_by_stage": {s: [i["qid"] for i in items if i["stage"] == s] for s in counts},
        "items": items,
    }


def mantra_found(items: Sequence[Mapping[str, Any]], stage: str) -> tuple[int, int]:
    """Of one stage's misses: how many still had the mantra in the top 10, of how many."""
    rows = [i for i in items if i["stage"] == stage]
    return sum(1 for i in rows if i["mantra_recall_10"]), len(rows)
