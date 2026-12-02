"""What search reads of the question-and-answer sets and the study cards (B2.1, B2.2).

One function per kind, by scope, giving frozen rows. Search builds its indexes from them once,
offline, and never reads the text again. The text is search-only and never shown (rule 7).

Until the tables `kb.qa_sets` and `kb.cards` are loaded, both functions read the JSON lines
that the sets and cards commands keep outside Git:

    ../vedic-local/work/knowledge/sets/sets.jsonl and done.jsonl
    ../vedic-local/work/knowledge/cards/cards.jsonl and done.jsonl

The interface stays the same when they read the tables.

Only what passed A's checks comes out:
- a set whose quote and terms passed;
- a card's exact points (rule 6) and its topics that are in the list.

A passage or a mantra that was sent again later, with a new prompt, model or topic list, gives
only its newest result: the key of its last line in done.jsonl. A set or a point whose passage
is no longer searched in the scope is left out.

A card or a set of one of the 776 left-out mantras of D-66 comes out only when it was written
without the mantra's deity, seer and metre cells (`details_left_out`, 4.5). One written before
with them is never used, even while it is still the newest.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.knowledge import cards_run, sets_run
from vedic.knowledge.cards import exact_points, listed_topics
from vedic.library.shifted import is_left_out

# The topic list of the cards stored before a card named its own: the pilot's 200 (#140).
FIRST_TOPICS = "v1-draft"


class SetForSearch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    set_id: str  # the hash of the item key and the point (rule 10)
    mantra_id: str
    passage_id: str
    question_hi: str
    question_en: str


class CardPointForSearch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    passage_id: str
    point_hi: str
    point_en: str


class CardTopic(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    topic_id: str
    label_en: str
    label_hi: str


class CardForSearch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    card_id: str  # the item key: the mantra's passages, prompt, model and topic list (rule 10)
    mantra_id: str
    gist_hi: str
    gist_en: str
    key_terms: tuple[str, ...]
    exact_points: tuple[CardPointForSearch, ...]
    listed_topics: tuple[CardTopic, ...]


def searched_passages(scope: str = "full") -> dict[str, str]:
    """Every searched passage of a scope, as passage ID to mantra ID."""
    p, m = lib.passages, lib.mantras
    stmt = select(p.c.passage_id, p.c.mantra_id).where(p.c.searched)
    if scope == "mini":
        stmt = stmt.join(m, m.c.mantra_id == p.c.mantra_id).where(m.c.in_mini)
    elif scope != "full":
        raise ValueError(f"scope must be 'mini' or 'full', not {scope!r}")
    with get_engine().connect() as conn:
        return {row.passage_id: row.mantra_id for row in conn.execute(stmt)}


def _lines(path: Path) -> Iterator[dict[str, Any]]:
    """The rows of a JSON lines file. A missing file fails loudly: an empty index would not."""
    if not path.is_file():
        raise FileNotFoundError(f"no {path.name} in {path.parent}")
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _newest_keys(root: Path, field: str) -> dict[str, str]:
    """The key of each passage's or mantra's last line in done.jsonl."""
    return {row[field]: row["key"] for row in _lines(root / "done.jsonl")}


def _quarantine_kept(row: dict[str, Any], mantra_id: str) -> bool:
    """False for a card or a set of a left-out mantra written with its deity, seer and metre
    (D-66, 4.5): every one stored before 4.5, which has no `details_left_out`."""
    return not is_left_out(mantra_id) or row.get("details_left_out") is True


def sets_for_search(
    scope: str = "full", *, root: Path | None = None, passages: Mapping[str, str] | None = None
) -> Iterator[SetForSearch]:
    """Every set of the scope that passed its quote and term checks, newest per passage.
    `search_ok` is not read: it waits for the passage vectors. `root` and `passages` (passage
    ID to mantra ID) are for tests; by default they are the store and the library."""
    root = root or sets_run.store_dir()
    newest = _newest_keys(root, "passage_id")
    allowed = searched_passages(scope) if passages is None else passages
    for row in _lines(root / "sets.jsonl"):
        passage_id = row["passage_id"]
        if passage_id not in allowed or newest.get(passage_id) != row["key"]:
            continue
        if not _quarantine_kept(row, allowed[passage_id]):
            continue
        if row["quote_ok"] and row["terms_ok"]:
            yield SetForSearch(
                set_id=row["set_id"],
                mantra_id=allowed[passage_id],
                passage_id=passage_id,
                question_hi=row["question_hi"],
                question_en=row["question_en"],
            )


def cards_for_search(
    scope: str = "full", *, root: Path | None = None, passages: Mapping[str, str] | None = None
) -> Iterator[CardForSearch]:
    """The newest card of each mantra of the scope, with only its exact points whose passage
    is still searched, and only its topics in the list it was written on, with their labels.
    `root` and `passages` are for tests, as for `sets_for_search`."""
    root = root or cards_run.store_dir()
    newest = _newest_keys(root, "mantra_id")
    allowed = searched_passages(scope) if passages is None else passages
    mantras = set(allowed.values())
    labels: dict[str, dict[str, tuple[str, str]]] = {}
    for row in _lines(root / "cards.jsonl"):
        mantra_id = row["mantra_id"]
        if mantra_id not in mantras or newest.get(mantra_id) != row["card_id"]:
            continue
        if not _quarantine_kept(row, mantra_id):
            continue
        version = row.get("topics_version", FIRST_TOPICS)
        if version not in labels:
            labels[version] = {tid: (en, hi) for tid, en, hi in cards_run.load_topics(version)}
        listed = labels[version]
        yield CardForSearch(
            card_id=row["card_id"],
            mantra_id=mantra_id,
            gist_hi=row["gist_hi"],
            gist_en=row["gist_en"],
            key_terms=tuple(row["key_terms"]),
            exact_points=tuple(
                CardPointForSearch(
                    passage_id=point["passage_id"],
                    point_hi=point["point_hi"],
                    point_en=point["point_en"],
                )
                for point in exact_points(row)
                if allowed.get(point["passage_id"]) == mantra_id
            ),
            listed_topics=tuple(
                CardTopic(topic_id=tid, label_en=listed[tid][0], label_hi=listed[tid][1])
                for tid in listed_topics(row, frozenset(listed))
            ),
        )
