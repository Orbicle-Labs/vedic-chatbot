"""The 360 regression questions of the C2 benchmark, mapped to this project's IDs.

C2 wrote each question from one passage and kept where it came from:

    C2 field        here            how
    verse_id        mantra_id       the same form, checked by vedic.core.ids
    verse_group     twin_group      the same mantra text in several Vedas counts as a hit
    author_id       work_id         both are the Excel file name without its extension
    record_id       record_id       "<collection>.<work>#<row>" becomes "<work_id>|<mantra_id>|1"

The occurrence in the new record_id is 1. A work that holds the same mantra twice would need
2, and only session A's tables can tell, so `occurrence_checked` stays false until a data test
checks it against the mini library (task D1.8). The C2 IDs are kept for tracing.

    uv run python -m vedic.evals.regression         writes evals/sets/regression360.jsonl
    uv run python -m vedic.evals.regression smoke   writes evals/sets/smoke.jsonl, 30 of them
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from vedic.core.config import REPO_ROOT
from vedic.core.ids import content_hash, parse_mantra_id, record_id

C2_FILE = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
MAPPED_FILE = REPO_ROOT / "evals" / "sets" / "regression360.jsonl"
SMOKE_FILE = REPO_ROOT / "evals" / "sets" / "smoke.jsonl"
SMOKE_SIZE = 30
GENERATED_GROUPS = ("hi", "en", "hi_roman", "sa_quote")


class RegressionQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    qid: str
    group: str
    question: str
    q_lang: str
    style: str
    collection: str
    mantra_id: str
    twin_group: str
    work_id: str
    record_id: str
    occurrence_checked: bool = False
    char_start: int
    char_end: int
    chunk_lang: str
    c2_record_id: str
    c2_chunk_id: str
    gen_model: str

    @field_validator("mantra_id", "twin_group")
    @classmethod
    def _is_mantra_id(cls, value: str) -> str:
        parse_mantra_id(value)  # raises on a malformed ID
        return value


def map_row(row: dict[str, Any]) -> RegressionQuestion:
    mantra = str(row["verse_id"])
    work = str(row["author_id"])
    # "<table>.<work>#<row>", where the table is a Veda or "multi" for a work across Vedas
    c2_work = str(row["record_id"]).split(".", 1)[-1].rsplit("#", 1)[0]
    if c2_work != work:
        raise ValueError(f"{row['qid']}: C2 record_id does not belong to its work")
    if not 0 <= int(row["char_start"]) < int(row["char_end"]):
        raise ValueError(f"{row['qid']}: bad character span")
    return RegressionQuestion(
        qid=str(row["qid"]),
        group=str(row["group"]),
        question=str(row["question"]),
        q_lang=str(row["q_lang"]),
        style=str(row["style"]),
        collection=str(row["collection"]),
        mantra_id=mantra,
        twin_group=str(row["verse_group"]),
        work_id=work,
        record_id=record_id(work, mantra),
        char_start=int(row["char_start"]),
        char_end=int(row["char_end"]),
        chunk_lang=str(row["chunk_lang"]),
        c2_record_id=str(row["record_id"]),
        c2_chunk_id=str(row["gold_chunk_id"]),
        gen_model=str(row["gen_model"]),
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_questions(path: Path = MAPPED_FILE) -> list[RegressionQuestion]:
    return [RegressionQuestion.model_validate(row) for row in read_jsonl(path)]


def write_questions(questions: Sequence[RegressionQuestion], target: Path) -> int:
    lines = [q.model_dump_json() for q in questions]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")  # in Git: "\n"
    return len(lines)


def map_file(source: Path = C2_FILE, target: Path = MAPPED_FILE) -> int:
    questions = [map_row(row) for row in read_jsonl(source)]
    if len({q.qid for q in questions}) != len(questions):
        raise ValueError("question IDs repeat")
    return write_questions(questions, target)


def pick_smoke(
    questions: Sequence[RegressionQuestion], size: int = SMOKE_SIZE
) -> list[RegressionQuestion]:
    """The smoke set: the same share from each generated group, the first groups taking the
    remainder. Within a group the Vedas take turns, and within a Veda the question styles do.
    Each group starts at another Veda and each Veda at another style, so the remainders spread.

    Inside each Veda and style the order is a hash of the question ID, so the pick does not
    depend on the order of the file and stays the same while the set does. All 360 mantras of
    regression360 are in the mini library, so every smoke question can be answered there.
    """
    groups = [g for g in GENERATED_GROUPS if any(q.group == g for q in questions)]
    if not groups:
        raise ValueError("no question of a generated group")
    quota = {g: size // len(groups) + (i < size % len(groups)) for i, g in enumerate(groups)}
    picked: list[RegressionQuestion] = []
    for g, group in enumerate(groups):
        members = [q for q in questions if q.group == group]
        vedas = _rotated(sorted({q.collection for q in members}), g)
        by_veda: list[list[RegressionQuestion]] = []
        for v, veda in enumerate(vedas):
            styles = _rotated(sorted({q.style for q in members if q.collection == veda}), g + v)
            queues = [
                sorted(
                    (q for q in members if q.collection == veda and q.style == style),
                    key=lambda q: content_hash(q.qid),
                )
                for style in styles
            ]
            by_veda.append(_take_turns(queues))
        taken = _take_turns(by_veda)[: quota[group]]
        if len(taken) < quota[group]:
            raise ValueError(f"group {group} has fewer than {quota[group]} questions")
        picked.extend(taken)
    return picked


def _rotated(items: list[str], shift: int) -> list[str]:
    cut = shift % len(items) if items else 0
    return items[cut:] + items[:cut]


def _take_turns(queues: Sequence[Sequence[RegressionQuestion]]) -> list[RegressionQuestion]:
    """One from each queue in turn, until all are empty."""
    longest = max((len(queue) for queue in queues), default=0)
    return [queue[i] for i in range(longest) for queue in queues if i < len(queue)]


def write_smoke(source: Path = MAPPED_FILE, target: Path = SMOKE_FILE) -> int:
    return write_questions(pick_smoke(load_questions(source)), target)


if __name__ == "__main__":
    if sys.argv[1:] == ["smoke"]:
        print(f"wrote {write_smoke()} questions to {SMOKE_FILE.relative_to(REPO_ROOT)}")
    else:
        print(f"wrote {map_file()} questions to {MAPPED_FILE.relative_to(REPO_ROOT)}")
