"""``evals/history.csv``: one row of numbers per evaluation run. Never text."""

from __future__ import annotations

import csv
import json
import subprocess
from datetime import UTC, datetime
from typing import Any

from vedic.core.config import REPO_ROOT

HISTORY = REPO_ROOT / "evals" / "history.csv"
COLUMNS = (
    "run_id",
    "date",
    "git_commit",
    "kind",
    "question_set",
    "n",
    "models",
    "metrics",
    "notes",
)


def git_commit() -> str:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError):
        return "unknown"
    return done.stdout.strip()


def append_history(
    *,
    run_id: str,
    kind: str,
    question_set: str,
    n: int,
    models: dict[str, str],
    metrics: dict[str, Any],
    notes: str = "",
) -> None:
    new = not HISTORY.exists() or HISTORY.stat().st_size == 0
    with HISTORY.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(COLUMNS)
        writer.writerow(
            [
                run_id,
                datetime.now(UTC).date().isoformat(),
                git_commit(),
                kind,
                question_set,
                n,
                json.dumps(models, sort_keys=True),
                json.dumps(metrics, sort_keys=True),
                notes,
            ]
        )
