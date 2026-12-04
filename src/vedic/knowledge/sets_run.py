"""Running `vedic gen sets`: which passages, the term checker's word lists, the batch jobs and
where the checked sets are kept.

Until the table `kb.qa_sets` exists (it needs the migration turn), the sets are kept as JSON
lines under ../vedic-local/work/knowledge/sets/, outside Git: they quote library text.

    sets.jsonl   one line per set, with its checks
    done.jsonl   one line per passage whose request came back: its key, job and counts
    jobs.json    the batch jobs sent and not yet fetched

An experiment's store (#38) also holds `setting.json`: the role its first batch was sent with,
such as `sets_no_thinking` (#283). Its keys carry the experiment's name, not the role, so the
store keeps one setting: a run with another role into it is refused.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from vedic.core.config import get_settings
from vedic.db import lib_tables as lib
from vedic.knowledge.sets import PassageForSets, pilot_order
from vedic.knowledge.terms import TermChecker
from vedic.knowledge.textkeys import tokens

COMMON_SHARE = 0.01  # a Hindi word in at least 1 % of Hindi passages is common (C2)
VOCAB_SHARE = 0.001  # and in at least 0.1 % it is part of the wider vocabulary (C2)
LEXICON_SAMPLE = 20_000  # Hindi passages read for those shares


EXPERIMENT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def store_dir(experiment: str | None = None) -> Path:
    """Where the sets are kept. An experiment (#38) keeps its own files apart, under
    sets-experiments/<name>/, so a set made with another setting is never taken for a product
    set, and never counts as done for a product run."""
    root = get_settings().work_dir / "knowledge"
    if experiment is None:
        return root / "sets"
    if not EXPERIMENT_NAME.match(experiment):
        raise ValueError("an experiment name is small letters, digits and hyphens")
    return root / "sets-experiments" / experiment


SETTING_FILE = "setting.json"


def recorded_role(root: Path) -> str | None:
    """The role an experiment's store was made with, or None before its first batch."""
    path = root / SETTING_FILE
    if not path.is_file():
        return None
    return str(json.loads(path.read_text(encoding="utf-8"))["role"])


def record_role(root: Path, role: str) -> None:
    """Pin an experiment's store to the role of its first batch. A store made before this
    file existed, such as #92's, is pinned by its next run."""
    if recorded_role(root) is None:
        root.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"role": role}) + "\n"
        (root / SETTING_FILE).write_text(text, encoding="utf-8")


def searched_ids(conn: Connection, scope: str = "full") -> list[str]:
    """Every searched passage, or with scope `mini` those of the mini library's mantras."""
    p, m = lib.passages, lib.mantras
    stmt = select(p.c.passage_id).where(p.c.searched)
    if scope == "mini":
        stmt = stmt.join(m, m.c.mantra_id == p.c.mantra_id).where(m.c.in_mini)
    elif scope != "full":
        raise ValueError(f"scope must be 'mini' or 'full', not {scope!r}")
    return list(conn.execute(stmt).scalars())


def load_passages(conn: Connection, passage_ids: Sequence[str]) -> list[PassageForSets]:
    """The passages with their mantra details and work title, in the order given."""
    p, m, w = lib.passages, lib.mantras, lib.works
    found: dict[str, PassageForSets] = {}
    for start in range(0, len(passage_ids), 5000):
        part = list(passage_ids[start : start + 5000])
        rows = conn.execute(
            select(
                p.c.passage_id,
                p.c.mantra_id,
                p.c.work_id,
                p.c.lang,
                p.c.text,
                w.c.display_title,
                m.c.text.label("mantra_text"),
                m.c.pada,
                m.c.deity,
                m.c.seer,
                m.c.metre,
            )
            .join(m, m.c.mantra_id == p.c.mantra_id)
            .join(w, w.c.work_id == p.c.work_id)
            .where(p.c.passage_id.in_(part))
        ).all()
        for row in rows:
            found[row.passage_id] = PassageForSets(
                passage_id=row.passage_id,
                mantra_id=row.mantra_id,
                work_id=row.work_id,
                work_title=row.display_title,
                lang=row.lang,
                text=row.text,
                mantra_text=row.mantra_text or "",
                pada=row.pada or "",
                deity=row.deity or "",
                seer=row.seer or "",
                metre=row.metre or "",
            )
    return [found[pid] for pid in passage_ids if pid in found]


def build_checker(conn: Connection) -> TermChecker:
    """The word lists of C2's term check, from the library itself (legacy/c2/D/data.py)."""
    m, p = lib.mantras, lib.passages
    names: set[str] = set()
    sanskrit: set[str] = set()
    for row in conn.execute(select(m.c.deity, m.c.seer, m.c.metre, m.c.text, m.c.pada)).all():
        for value in (row.deity, row.seer, row.metre):
            names.update(t for t in tokens(value or "") if len(t) > 1)
        for value in (row.text, row.pada):
            sanskrit.update(t for t in tokens(value or "") if len(t) > 1)
    hindi_ids = pilot_order(
        conn.execute(select(p.c.passage_id).where(p.c.lang == "hi", p.c.searched)).scalars()
    )[:LEXICON_SAMPLE]
    df: Counter[str] = Counter()
    for start in range(0, len(hindi_ids), 5000):
        part = hindi_ids[start : start + 5000]
        for text in conn.execute(select(p.c.text).where(p.c.passage_id.in_(part))).scalars():
            df.update(set(tokens(text)))
    total = max(1, len(hindi_ids))
    common = [word for word, count in df.items() if count >= COMMON_SHARE * total]
    vocab = [word for word, count in df.items() if count >= VOCAB_SHARE * total]
    return TermChecker(sorted(names), sorted(sanskrit), common, vocab)


def done_keys(root: Path | None = None) -> set[str]:
    path = (root or store_dir()) / "done.jsonl"
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8") as handle:
        return {json.loads(line)["key"] for line in handle if line.strip()}


def append_lines(name: str, rows: Iterable[dict[str, Any]], root: Path | None = None) -> int:
    folder = root or store_dir()
    folder.mkdir(parents=True, exist_ok=True)
    written = 0
    with (folder / name).open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    return written


def pending_job_keys(root: Path | None = None) -> dict[str, dict[str, str]]:
    """The batch jobs sent and not yet fetched: job ID -> {item key: passage_id}."""
    path = (root or store_dir()) / "jobs.json"
    if not path.is_file():
        return {}
    jobs: dict[str, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    return jobs


def save_job_keys(jobs: dict[str, dict[str, str]], root: Path | None = None) -> None:
    folder = root or store_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "jobs.json").write_text(json.dumps(jobs, indent=1) + "\n", encoding="utf-8")
