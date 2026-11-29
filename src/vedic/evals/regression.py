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

    uv run python -m vedic.evals.regression     writes evals/sets/regression360.jsonl
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from vedic.core.config import REPO_ROOT
from vedic.core.ids import parse_mantra_id, record_id

C2_FILE = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
MAPPED_FILE = REPO_ROOT / "evals" / "sets" / "regression360.jsonl"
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


def map_file(source: Path = C2_FILE, target: Path = MAPPED_FILE) -> int:
    questions = [map_row(row) for row in read_jsonl(source)]
    if len({q.qid for q in questions}) != len(questions):
        raise ValueError("question IDs repeat")
    lines = [q.model_dump_json() for q in questions]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


if __name__ == "__main__":
    print(f"wrote {map_file()} questions to {MAPPED_FILE.relative_to(REPO_ROOT)}")
