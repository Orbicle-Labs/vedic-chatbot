"""The live services: session A's read functions mapped into the pipeline's types. The unit
tests stub A's functions and need no database. Invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from vedic.answer import services
from vedic.answer.paths import Dictionary
from vedic.answer.services import DbDictionary, DbLibrary, db_works
from vedic.db import lib_read


@pytest.fixture(autouse=True)
def _no_card_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here reads the card store: session B's theme finder is given no tags."""
    from vedic.search.themes import TopicFinder

    monkeypatch.setattr(services, "topic_finder", lambda scope: TopicFinder({}))


def test_the_library_maps_a_passages_rows_and_keeps_the_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def rows(mantra_ids: Sequence[str], scope: str, engine: Any) -> list[lib_read.PassageRow]:
        seen.update(ids=list(mantra_ids), scope=scope)
        return [
            lib_read.PassageRow(
                passage_id="p1",
                record_id="w|rig/1/1/1|1",
                mantra_id="rig/1/1/1",
                work_id="w",
                lang="en",
                sections=["Purport"],
                text="An invented passage.",
            )
        ]

    monkeypatch.setattr(lib_read, "searched_passages_for_mantras", rows)
    (passage,) = DbLibrary("mini").passages_of(["rig/1/1/1"])
    assert seen == {"ids": ["rig/1/1/1"], "scope": "mini"}
    assert (passage.passage_id, passage.work_id, passage.sections) == ("p1", "w", ["Purport"])


def test_the_dictionary_maps_a_passages_rows_and_passes_key_mantras_and_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def rows(
        key: str, mantra_ids: Sequence[str], scope: str, engine: Any
    ) -> list[lib_read.PassageRow]:
        seen.update(key=key, ids=list(mantra_ids), scope=scope)
        return [
            lib_read.PassageRow(
                passage_id="p7",
                record_id="w|rig/1/1/2|1",
                mantra_id="rig/1/1/2",
                work_id="w",
                lang="hi",
                sections=["Word meanings"],
                text="An invented word and its invented meaning.",
            )
        ]

    monkeypatch.setattr(lib_read, "word_meaning_passages", rows)
    dictionary: Dictionary = DbDictionary("mini")  # mypy holds it to the protocol
    (passage,) = dictionary.passages_for_word("key", ["rig/1/1/2", "rig/1/1/1"])
    assert seen == {"key": "key", "ids": ["rig/1/1/2", "rig/1/1/1"], "scope": "mini"}
    assert (passage.passage_id, passage.mantra_id, passage.sections) == (
        "p7",
        "rig/1/1/2",
        ["Word meanings"],
    )


def test_works_come_with_their_display_names(monkeypatch: pytest.MonkeyPatch) -> None:
    def by_ids(work_ids: Sequence[str], engine: Any) -> dict[str, lib_read.WorkNamesRow]:
        return {"w": lib_read.WorkNamesRow(work_id="w", title="An Invented Work", author=None)}

    def for_mantra(mantra_id: str, engine: Any) -> list[Any]:
        return [
            lib_read.MantraWorkRow(
                work_id="w", title="An Invented Work", author="A. Writer", lang="en", searched=True
            )
        ]

    monkeypatch.setattr(lib_read, "works_by_ids", by_ids)
    monkeypatch.setattr(lib_read, "works_for_mantra", for_mantra)
    assert db_works(["w"])["w"].title == "An Invented Work"
    (work,) = DbLibrary("mini").works_of("rig/1/1/1")
    assert (work.title, work.author) == ("An Invented Work", "A. Writer")


@pytest.mark.data
@pytest.mark.paid
async def test_g1_a_question_on_the_library_ends_in_a_checked_answer_or_not_found() -> None:
    """Gate G1 on this laptop: needs the library in Postgres (D1.8) and pays a few cents."""
    from vedic.answer.pipeline import answer_question

    built = await services.build_services("mini")
    events = [
        event
        async for event in answer_question(
            "What do the commentators say about Rigveda 1.1.1?",
            request_id="g1-check",
            services=built,
        )
    ]
    last = events[-1]
    assert last.kind == "done"
    assert last.decision is not None
    shown = [event.sentence for event in events if event.sentence is not None]
    assert all(s.checks.id_ok and s.checks.span_ok for s in shown)


def test_the_support_check_switch_is_read_and_must_be_true_or_false() -> None:
    assert services.support_check_on() is True  # config/pipeline.yaml as it is
    assert services.support_check_on({"normal": {"support_check": False}}) is False
    with pytest.raises(ValueError, match="support_check"):
        services.support_check_on({"normal": {"support_check": "no"}})


def test_the_list_finder_reads_a_rows_answer_in_either_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, str]] = []

    def one_row(kind: str, text: str, scope: str, engine: Any = None) -> Any:
        calls.append((kind, text, scope))
        if "Testadeva" not in text:
            return None
        return lib_read.MantraListRow(
            kind="deity", name="Testadeva", typed="Testadeva", mantra_ids=["rig/1/2/1", "rig/1/1/1"]
        )

    monkeypatch.setattr(lib_read, "mantras_listed", one_row)
    find = services.db_list_finder("mini")
    listing = find("Which mantras have the deity Testadeva?")
    assert listing is not None
    assert listing.ids() == ["rig/1/1/1", "rig/1/2/1"]
    assert calls[-1][0] == "deity" and calls[-1][2] == "mini"
    assert find("Which mantras have the deity Nobody?") is None
    assert find("What does Testadeva mean?") is None  # a meaning question is no list

    def family(kind: str, text: str, scope: str, engine: Any = None) -> Any:
        return [
            lib_read.MantraListRow(
                kind="metre", name="Fakachhanda", typed="x", mantra_ids=["sama/2"]
            ),
            lib_read.MantraListRow(
                kind="metre", name="Virat Fakachhanda", typed="x", mantra_ids=[]
            ),
        ]

    monkeypatch.setattr(lib_read, "mantras_listed", family)
    rows = services.db_list_finder("full")("Which mantras are in the Fakachhanda metre?")
    assert rows is not None and [r.name for r in rows.rows] == ["Fakachhanda"]  # empty row left out


# #144: the live service asks session B's build for the dense arm, with a Qdrant client.


class _Search:
    retriever = object()
    selector = object()
    arms = ("exact_mantra", "dense_passage")


@pytest.mark.parametrize("enabled", [True, False])
async def test_the_service_asks_for_the_dense_arm_when_the_pipeline_enables_it(
    monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    seen: dict[str, Any] = {}

    async def build(scope: str, *, dense: bool = False, qdrant: Any = None) -> _Search:
        seen.update(scope=scope, dense=dense, qdrant=qdrant)
        return _Search()

    monkeypatch.setattr(services, "build_search", build)
    monkeypatch.setattr(services, "exact_index", lambda scope: None)
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: enabled)
    built = await services.build_services("mini")
    assert built.arms == ("exact_mantra", "dense_passage")  # kept for every run to show
    assert seen["dense"] is enabled
    assert (seen["qdrant"] is not None) is enabled


async def test_the_service_turns_the_summary_on_and_a_measured_run_can_turn_it_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-78, on in the code on Brain's word: build_services has the summary with its defaults,
    and "summary off" is None. Measured runs take it off by dataclasses.replace."""
    import dataclasses

    from vedic.answer.summary import SummarySettings

    async def build(scope: str, *, dense: bool = False, qdrant: Any = None) -> _Search:
        return _Search()

    monkeypatch.setattr(services, "build_search", build)
    monkeypatch.setattr(services, "exact_index", lambda scope: None)
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: False)
    built = await services.build_services("mini")
    assert built.summary == SummarySettings()
    assert built.summary.time_limit_s == 9.0
    assert dataclasses.replace(built, summary=None).summary is None


async def test_the_theme_finder_is_built_once_for_the_scope_and_is_the_topic_hook(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B3.1 (#358): session B's finder is read once, for the service's scope, and handed to the
    collect step as it is. The planner picks no topic yet (`topics` is none), so it is not asked."""
    from vedic.answer.planner import no_topics

    asked: list[str] = []

    def finder(scope: str) -> Any:
        asked.append(scope)
        return lambda topic_ids: [f"rig/1/1/{n}" for n, _ in enumerate(topic_ids, 1)]

    async def build(scope: str, *, dense: bool = False, qdrant: Any = None) -> _Search:
        return _Search()

    monkeypatch.setattr(services, "build_search", build)
    monkeypatch.setattr(services, "exact_index", lambda scope: None)
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: False)
    monkeypatch.setattr(services, "topic_finder", finder)
    built = await services.build_services("full")
    assert asked == ["full"]
    assert built.topic_mantras(["invented-topic"]) == ["rig/1/1/1"]
    assert built.topics is no_topics


async def test_the_service_wires_the_quoted_mantra_guard_over_its_own_exact_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-76 (#382): the service's guard is on, over the exact index it builds once for the
    reference finder. A quoted segment of one mantra's words gives that mantra."""
    from dataclasses import dataclass

    from vedic.answer.quoted import no_quotes

    @dataclass(frozen=True)
    class Match:
        mantra_id: str
        tier: str

    class Index:
        def match_text(self, text: str) -> list[Match]:
            return [Match("rig/1/1/1", "quote")] if text == "कल्पित दीपक" else []

    built_for: list[str] = []
    given: list[Any] = []

    def index_of(scope: str) -> Index:
        built_for.append(scope)
        return Index()

    def references(index: Any) -> Any:
        given.append(index)
        return lambda text: None

    async def build(scope: str, *, dense: bool = False, qdrant: Any = None) -> _Search:
        return _Search()

    monkeypatch.setattr(services, "build_search", build)
    monkeypatch.setattr(services, "exact_index", index_of)
    monkeypatch.setattr(services, "reference_finder", references)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: False)
    built = await services.build_services("mini")
    assert built.find_quoted is not no_quotes
    assert built.find_quoted("इस 'कल्पित दीपक' का भाव क्या है?") == "rig/1/1/1"
    assert built.find_quoted("A question that quotes nothing?") is None
    assert built_for == ["mini"]  # one index for the scope, shared with the references
    assert len(given) == 1


async def test_the_service_takes_the_marks_off_quotes_found_nowhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-77: the built service has the quotation-mark step on, with the mantra reader it reads
    a cited mantra by. `Services`' own default stays off."""
    from dataclasses import fields

    from vedic.answer.pipeline import Services

    async def build(scope: str, *, dense: bool = False, qdrant: Any = None) -> _Search:
        return _Search()

    monkeypatch.setattr(services, "build_search", build)
    monkeypatch.setattr(services, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: False)
    built = await services.build_services("mini")
    assert built.unquote_unfound is True
    assert built.mantra_texts is lib_read.mantras_by_ids
    assert {f.name: f.default for f in fields(Services)}["unquote_unfound"] is False


def test_the_dense_switch_is_read_from_the_pipeline_file() -> None:
    assert services.dense_on({"arms": {"dense_passage": {"enabled": True}}}) is True
    assert services.dense_on({"arms": {"dense_passage": {"enabled": False}}}) is False
    services.dense_on()  # config/pipeline.yaml as it is: the key exists


def test_any_enabled_dense_arm_asks_for_qdrant_not_only_the_passages_arm() -> None:
    """Pipeline version 1 (5 Dec) adds dense_question, the sets' vectors. With the passages'
    arm off and a set arm on, the service must still ask session B's build for dense arms."""
    arms = {"dense_passage": {"enabled": False}, "dense_question": {"enabled": True}}
    assert services.dense_on({"arms": arms}) is True
    arms = {"dense_passage": {"enabled": False}, "dense_card": {"enabled": False}}
    assert services.dense_on({"arms": arms}) is False


async def test_every_arm_the_pipeline_enables_is_wired_when_its_store_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds the #144 fix: session B's real build, with every store present (faked), wires
    every arm that config/pipeline.yaml enables. A missing client or flag fails this test."""
    from vedic.core.config import load_config
    from vedic.search import build as search_build

    class Qdrant:  # a client whose collection exists, for any scope
        def __init__(self, url: str) -> None:
            self.url = url

        async def collection_exists(self, alias: str) -> bool:
            return True

    monkeypatch.setattr(services, "AsyncQdrantClient", Qdrant)
    monkeypatch.setattr(search_build, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    stores = {"deva": object(), "latn": object(), "roman": object()}
    monkeypatch.setattr(search_build, "load_indexes", lambda root: stores)

    built = await services.build_services("mini")
    arms = load_config("pipeline")["arms"]
    enabled = {name for name, spec in arms.items() if spec.get("enabled")}
    # Strict on purpose: an arm enabled in the file but not wired must fail here, not pass
    # unseen. If session B enables an arm its build cannot wire yet, this test says so.
    assert set(built.arms) == enabled


async def test_with_qdrant_down_the_service_starts_without_the_dense_arm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Brain's #151 note: Qdrant unreachable while the service is built must not stop the API.
    Session B's `build_search` catches it and leaves the dense arms out (5d03599); C's own
    catch is gone (#155). The service starts on the exact and keyword arms and closes its
    client once; a measured run still refuses, since `arms` then lacks the enabled dense arm."""
    from qdrant_client.http.exceptions import ResponseHandlingException

    from vedic.search import build as search_build

    closed: list[bool] = []

    class Down:
        def __init__(self, url: str) -> None:
            self.url = url

        async def collection_exists(self, alias: str) -> bool:
            raise ResponseHandlingException(ConnectionError("invented: no server"))

        async def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(services, "AsyncQdrantClient", Down)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: True)
    monkeypatch.setattr(search_build, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    stores = {"deva": object(), "latn": object(), "roman": object()}
    monkeypatch.setattr(search_build, "load_indexes", lambda root: stores)

    built = await services.build_services("mini")
    assert "dense_passage" not in built.arms
    assert {"exact_mantra", "kw_passage"} <= set(built.arms)
    assert closed == [True]


async def test_the_client_is_closed_when_the_scope_has_no_vector_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A scope with no vectors (the full library until 4 Dec): dense enabled, Qdrant up, no
    # collection for the scope.
    from vedic.search import build as search_build

    closed: list[bool] = []

    class NoCollection:
        def __init__(self, url: str) -> None:
            self.url = url

        async def collection_exists(self, alias: str) -> bool:
            return False

        async def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(services, "AsyncQdrantClient", NoCollection)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: True)
    monkeypatch.setattr(search_build, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(search_build, "load_indexes", lambda root: {"deva": object()})

    built = await services.build_services("full")
    assert "dense_passage" not in built.arms
    assert closed == [True]


async def test_the_client_stays_open_while_the_sets_arm_uses_it_without_passage_vectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A scope whose question sets are loaded (`questions_<scope>`) and whose passages have no
    vectors: dense_question is wired on the service's client, so the client must not be closed.
    Closed, every search of that arm would fail and the run would still name it as wired."""
    from vedic.search import build as search_build
    from vedic.search.sets_cards import QUESTIONS

    closed: list[bool] = []

    class SetsOnly:
        def __init__(self, url: str) -> None:
            self.url = url

        async def collection_exists(self, alias: str) -> bool:
            return alias == search_build.dense_alias("mini", QUESTIONS)

        async def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(services, "AsyncQdrantClient", SetsOnly)
    monkeypatch.setattr(services, "dense_on", lambda pipeline=None: True)
    monkeypatch.setattr(search_build, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "exact_index", lambda scope: object())
    monkeypatch.setattr(services, "reference_finder", lambda index: lambda text: None)
    monkeypatch.setattr(search_build, "load_indexes", lambda root: {"deva": object()})

    built = await services.build_services("mini")
    assert "dense_passage" not in built.arms
    assert "dense_question" in built.arms  # enabled in config/pipeline.yaml version 1
    assert closed == []
