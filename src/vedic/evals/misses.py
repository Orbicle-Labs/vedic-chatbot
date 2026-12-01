"""Which stage lost each answer the judge did not mark fully right (for session C's C4.2).

One judged run: its traces, the judge's marks (marks.jsonl) and the record measures. No model
call. Each miss gets the first stage on its path that failed:

    error           the pipeline failed: whatever search found, no answer came
    code route      a list or the works on a mantra: code answered, for a person to read
    search          the expected record was not in the pool
    selector        it was in the pool and not selected
    deep path       a theme question: the deep path, which has no selector, did not read it
    support check   the support check dropped sentences (a decline, or a partial answer)
    decline rule    the record was selected and the answer still declined
    writer          the judge found it unfaithful or incomplete, the writer's paid call was cut
                    off or refused (calls_ended), or the writer reported a gap
    judge           every stage did its part: for a person to check the judge's mark

The result holds IDs, stages and signals, never text, so it can be shared by its path.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from vedic.evals.runner import Trace

CODE_DECISION = "answered"  # how session C's list and coverage routes end (pipeline.py)

ERROR = "error (the pipeline failed)"
WRITER_CUT = "writer (cut off)"  # what it wrote before the cut may have been dropped
CODE_ROUTE = "code route (a list or the works on a mantra, for a person)"
STAGES = (
    ERROR,
    CODE_ROUTE,
    "search",
    "selector",
    "deep path",
    WRITER_CUT,
    "support check",
    "decline rule",
    "writer (unfaithful, passed the support check)",
    "writer (reported a gap)",
    "writer (incomplete)",
    "judge (for a person to check)",
)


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
) -> str:
    """The first stage on the answer's path that failed. `deep_read`: for a deep-path
    question, whether the expected record was among what the deep path read or cited."""
    if trace.error is not None:
        return ERROR  # whatever search found, the answer never came (C on #199)
    if by_code(trace):
        return CODE_ROUTE  # no search or selector ran: code answered from the tables
    support = int((trace.dropped or {}).get("support", 0))
    if on_deep_path(trace):
        if not deep_read:
            return "deep path"
    elif not hits.get("record_in_pool"):
        return "search"
    elif not hits.get("record_in_selected"):
        return "selector"
    if label == "declined_wrong":
        if writer_cut(trace):
            return WRITER_CUT  # not the writer's own "not in the passages" (C on #201)
        return "support check" if support else "decline rule"
    if marks.get("faithful") == "no" or marks.get("unsupported") == "major":
        return "writer (unfaithful, passed the support check)"
    if support:
        return "support check"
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
) -> dict[str, Any]:
    """`marked`: qid -> the judge's row (label, marks); `hits`: qid -> the record measures;
    `deep_read`: qid -> whether the deep path read the expected record."""
    items: list[dict[str, Any]] = []
    for qid, row in sorted(marked.items()):
        label = row["label"]
        if label == "fully_right" or qid not in traces:
            continue
        trace, measures, marks = traces[qid], hits[qid], row.get("marks") or {}
        items.append(
            {
                "qid": qid,
                "label": label,
                "stage": stage_of(label, measures, trace, marks, (deep_read or {}).get(qid)),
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
