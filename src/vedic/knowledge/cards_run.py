"""Running `vedic gen cards` (task A2.4): which mantras, their passages, the topic list and where
the cards are kept.

Until a table `kb.cards` exists, the cards are kept as JSON lines under
../vedic-local/work/knowledge/cards/, outside Git: they quote library text. The files are the
same as for the sets: cards.jsonl, done.jsonl and jobs.json (`vedic.knowledge.sets_run`).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

import yaml
from sqlalchemy import Connection, select

from vedic.core.config import get_settings
from vedic.db import lib_tables as lib
from vedic.knowledge.cards import PILOT_SEED, CardPassage, MantraForCard
from vedic.knowledge.topics_run import TAXONOMY_DIR


def store_dir() -> Path:
    return get_settings().work_dir / "knowledge" / "cards"


def pilot_order(mantra_ids: Iterable[str]) -> list[str]:
    """A fixed random order of mantras, the same on every laptop. The pilot is its start."""
    return sorted(
        set(mantra_ids), key=lambda m: hashlib.sha256(f"{PILOT_SEED}|{m}".encode()).hexdigest()
    )


def mantra_ids(conn: Connection, scope: str = "full") -> list[str]:
    m = lib.mantras
    stmt = select(m.c.mantra_id)
    if scope == "mini":
        stmt = stmt.where(m.c.in_mini)
    elif scope != "full":
        raise ValueError(f"scope must be 'mini' or 'full', not {scope!r}")
    return list(conn.execute(stmt).scalars())


def load_mantras(conn: Connection, ids: Sequence[str]) -> list[MantraForCard]:
    """The mantras with their searched passages, in work, record and passage order."""
    m, p, w = lib.mantras, lib.passages, lib.works
    found: dict[str, MantraForCard] = {}
    passages: dict[str, list[CardPassage]] = {}
    for start in range(0, len(ids), 2000):
        part = list(ids[start : start + 2000])
        for row in conn.execute(
            select(m.c.mantra_id, m.c.text, m.c.pada, m.c.deity, m.c.seer, m.c.metre).where(
                m.c.mantra_id.in_(part)
            )
        ):
            found[row.mantra_id] = MantraForCard(
                row.mantra_id, row.text, row.pada, row.deity or "", row.seer or "", row.metre or ""
            )
        for found_passage in conn.execute(
            select(p.c.mantra_id, p.c.passage_id, w.c.display_title, p.c.lang, p.c.text)
            .join(w, w.c.work_id == p.c.work_id)
            .where(p.c.mantra_id.in_(part), p.c.searched)
            .order_by(p.c.mantra_id, p.c.work_id, p.c.record_id, p.c.ordinal)
        ):
            passages.setdefault(found_passage.mantra_id, []).append(
                CardPassage(
                    found_passage.passage_id,
                    found_passage.display_title,
                    found_passage.lang,
                    found_passage.text,
                )
            )
    return [
        MantraForCard(**{**found[mid].__dict__, "passages": tuple(passages.get(mid, []))})
        for mid in ids
        if mid in found and passages.get(mid)
    ]


def load_topics(version: str) -> list[tuple[str, str, str]]:
    """The topics of a version in config/taxonomy: (id, English label, Hindi label)."""
    path = TAXONOMY_DIR / f"{version}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"no topic list {path.name} in config/taxonomy yet (task A2.3)")
    body = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [(t["id"], t["label_en"], t["label_hi"]) for t in body["topics"]]


class ListBasis(NamedTuple):
    """The list a reviewed list was made from, and what became of that list's removed IDs."""

    based_on: str | None  # None for a list made by the model
    removed: dict[str, str | None]  # a removed ID: the kept topic it was folded into, or None


def list_basis(version: str) -> ListBasis:
    """Which list a version of config/taxonomy was `based_on`, with its `removed` IDs."""
    path = TAXONOMY_DIR / f"{version}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"no topic list {path.name} in config/taxonomy yet (task A2.3)")
    body = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ListBasis(body.get("based_on"), dict(body.get("removed") or {}))
