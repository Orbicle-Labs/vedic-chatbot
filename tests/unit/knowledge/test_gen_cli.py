"""The --max-usd contract of `vedic gen sets` (CLAUDE.md rule 4). No database and no paid call:
the passage reads and the batch calls are replaced."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.knowledge import cli, sets_run
from vedic.knowledge.sets import PassageForSets

PASSAGES = [
    PassageForSets(
        passage_id=f"{n:020x}",
        mantra_id="rig/1/1/1",
        work_id="RiverNotesEnglish",
        work_title="River Notes English",
        lang="en",
        text="The river runs past the old mill.",
    )
    for n in range(3)
]


class _Engine:
    @contextmanager
    def connect(self) -> Iterator[None]:
        yield None


@pytest.fixture(autouse=True)
def _no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_engine", lambda: _Engine())
    monkeypatch.setattr(sets_run, "searched_ids", lambda conn: [p.passage_id for p in PASSAGES])
    monkeypatch.setattr(
        sets_run,
        "load_passages",
        lambda conn, ids: [p for p in PASSAGES if p.passage_id in set(ids)],
    )
    monkeypatch.setattr(sets_run, "done_keys", lambda: set())
    monkeypatch.setattr(sets_run, "pending_job_keys", lambda: {})

    def no_paid_call(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a paid call was made")

    monkeypatch.setattr(cli, "submit_batch", no_paid_call)
    monkeypatch.setattr(cli, "poll_batch", no_paid_call)
    monkeypatch.setattr(cli, "fetch_batch", no_paid_call)


def _run(*args: str) -> Any:
    return CliRunner().invoke(cli.app, ["sets", *args])


def test_max_usd_zero_prints_the_estimate_and_spends_nothing() -> None:
    result = _run("--max-usd", "0", "--pilot", "3")
    assert result.exit_code == 0, result.output
    assert "Items: 3" in result.output and "Cost estimate: $" in result.output
    assert "estimate only" in result.output


def test_an_estimate_above_the_ceiling_is_refused() -> None:
    result = _run("--max-usd", "0.0000001")
    assert result.exit_code == 1
    assert "Refused: the estimate is above" in result.output


def test_without_max_usd_and_nobody_to_type_a_yes_it_refuses() -> None:
    result = _run()
    assert result.exit_code == 2
    assert "nobody here can type a yes" in result.output


def test_a_negative_ceiling_is_refused() -> None:
    assert _run("--max-usd", "-1").exit_code == 2


class _Everything(set[str]):
    def __contains__(self, item: object) -> bool:
        return True


def test_with_nothing_to_send_max_usd_zero_still_fetches_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Rule 4: a run that cannot spend goes to its end at --max-usd 0 (D-60, #83).
    polled: list[str] = []

    class _Job:
        status = "submitted"

    async def poll(job_id: str, **kwargs: Any) -> _Job:
        polled.append(job_id)
        return _Job()

    monkeypatch.setattr(sets_run, "done_keys", lambda: _Everything())
    monkeypatch.setattr(sets_run, "pending_job_keys", lambda: {"msgbatch_waiting": {}})
    monkeypatch.setattr(sets_run, "save_job_keys", lambda jobs: None)
    monkeypatch.setattr(cli, "poll_batch", poll)
    result = _run("--max-usd", "0", "--pilot", "3")
    assert result.exit_code == 0, result.output
    assert "3 done or waiting, 0 to send" in result.output
    assert "Nothing to send" in result.output
    assert polled == ["msgbatch_waiting"]  # fetched; submit_batch would have raised
