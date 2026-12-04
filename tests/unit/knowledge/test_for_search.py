"""What search reads of the sets and cards (B2.1, B2.2): only checked rows, newest per item, in
the scope. Invented rows only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from vedic.knowledge import cards_run, for_search
from vedic.knowledge.for_search import (
    FIRST_TOPICS,
    CardForSearch,
    TopicTag,
    cards_for_search,
    mantras_for_topics,
    sets_for_search,
)

P1, P2, P3, P_OTHER = "a" * 20, "b" * 20, "c" * 20, "d" * 20
PASSAGES = {P1: "rig/1/1/1", P2: "rig/1/1/1", P3: "rig/1/1/2"}  # P_OTHER is not searched


def write_lines(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def a_set(set_id: str, key: str, passage_id: str, **checks: bool) -> dict[str, Any]:
    return {
        "set_id": set_id,
        "key": key,
        "passage_id": passage_id,
        "mantra_id": PASSAGES.get(passage_id, "rig/9/9/9"),
        "point": 1,
        "answer": "नदी बहती है",
        "question_hi": "नदी क्या करती है?",
        "question_en": "What does the river do?",
        "quote_ok": checks.get("quote_ok", True),
        "quote_span": [0, 3],
        "terms_ok": checks.get("terms_ok", True),
        "terms_missing": [],
        "search_ok": None,
    }


def test_sets_give_only_checked_sets_of_the_newest_key_in_the_scope(tmp_path: Path) -> None:
    write_lines(
        tmp_path / "sets.jsonl",
        [
            a_set("s1", "k1", P1),
            a_set("s2", "k1", P1, quote_ok=False),
            a_set("s3", "k1", P1, terms_ok=False),
            a_set("s4", "old", P2),  # P2 was sent again under k2, which gave no set
            a_set("s5", "k3", P3),
            a_set("s6", "k4", P_OTHER),  # not a searched passage of the scope
        ],
    )
    write_lines(
        tmp_path / "done.jsonl",
        [
            {"key": "k1", "passage_id": P1, "job_id": "j1", "sets": 3},
            {"key": "old", "passage_id": P2, "job_id": "j1", "sets": 1},
            {"key": "k3", "passage_id": P3, "job_id": "j1", "sets": 1},
            {"key": "k4", "passage_id": P_OTHER, "job_id": "j1", "sets": 1},
            {"key": "k2", "passage_id": P2, "job_id": "j2", "sets": 0},
        ],
    )
    found = list(sets_for_search("mini", root=tmp_path, passages=PASSAGES))
    assert [(s.set_id, s.mantra_id, s.passage_id) for s in found] == [
        ("s1", "rig/1/1/1", P1),
        ("s5", "rig/1/1/2", P3),
    ]
    assert found[0].question_en == "What does the river do?"
    with pytest.raises(ValidationError):
        found[0].question_hi = "?"  # type: ignore[misc]


def a_card(card_id: str, mantra_id: str, **extra: Any) -> dict[str, Any]:
    point = {"point_hi": "जल", "point_en": "Water", "quote": "नदी", "quote_span": [0, 3]}
    return {
        "card_id": card_id,
        "mantra_id": mantra_id,
        "gist_hi": "जल और वन",
        "gist_en": "Water and forest",
        "points": [
            {**point, "passage_id": P1, "quote_ok": True},
            {**point, "passage_id": P2, "quote_ok": False},  # a near miss: left out
            {**point, "passage_id": None, "quote_ok": False},  # out of range: left out
            {**point, "passage_id": P_OTHER, "quote_ok": True},  # no longer searched
            {**point, "passage_id": P3, "quote_ok": True},  # another mantra's passage
        ],
        "key_terms": ["जल", "वन"],
        "topics": ["t001"],
        "topics_unknown": ["t2", "t999"],
        "points_ok": False,
        "topics_ok": False,
        **extra,
    }


@pytest.fixture
def topic_lists(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []
    lists = {
        FIRST_TOPICS: [("t001", "Water", "जल"), ("t002", "Forest", "वन")],
        "v-next": [("t001", "Rivers", "नदियाँ")],
        "v-base": [("t001", "Water", "जल"), ("t002", "Rain", "वर्षा"), ("t003", "Sky", "आकाश")],
        # reviewed from v-base: t002 folded into t001, t003 removed, t004 added
        "v-reviewed": [("t001", "Water", "जल"), ("t004", "Hills", "पहाड़")],
    }
    bases = {"v-reviewed": cards_run.ListBasis("v-base", {"t002": "t001", "t003": None})}

    def load(version: str) -> list[tuple[str, str, str]]:
        asked.append(version)
        return lists[version]

    monkeypatch.setattr(cards_run, "load_topics", load)
    monkeypatch.setattr(
        cards_run, "list_basis", lambda version: bases.get(version, cards_run.ListBasis(None, {}))
    )
    return asked


def test_cards_give_the_newest_card_with_exact_points_and_named_topics(
    tmp_path: Path, topic_lists: list[str]
) -> None:
    write_lines(
        tmp_path / "cards.jsonl",
        [
            a_card("c-old", "rig/1/1/1"),  # stored before a card named its topic list
            a_card("c-new", "rig/1/1/1", topics_version="v-next"),
            a_card("c2", "rig/1/1/2"),
            a_card("c3", "rig/9/9/9"),  # not in the scope
        ],
    )
    write_lines(
        tmp_path / "done.jsonl",
        [
            {"key": "c-old", "mantra_id": "rig/1/1/1", "job_id": "j1"},
            {"key": "c2", "mantra_id": "rig/1/1/2", "job_id": "j1"},
            {"key": "c3", "mantra_id": "rig/9/9/9", "job_id": "j1"},
            {"key": "c-new", "mantra_id": "rig/1/1/1", "job_id": "j2"},
        ],
    )
    found = {c.mantra_id: c for c in cards_for_search("mini", root=tmp_path, passages=PASSAGES)}
    assert sorted(found) == ["rig/1/1/1", "rig/1/1/2"]
    new, old_list = found["rig/1/1/1"], found["rig/1/1/2"]
    assert new.card_id == "c-new" and new.key_terms == ("जल", "वन")
    # only the exact point whose passage is this mantra's and still searched
    assert [(p.passage_id, p.point_en) for p in new.exact_points] == [(P1, "Water")]
    assert [p.passage_id for p in old_list.exact_points] == [P3]
    # topics named from the card's own list; a short ID is mended, an unknown one dropped
    assert [(t.topic_id, t.label_en) for t in new.listed_topics] == [("t001", "Rivers")]
    assert [(t.topic_id, t.label_en, t.label_hi) for t in old_list.listed_topics] == [
        ("t001", "Water", "जल"),
        ("t002", "Forest", "वन"),
    ]
    assert sorted(topic_lists) == sorted([FIRST_TOPICS, "v-next"])  # each list is read once
    assert isinstance(new, CardForSearch)


def _tagged(tmp_path: Path, cards: list[dict[str, Any]]) -> None:
    write_lines(tmp_path / "cards.jsonl", cards)
    write_lines(
        tmp_path / "done.jsonl",
        [{"key": c["card_id"], "mantra_id": c["mantra_id"], "job_id": "j1"} for c in cards],
    )


TAG_PASSAGES = {**PASSAGES, "e" * 20: "rig/1/1/10", "f" * 20: "sama/1"}
WORKS = {P1: "RiverNotesHindi", P3: "HillSongsHindi", "e" * 20: "RiverNotesHindi"}


def test_a_topic_gives_the_mantras_whose_card_names_it_the_strongest_first(
    tmp_path: Path, topic_lists: list[str]
) -> None:
    exact = {"point_hi": "जल", "point_en": "Water", "quote": "नदी", "quote_ok": True}
    _tagged(
        tmp_path,
        [
            a_card("c1", "rig/1/1/1", topics=["t002", "t001"], topics_unknown=[]),
            a_card("c2", "rig/1/1/2", topics=["t001"], topics_unknown=[]),
            a_card(
                "c3", "rig/1/1/10", topics=["t001"], topics_unknown=[],
                points=[{**exact, "passage_id": "e" * 20}, {**exact, "passage_id": "e" * 20}],
            ),
            a_card("c4", "sama/1", topics=["t001"], topics_unknown=[], points=[]),
        ],
    )  # fmt: skip
    found = mantras_for_topics(
        ["t001", "t002", "t404"],
        "mini",
        topics_version=FIRST_TOPICS,
        root=tmp_path,
        passages=TAG_PASSAGES,
        works=WORKS,
    )
    # rank 1 first; at one rank, more evidence first, then Veda and reference order
    assert [(t.mantra_id, t.rank, t.evidence, t.evidence_works) for t in found["t001"]] == [
        ("rig/1/1/2", 1, (P3,), ("HillSongsHindi",)),
        ("rig/1/1/10", 1, ("e" * 20,), ("RiverNotesHindi",)),
        ("sama/1", 1, (), ()),
        ("rig/1/1/1", 2, (P1,), ("RiverNotesHindi",)),
    ]
    assert [(t.mantra_id, t.rank, t.card_id) for t in found["t002"]] == [("rig/1/1/1", 1, "c1")]
    assert found["t404"] == []  # a topic no card names
    assert all(isinstance(t, TopicTag) and t.topics_version == FIRST_TOPICS for t in found["t001"])


def test_no_topic_ids_give_every_topic_of_the_list(tmp_path: Path, topic_lists: list[str]) -> None:
    _tagged(tmp_path, [a_card("c2", "rig/1/1/2", topics=["t002"], topics_unknown=[])])
    found = mantras_for_topics(
        None, "mini", topics_version=FIRST_TOPICS, root=tmp_path, passages=PASSAGES, works=WORKS
    )
    assert list(found) == ["t001", "t002"]  # the draft list's topics, in its order
    assert found["t001"] == [] and [t.mantra_id for t in found["t002"]] == ["rig/1/1/2"]


def test_only_cards_written_on_the_asked_topic_list_tag_a_mantra(
    tmp_path: Path, topic_lists: list[str]
) -> None:
    _tagged(
        tmp_path,
        [
            a_card("c1", "rig/1/1/1", topics_version="v-next"),
            a_card("c2", "rig/1/1/2", topics=["t001"], topics_unknown=[]),
        ],
    )
    on_draft = mantras_for_topics(
        ["t001"], "mini", topics_version=FIRST_TOPICS, root=tmp_path, passages=PASSAGES, works=WORKS
    )
    assert [t.mantra_id for t in on_draft["t001"]] == ["rig/1/1/2"]
    on_next = mantras_for_topics(
        ["t001"], "mini", topics_version="v-next", root=tmp_path, passages=PASSAGES, works=WORKS
    )
    assert [(t.mantra_id, t.topics_version) for t in on_next["t001"]] == [("rig/1/1/1", "v-next")]


def test_a_reviewed_list_reads_the_cards_of_its_draft_through_the_review(
    tmp_path: Path, topic_lists: list[str]
) -> None:
    _tagged(
        tmp_path,
        [
            # on the draft: t003 removed, t002 folded into t001, so t001 alone, at rank 1
            a_card("c1", "rig/1/1/1", topics=["t003", "t002", "t001"], topics_version="v-base"),
            a_card("c2", "rig/1/1/2", topics=["t002"], topics_version="v-base"),
            a_card("c3", "rig/1/1/10", topics=["t004", "t001"], topics_version="v-reviewed"),
            a_card("c4", "sama/1", topics=["t001"], topics_unknown=[]),  # another list's
        ],
    )
    found = mantras_for_topics(
        None, "mini", topics_version="v-reviewed", root=tmp_path, passages=TAG_PASSAGES, works=WORKS
    )
    assert list(found) == ["t001", "t004"]
    assert [(t.mantra_id, t.rank, t.card_id) for t in found["t001"]] == [
        ("rig/1/1/1", 1, "c1"),
        ("rig/1/1/2", 1, "c2"),
        ("rig/1/1/10", 2, "c3"),
    ]
    assert [(t.mantra_id, t.rank) for t in found["t004"]] == [("rig/1/1/10", 1)]
    assert {t.topics_version for tags in found.values() for t in tags} == {"v-reviewed"}
    on_base = mantras_for_topics(
        ["t003"], "mini", topics_version="v-base", root=tmp_path, passages=TAG_PASSAGES, works=WORKS
    )
    assert [(t.mantra_id, t.rank) for t in on_base["t003"]] == [("rig/1/1/1", 1)]


def test_cards_name_the_topic_list_they_were_written_on(
    tmp_path: Path, topic_lists: list[str]
) -> None:
    _tagged(
        tmp_path, [a_card("c1", "rig/1/1/1"), a_card("c2", "rig/1/1/2", topics_version="v-next")]
    )
    found = {c.mantra_id: c for c in cards_for_search("mini", root=tmp_path, passages=PASSAGES)}
    assert found["rig/1/1/1"].topics_version == FIRST_TOPICS  # stored before a card named it
    assert found["rig/1/1/2"].topics_version == "v-next"


def test_a_missing_file_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"done\.jsonl"):
        list(sets_for_search("mini", root=tmp_path, passages=PASSAGES))
    write_lines(tmp_path / "done.jsonl", [])
    with pytest.raises(FileNotFoundError, match=r"cards\.jsonl"):
        list(cards_for_search("mini", root=tmp_path, passages=PASSAGES))


class _Engine:
    """Answers each query with the works of the passage IDs it binds, and keeps each list."""

    def __init__(self, works: dict[str, str]) -> None:
        self.works = works
        self.bound: list[list[str]] = []

    @contextmanager
    def connect(self) -> Iterator[_Engine]:
        yield self

    def execute(self, stmt: Any) -> list[SimpleNamespace]:
        (ids,) = stmt.compile().params.values()
        self.bound.append(list(ids))
        return [
            SimpleNamespace(passage_id=p, work_id=self.works[p]) for p in ids if p in self.works
        ]


def test_the_works_of_many_passages_are_read_in_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(for_search, "WORKS_CHUNK", 2)
    passages = {f"{n:020d}" for n in range(5)}
    engine = _Engine({p: f"Work{p[-1]}" for p in passages if p != "0" * 20})
    found = for_search._works_of(passages, engine)  # type: ignore[arg-type]
    assert [len(chunk) for chunk in engine.bound] == [2, 2, 1]
    assert sorted(found) == sorted(passages - {"0" * 20}) and found["0" * 19 + "3"] == "Work3"
    assert for_search._works_of(set(), engine) == {} and len(engine.bound) == 3  # type: ignore[arg-type]
