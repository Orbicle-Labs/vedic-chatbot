"""C2.5's word-meaning path (C's log, 4 Dec): the passages that hold a meaning of the asked word
in session A's dictionary go first in the pool, before search's. Search still runs, so nothing
is replaced, and the path is off until a measured run turns it on. Invented rows only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.paths import MAX_PASSAGES, MAX_WORD_PASSAGES, with_word_meanings
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Passage, Selection, Understanding
from vedic.core.text import search_key
from vedic.knowledge.dictionary import entry_key
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway


def passage(n: int, mantra_id: str = "rig/1/1/1", work_id: str = "work_a") -> Passage:
    return Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=mantra_id,
        work_id=work_id,
        lang="hi",
        text=f"invented passage {n}",
    )


def hit(p: Passage, *arms: str) -> Candidate:
    return Candidate(passage=p, fused_score=1.0, arms=list(arms or ["kw_passage"]))


class FakeDictionary:
    """Answers by key and mantra, in the order of the mantras asked, as A's read does (#342)."""

    def __init__(self, entries: dict[tuple[str, str], list[Passage]]) -> None:
        self.entries = entries
        self.asked: list[tuple[str, list[str]]] = []

    def passages_for_word(self, key: str, mantra_ids: Sequence[str]) -> list[Passage]:
        self.asked.append((key, list(mantra_ids)))
        return [p for m in mantra_ids for p in self.entries.get((key, m), [])]


KEY = search_key(entry_key("दीपक"))  # the dictionary's own key (#342)
A1, A2, B1, C1 = passage(1), passage(2), passage(3, "rig/1/1/2"), passage(4, "rig/1/1/3")
MEANING_A, MEANING_C = passage(11), passage(14, "rig/1/1/3")  # word-meaning columns
SEARCH = [hit(A1), hit(B1), hit(A2), hit(C1)]


def test_the_passages_holding_the_meaning_go_first_and_search_s_follow_in_their_order() -> None:
    dictionary = FakeDictionary({(KEY, "rig/1/1/1"): [MEANING_A], (KEY, "rig/1/1/3"): [MEANING_C]})
    pool = with_word_meanings(dictionary, "दीपक", [], SEARCH)
    assert [c.passage.passage_id for c in pool] == ["p11", "p14", "p1", "p3", "p2", "p4"]
    assert [c.arms for c in pool[:2]] == [["dictionary"], ["dictionary"]]
    assert pool[2:] == SEARCH  # search's candidates are kept as they were


def test_without_a_named_mantra_the_pool_s_mantras_are_asked_in_pool_order() -> None:
    dictionary = FakeDictionary({})
    with_word_meanings(dictionary, "दीपक", [], SEARCH)
    assert dictionary.asked == [(KEY, ["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"])]


def test_a_named_mantra_is_asked_instead_of_the_pool_s() -> None:
    dictionary = FakeDictionary({(KEY, "rig/9/9/9"): [passage(20, "rig/9/9/9")]})
    pool = with_word_meanings(dictionary, "दीपक", ["rig/9/9/9", "rig/9/9/9"], SEARCH)
    assert dictionary.asked == [(KEY, ["rig/9/9/9"])]
    assert pool[0].passage.passage_id == "p20"


@pytest.mark.parametrize(
    ("word", "stored"),
    [
        ("\u0926\u0940\u0951\u092a\u0915", "\u0926\u0940\u092a\u0915"),  # an accent mark is dropped
        ("\u0926\u0940\u200d\u092a\u0915", "\u0926\u0940\u092a\u0915"),  # a joiner is dropped
        ("दीप:", "दीपः"),  # a colon is read as the visarga
    ],
)
def test_the_word_is_looked_up_by_the_dictionary_s_own_key(word: str, stored: str) -> None:
    dictionary = FakeDictionary({})
    with_word_meanings(dictionary, word, [], SEARCH)
    assert dictionary.asked[0][0] == search_key(entry_key(stored)) == search_key(stored)


def test_a_passage_search_found_too_keeps_its_arms_and_moves_first_once() -> None:
    dictionary = FakeDictionary({(KEY, "rig/1/1/2"): [B1, B1]})
    pool = with_word_meanings(dictionary, "दीपक", [], SEARCH)
    assert [c.passage.passage_id for c in pool] == ["p3", "p1", "p2", "p4"]
    assert pool[0].arms == ["kw_passage", "dictionary"]


def test_nothing_found_leaves_the_pool_as_it_was() -> None:
    assert with_word_meanings(FakeDictionary({}), "दीपक", [], SEARCH) == SEARCH


@pytest.mark.parametrize(("word", "pool"), [("", SEARCH), ("  ", SEARCH), ("दीपक", [])])
def test_no_word_or_no_mantra_asks_nothing(word: str, pool: list[Candidate]) -> None:
    dictionary = FakeDictionary({})
    assert with_word_meanings(dictionary, word, [], pool) == pool
    assert dictionary.asked == []


def test_the_pool_stays_at_its_size_and_the_dictionary_brings_at_most_its_share() -> None:
    search = [hit(passage(100 + n)) for n in range(MAX_PASSAGES)]
    found = [passage(500 + n) for n in range(MAX_WORD_PASSAGES + 5)]
    pool = with_word_meanings(FakeDictionary({(KEY, "rig/1/1/1"): found}), "दीपक", [], search)
    assert len(pool) == MAX_PASSAGES
    assert [c.passage for c in pool[:MAX_WORD_PASSAGES]] == found[:MAX_WORD_PASSAGES]
    assert pool[MAX_WORD_PASSAGES:] == search[: MAX_PASSAGES - MAX_WORD_PASSAGES]


# The pipeline: only the route word_meaning with a word asked reads the dictionary.

QUESTION = "What does the invented word mean?"
P1 = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="work_a",
    lang="en",
    text="The lamp always burns.",
)
P2 = Passage(
    passage_id="p2",
    record_id="r2",
    mantra_id="rig/1/1/2",
    work_id="work_b",
    lang="en",
    text="The lamp is a sign of care.",
)
MEANING = Passage(
    passage_id="p9",
    record_id="r9",
    mantra_id="rig/1/1/2",
    work_id="work_b",
    lang="hi",
    text="(दीपक) प्रकाश देने वाला",
)
WORKS = {
    "work_a": WorkNames(work_id="work_a", title="An Invented Commentary"),
    "work_b": WorkNames(work_id="work_b", title="Another Invented Work"),
}


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [hit(P1, "dense_passage"), hit(P2, "kw_passage")]


class Selector:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        self.seen = [c.passage.passage_id for c in candidates]
        return Selection(passage_ids=["p1", "p2"], can_answer=True)


def understood(route: str, word: str | None) -> str:
    fields: dict[str, Any] = {
        "route": route,
        "user_language": "en",
        "standalone_question": QUESTION,
        "devanagari": "इस शब्द का अर्थ क्या है?",
        "english": QUESTION,
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": word,
        "clarify_question": None,
        "clarify_options": [],
    }
    return UnderstandOut(**fields).model_dump_json()


SEGMENTS: list[CannedSegment] = [
    ("The lamp always burns", [("p1", 0, 1)]),
    (". ", []),
    ("The lamp is a sign of care", [("p2", 0, 1)]),
    (".", []),
]


def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, word: str | None) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(route, word),
        schema=UnderstandOut,
    )
    selected = [P1, P2]
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(selected, document_titles(selected, WORKS)),
        segments=SEGMENTS,
    )


def services(dictionary: FakeDictionary | None) -> tuple[Services, Selector]:
    selector = Selector()
    svc = Services(
        retriever=Retriever(),
        selector=selector,
        works=lambda ids: {w: WORKS[w] for w in ids if w in WORKS},
        unchecked_sentence="show",  # the replays record no support check
        dictionary=dictionary,
    )
    return svc, selector


def no_works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {}


async def run(svc: Services) -> list[Event]:
    return [event async for event in answer_question(QUESTION, request_id="req1", services=svc)]


def test_the_word_lookup_is_off_unless_a_dictionary_is_given() -> None:
    assert Services(retriever=Retriever(), selector=Selector(), works=no_works).dictionary is None


async def test_a_word_meaning_question_reads_the_dictionary_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, "word_meaning", "दीपक")
    dictionary = FakeDictionary({(KEY, "rig/1/1/2"): [MEANING]})
    svc, selector = services(dictionary)
    events = await run(svc)
    record = events[-1].record
    assert record is not None and record.error is None
    assert dictionary.asked == [(KEY, ["rig/1/1/1", "rig/1/1/2"])]
    assert selector.seen == ["p9", "p1", "p2"]
    assert record.pool_arms == {"dictionary": 1, "dense_passage": 1, "kw_passage": 1}


@pytest.mark.parametrize(("route", "word"), [("specific", "दीपक"), ("word_meaning", None)])
async def test_another_route_or_no_word_asked_never_reads_the_dictionary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, word: str | None
) -> None:
    replay(tmp_path, monkeypatch, route, word)
    dictionary = FakeDictionary({(KEY, "rig/1/1/2"): [MEANING]})
    svc, selector = services(dictionary)
    events = await run(svc)
    assert events[-1].record is not None
    assert dictionary.asked == []
    assert selector.seen == ["p1", "p2"]


class BrokenDictionary(FakeDictionary):
    """A lookup that fails, as when the database is down (D's note on landing 65)."""

    def passages_for_word(self, key: str, mantra_ids: Sequence[str]) -> list[Passage]:
        super().passages_for_word(key, mantra_ids)
        raise ConnectionError("invented: the database is down")


async def test_a_failed_lookup_leaves_search_s_pool_and_the_answer_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, "word_meaning", "दीपक")
    dictionary = BrokenDictionary({})
    svc, selector = services(dictionary)
    events = await run(svc)
    record = events[-1].record
    assert record is not None and record.error is None
    assert dictionary.asked  # it was asked, and its failure did not end the answer
    assert selector.seen == ["p1", "p2"]
    assert record.pool_arms == {"dense_passage": 1, "kw_passage": 1}
    assert record.decision == "answered"
