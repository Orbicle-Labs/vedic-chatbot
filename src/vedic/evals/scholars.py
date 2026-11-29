"""The scholar pack (task D1.6): four sheets and one page of instructions.

    uv run python -m vedic.evals.scholars    writes it to ../vedic-local/reports/d/scholar_pack

The instructions are `evals/scholars/INSTRUCTIONS.md`. The sheets are CSV files with only their
column names, in UTF-8 with a byte-order mark, so Excel and Google Sheets both read Hindi
correctly. The columns live here, so the page, the empty sheets and the code that reads the
filled sheets back (task D2.1) cannot drift apart. The answer review sheet is the judge's
marking sheet, so the scholars' marks and the developers' stand-in marks compare the same way
(`vedic eval sheet` and `vedic eval agree`).
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

from vedic.core.config import REPO_ROOT, get_settings
from vedic.evals.judge import SHEET_COLUMNS

INSTRUCTIONS = REPO_ROOT / "evals" / "scholars" / "INSTRUCTIONS.md"

SHEETS: dict[str, tuple[str, ...]] = {
    "question_set.csv": (
        "qid",
        "question",
        "language",
        "answerable",
        "mantras",
        "works",
        "expected_answer",
        "notes",
    ),
    "themes.csv": ("theme_id", "question", "language", "essential_mantras", "notes"),
    "set_review.csv": (
        "set_id",
        "work",
        "mantra",
        "passage",
        "question",
        "answer",
        "verdict",
        "note",
    ),
    "answer_review.csv": SHEET_COLUMNS,
}
LANGUAGES = ("hi", "en", "hi_roman")
SET_VERDICTS = ("good", "partly", "wrong")


def pack_dir() -> Path:
    return get_settings().local_dir / "reports" / "d" / "scholar_pack"


def write_pack(folder: Path | None = None) -> list[Path]:
    """The empty sheets and the instructions, ready to send. Returns the files written."""
    target = folder or pack_dir()
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, columns in SHEETS.items():
        path = target / name
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle).writerow(columns)
        written.append(path)
    page = target / INSTRUCTIONS.name
    shutil.copyfile(INSTRUCTIONS, page)
    written.append(page)
    return written


if __name__ == "__main__":
    for path in write_pack():
        print(path)
