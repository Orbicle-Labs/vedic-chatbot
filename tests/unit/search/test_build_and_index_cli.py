"""The store, the wiring of one scope, and vedic index, with A's read functions faked."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog.testing
from typer.testing import CliRunner

import vedic.search.build as build
import vedic.search.index_cli as cli
from vedic.core.config import load_config
from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow, LookupMantraRow, PassageRow
from vedic.knowledge.for_search import CardForSearch
from vedic.search.keyword import build_indexes
from vedic.search.sets_cards import card_rows, card_units
from vedic.search.store import DbPassageStore

runner = CliRunner()

ROWS = [
    IndexPassageRow(
        passage_id="p01",
        record_id="WorkA|rig/1/1/1|1",
        mantra_id="rig/1/1/1",
        work_id="WorkA",
        lang="hi",
        sections=["भावार्थ"],
        text="नदी बहती है",
        veda="rig",
    ),
    IndexPassageRow(
        passage_id="p02",
        record_id="WorkB|rig/1/1/1|1",
        mantra_id="rig/1/1/1",
        work_id="WorkB",
        lang="en",
        sections=["Purport"],
        text="the river flows",
        veda="rig",
    ),
    IndexPassageRow(
        passage_id="p03",
        record_id="WorkB|rig/1/1/2|1",
        mantra_id="rig/1/1/2",
        work_id="WorkB",
        lang="en",
        sections=["Purport"],
        text="the hill is high",
        veda="rig",
    ),
]


@pytest.fixture
def fake_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def searched_passages(
        scope: str = "full", batch_size: int = 2000
    ) -> Iterator[list[IndexPassageRow]]:
        yield ROWS[:2]
        yield ROWS[2:]

    monkeypatch.setattr(lib_read, "searched_passages", searched_passages)
    monkeypatch.setattr(
        lib_read,
        "passages_by_ids",
        lambda ids: {
            r.passage_id: PassageRow(**r.model_dump(exclude={"veda"}))
            for r in ROWS
            if r.passage_id in ids
        },
    )
    monkeypatch.setattr(
        lib_read,
        "searched_passages_for_mantras",
        lambda ids, scope="full": [
            PassageRow(**r.model_dump(exclude={"veda"})) for r in ROWS if r.mantra_id in ids
        ],
    )
    monkeypatch.setattr(
        lib_read,
        "mantras_for_lookup",
        lambda scope="full": [
            LookupMantraRow(
                mantra_id="rig/1/1/1",
                text="कखगा चछजा टठडा",
                pada="कखगा । चछजा । टठडा",
                group_id="rig/1/1/1",
            ),
            LookupMantraRow(
                mantra_id="rig/1/1/2",
                text="पफबा यरला शषसा",
                pada="पफबा । यरला । शषसा",
                group_id="rig/1/1/2",
            ),
        ],
    )
    # The pool's twin step (on since E4) and same-text step read these two.
    monkeypatch.setattr(
        lib_read, "twin_passages", lambda ids, scope="full": {pid: [] for pid in ids}
    )
    monkeypatch.setattr(lib_read, "same_text_mantras", lambda ids: {m: [] for m in ids})

    def no_database() -> None:
        raise AssertionError("a unit test reached the database: fake that read function")

    # Any read not faked above fails here too, not only in CI, where no database runs (#119).
    monkeypatch.setattr(lib_read, "get_engine", no_database)
    monkeypatch.setattr(build, "indexes_root", lambda scope: tmp_path / "indexes" / scope)
    monkeypatch.setattr(cli, "indexes_root", lambda scope: tmp_path / "indexes" / scope)
    monkeypatch.setattr(cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    return tmp_path


def test_the_store_turns_a_rows_into_passages_grouped_by_mantra(fake_library: Path) -> None:
    store = DbPassageStore("full")
    by_id = asyncio.run(store.passages(["p02", "missing"]))
    assert list(by_id) == ["p02"] and by_id["p02"].sections == ["Purport"]
    grouped = asyncio.run(store.passages_of_mantras(["rig/1/1/1"]))
    assert [p.passage_id for p in grouped["rig/1/1/1"]] == ["p01", "p02"]


def test_vedic_index_keyword_builds_the_three_indexes(fake_library: Path) -> None:
    result = runner.invoke(cli.app, ["keyword", "--scope", "full"])
    assert result.exit_code == 0, result.output
    assert "deva: build" in result.output and "latn: build" in result.output
    assert "roman: build" in result.output
    assert "3 searched passages read" in result.output


def test_an_unknown_scope_is_refused(fake_library: Path) -> None:
    result = runner.invoke(cli.app, ["keyword", "--scope", "everything"])
    assert result.exit_code == 2 and "--scope must be one of" in result.output


def test_a_load_without_archived_vectors_loads_nothing(fake_library: Path) -> None:
    result = runner.invoke(cli.app, ["load", "--collection", "passages", "--scope", "full"])
    assert result.exit_code == 1
    assert "3 of 3 passages have no archived vector" in result.output


def test_the_wired_search_has_the_exact_and_keyword_arms_and_finds_a_quote(
    fake_library: Path,
) -> None:
    runner.invoke(cli.app, ["keyword", "--scope", "full"])
    from vedic.contracts.models import QuestionForms, Route, Understanding

    service = asyncio.run(build.build_search("full"))
    assert service.arms == ("exact_mantra", "kw_passage", "kw_roman")
    question = Understanding(
        route=Route.SPECIFIC,
        user_language="en",
        user_script="Latn",
        standalone_question="where does the river flow?",
        forms=QuestionForms(original="where does the river flow?", devanagari="चछजा टठडा कहाँ है"),
    )
    pool = asyncio.run(service.retriever.retrieve(question))
    assert (
        pool[0].passage.mantra_id == "rig/1/1/1"
    )  # the exact arm's quote and the keyword hit agree
    assert {"p01", "p02"} <= {c.passage.passage_id for c in pool}  # "the" also reaches p03


def test_the_dense_arm_stays_off_unless_asked(fake_library: Path) -> None:
    service = asyncio.run(build.build_search("full"))
    assert "dense_passage" not in service.arms


def test_a_question_typed_in_roman_letters_reaches_the_devanagari_passage(
    fake_library: Path,
) -> None:
    runner.invoke(cli.app, ["keyword", "--scope", "full"])
    from vedic.contracts.models import QuestionForms, Route, Understanding

    service = asyncio.run(build.build_search("full"))
    question = Understanding(
        route=Route.SPECIFIC,
        user_language="hi",
        user_script="Latn",
        standalone_question="nadee bahatee",
        forms=QuestionForms(original="nadee bahatee"),
    )
    pool = asyncio.run(service.retriever.retrieve(question))
    assert pool and pool[0].passage.passage_id == "p01"  # नदी बहती, typed in Roman letters


def test_a_disabled_arm_is_wired_but_not_listed(
    fake_library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(cli.app, ["keyword", "--scope", "full"])
    config = load_config("pipeline")
    config["arms"]["kw_roman"]["enabled"] = False
    settings = build.RetrieverSettings.from_pipeline(config)
    monkeypatch.setattr(build.RetrieverSettings, "from_pipeline", lambda: settings)
    assert asyncio.run(build.build_search("full")).arms == ("exact_mantra", "kw_passage")


def test_the_service_starts_without_the_dense_arms_when_qdrant_is_down(
    fake_library: Path,
) -> None:
    """#152 and #155: Qdrant unreachable at build time leaves both dense arms out, the build
    still returns, and one `dense_unavailable` line per collection names the error's class."""

    class DownQdrant:
        async def collection_exists(self, name: str) -> bool:
            raise ConnectionError("invented: Qdrant is down")

    runner.invoke(cli.app, ["keyword", "--scope", "full"])
    with structlog.testing.capture_logs() as logs:
        service = asyncio.run(build.build_search("full", qdrant=DownQdrant(), dense=True))  # type: ignore[arg-type]
    assert service.arms == ("exact_mantra", "kw_passage", "kw_roman")
    down = [entry for entry in logs if entry["event"] == "dense_unavailable"]
    assert [entry["collection"] for entry in down] == [
        "passages_full",
        "translations_full",
        "questions_full",
        "cards_full",
    ]
    assert {entry["error"] for entry in down} == {"ConnectionError"}
    assert all("invented" not in str(entry) for entry in down)  # the class, never the text


def test_the_card_and_question_arms_are_wired_when_their_stores_exist(
    fake_library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B2.1 and B2.2: `kw_card` from indexes/<scope>/cards/, and `dense_question` and
    `dense_card` from their collections, each listed once the pipeline enables it."""
    card = CardForSearch(
        card_id="c1", mantra_id="rig/1/1/1", gist_hi="गढ़ा सार", gist_en="an invented gist",
        key_terms=(), exact_points=(), listed_topics=(),
    )  # fmt: skip
    build_indexes(card_rows(card_units([card])), build.indexes_root("full") / "cards")
    runner.invoke(cli.app, ["keyword", "--scope", "full"])
    config = load_config("pipeline")
    for name in ("kw_card", "dense_card", "dense_question"):
        config["arms"][name]["enabled"] = True
    settings = build.RetrieverSettings.from_pipeline(config)
    monkeypatch.setattr(build.RetrieverSettings, "from_pipeline", lambda: settings)

    class EveryCollection:
        async def collection_exists(self, name: str) -> bool:
            return True

    service = asyncio.run(build.build_search("full", qdrant=EveryCollection(), dense=True))  # type: ignore[arg-type]
    assert {"kw_card", "dense_passage", "dense_question", "dense_card"} <= set(service.arms)
