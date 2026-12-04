"""What search reads of the question-and-answer sets and the study cards (B2.1, B2.2), and the
cards' topic tags (`mantras_for_topics`, for theme questions, B3.1).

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
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, select

from vedic.core.database import get_engine
from vedic.core.ids import VEDAS, parse_mantra_id
from vedic.db import lib_tables as lib
from vedic.knowledge import cards_run, sets_run
from vedic.knowledge.cards import exact_points, listed_topics
from vedic.library.shifted import is_left_out

# The topic list of the cards stored before a card named its own: the pilot's 200 (#140).
FIRST_TOPICS = "v1-draft"
# The list that theme questions are asked on: version 1, reviewed from the draft (A2.3, #109).
CURRENT_TOPICS = "v1"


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
    listed_topics: tuple[CardTopic, ...]  # in the card's order, the strongest first
    topics_version: str = FIRST_TOPICS  # the topic list the card was written on


class TopicTag(BaseModel):
    """A mantra tagged with a topic by its study card (A2.6, B3.1). Search-only (rule 7)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    topic_id: str
    mantra_id: str
    # The strength: the topic's place in its card's topics, 1 the strongest. The card prompt
    # asks for at most 5, the strongest first (prompts/cards).
    rank: int
    card_id: str
    topics_version: str
    # The searched passages of the mantra that the card's exact points quote, in the card's
    # order, each once. A card's points are not tied to one topic, so this is the card's.
    evidence: tuple[str, ...]
    # The works of those passages, each once, in the same order: the works that agree.
    evidence_works: tuple[str, ...]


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
            topics_version=version,
        )


def mantras_for_topics(
    topic_ids: Iterable[str] | None = None,
    scope: str = "full",
    *,
    topics_version: str = CURRENT_TOPICS,
    root: Path | None = None,
    passages: Mapping[str, str] | None = None,
    works: Mapping[str, str] | None = None,
) -> dict[str, list[TopicTag]]:
    """For each given topic of the list `topics_version`, or with None for every topic of that
    list, the mantras of the scope whose newest study card names it, the strongest first: by
    rank, then by more evidence passages, then in Veda and reference order. A topic that no
    card names gets an empty list.

    A card counts when it was written on `topics_version`, or on the list that `topics_version`
    was reviewed from (`based_on` in its YAML, task A2.3): such a card's topics are read through
    the review, a kept ID as itself, a folded one as the topic it was folded into, a removed one
    not at all, and its ranks are counted again over what is left. A card on any other list
    does not count, so a topic ID is never read against a list it does not belong to. Every tag
    names `topics_version`, the list of its topic ID; `card_id` names the card.

    The tags come from the cards as `cards_for_search` gives them; nothing is stored. Each
    call reads the card store and the database again. `root`, `passages` and `works` (passage
    ID to work ID) are for tests."""
    if topic_ids is None:
        topic_ids = [tid for tid, _, _ in cards_run.load_topics(topics_version)]
    found: dict[str, list[TopicTag]] = {tid: [] for tid in dict.fromkeys(topic_ids)}
    basis = cards_run.list_basis(topics_version)
    tagged: list[tuple[CardForSearch, list[str], tuple[str, ...]]] = []
    for card in cards_for_search(scope, root=root, passages=passages):
        on_list = _on_list(card, topics_version, basis)
        if any(tid in found for tid in on_list):
            evidence = tuple(dict.fromkeys(point.passage_id for point in card.exact_points))
            tagged.append((card, on_list, evidence))
    if works is None:
        works = _works_of({passage for _, _, evidence in tagged for passage in evidence})
    for card, on_list, evidence in tagged:
        evidence_works = tuple(dict.fromkeys(works[p] for p in evidence if p in works))
        for rank, topic_id in enumerate(on_list, start=1):
            if topic_id in found:
                found[topic_id].append(
                    TopicTag(
                        topic_id=topic_id,
                        mantra_id=card.mantra_id,
                        rank=rank,
                        card_id=card.card_id,
                        topics_version=topics_version,
                        evidence=evidence,
                        evidence_works=evidence_works,
                    )
                )
    for tags in found.values():
        tags.sort(key=_strongest_first)
    return found


def _on_list(card: CardForSearch, version: str, basis: cards_run.ListBasis) -> list[str]:
    """A card's topics as IDs of the list `version`, the strongest first, each once."""
    if card.topics_version == version:
        return [topic.topic_id for topic in card.listed_topics]
    if basis.based_on is None or card.topics_version != basis.based_on:
        return []
    read = (basis.removed.get(t.topic_id, t.topic_id) for t in card.listed_topics)
    return [tid for tid in dict.fromkeys(read) if tid is not None]


WORKS_CHUNK = 10_000  # passage IDs a query binds, far under PostgreSQL's 65,535 parameters


def _works_of(passage_ids: set[str], engine: Engine | None = None) -> dict[str, str]:
    """The work of each given passage, read `WORKS_CHUNK` IDs at a time, so the cards of the
    whole library fit (B on #357)."""
    if not passage_ids:
        return {}
    ids = sorted(passage_ids)
    p = lib.passages
    found: dict[str, str] = {}
    with (engine or get_engine()).connect() as conn:
        for start in range(0, len(ids), WORKS_CHUNK):
            chunk = ids[start : start + WORKS_CHUNK]
            stmt = select(p.c.passage_id, p.c.work_id).where(p.c.passage_id.in_(chunk))
            found.update({row.passage_id: row.work_id for row in conn.execute(stmt)})
    return found


def _strongest_first(tag: TopicTag) -> tuple[int, int, int, tuple[int, ...]]:
    veda, parts = parse_mantra_id(tag.mantra_id)
    return (tag.rank, -len(tag.evidence), VEDAS.index(veda), parts)
