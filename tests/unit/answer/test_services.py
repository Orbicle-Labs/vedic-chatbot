"""The live services: session A's read functions mapped into the pipeline's types. The unit
tests stub A's functions and need no database. Invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from vedic.answer import services
from vedic.answer.services import DbLibrary, db_works
from vedic.db import lib_read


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
