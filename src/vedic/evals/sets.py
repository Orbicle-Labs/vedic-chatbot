"""Question sets.

``regression360`` lives in the repo (questions and ids, no passages). Sets written by the
team or sent by the society live in ``vedic-local/evals/<name>.jsonl``, one JSON object per
line:

    {"qid": "h001", "question": "...", "part": "dev", "dev60": true,
     "answerable": true, "kind": "specific", "notes": "what a good answer contains",
     "mantra_ids": ["rig/1/1/1"]}

``part`` is ``dev`` or ``heldout``. ``kind`` is ``specific``, ``theme`` or ``unanswerable``.
``notes`` and ``mantra_ids`` are optional.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from vedic.core.config import REPO_ROOT, get_settings

REPO_SETS = REPO_ROOT / "evals" / "sets"


@dataclass(frozen=True, slots=True)
class Question:
    qid: str
    question: str
    group: str = ""  # regression360: hi, en, hi_roman, sa_quote
    part: str = "dev"
    dev60: bool = False
    answerable: bool = True
    kind: str = "specific"
    notes: str = ""
    mantra_ids: tuple[str, ...] = field(default=())
    gold_group: str | None = None  # regression360: the gold mantra's same-text group


def set_path(name: str) -> Path:
    if name == "regression360":
        return REPO_SETS / "regression360.c2.jsonl"
    return get_settings().local_dir / "evals" / f"{name}.jsonl"


def load_set(name: str) -> list[Question]:
    path = set_path(name)
    if not path.exists():
        raise FileNotFoundError(f"no question set at {path}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if name == "regression360":
        return [
            Question(
                qid=row["qid"],
                question=row["question"],
                group=row["group"],
                mantra_ids=(row["verse_id"],),
                gold_group=row.get("verse_group"),
            )
            for row in rows
        ]
    return [
        Question(
            qid=str(row["qid"]),
            question=row["question"],
            part=row.get("part", "dev"),
            dev60=bool(row.get("dev60", False)),
            answerable=bool(row.get("answerable", True)),
            kind=row.get("kind", "specific"),
            notes=row.get("notes", ""),
            mantra_ids=tuple(row.get("mantra_ids", [])),
        )
        for row in rows
    ]


def select_part(questions: list[Question], part: str) -> list[Question]:
    """``all``, ``dev``, ``dev60`` or ``heldout``."""
    if part == "all":
        return questions
    if part == "dev60":
        return [q for q in questions if q.dev60]
    return [q for q in questions if q.part == part]
