"""The --max-usd contract of `vedic gen sets` (CLAUDE.md rule 4), and what `vedic gen cards`
sends. No database and no paid call: the reads and the batch calls are replaced."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.knowledge import cards_run, cli, sets_run
from vedic.knowledge.cards import CardPassage, MantraForCard
from vedic.knowledge.sets import PassageForSets, item_key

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
    monkeypatch.setattr(
        sets_run, "searched_ids", lambda conn, scope="full": [p.passage_id for p in PASSAGES]
    )
    monkeypatch.setattr(
        sets_run,
        "load_passages",
        lambda conn, ids: [p for p in PASSAGES if p.passage_id in set(ids)],
    )
    monkeypatch.setattr(sets_run, "done_keys", lambda root=None: set())
    monkeypatch.setattr(sets_run, "pending_job_keys", lambda root=None: {})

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

    monkeypatch.setattr(sets_run, "done_keys", lambda root=None: _Everything())
    monkeypatch.setattr(sets_run, "pending_job_keys", lambda root=None: {"msgbatch_waiting": {}})
    monkeypatch.setattr(sets_run, "save_job_keys", lambda jobs, root=None: None)
    monkeypatch.setattr(cli, "poll_batch", poll)
    result = _run("--max-usd", "0", "--pilot", "3")
    assert result.exit_code == 0, result.output
    assert "3 done or waiting, 0 to send" in result.output
    assert "Nothing to send" in result.output
    assert polled == ["msgbatch_waiting"]  # fetched; submit_batch would have raised


def test_an_experiment_keeps_its_own_store_and_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    # #38: a comparison run with another setting is never taken for a product set.
    roots: list[object] = []
    monkeypatch.setattr(sets_run, "done_keys", lambda root=None: roots.append(root) or set())
    result = _run("--max-usd", "0", "--pilot", "3", "--experiment", "no-thinking")
    assert result.exit_code == 0, result.output
    assert "Experiment no-thinking: kept apart" in result.output
    assert str(roots[0]).replace("\\", "/").endswith("knowledge/sets-experiments/no-thinking")
    product = item_key(PASSAGES[0], "sha", "model")
    assert item_key(PASSAGES[0], "sha", "model", "no-thinking") != product
    assert item_key(PASSAGES[0], "sha", "model", None) == product


def test_an_experiment_name_must_be_plain() -> None:
    result = _run("--max-usd", "0", "--experiment", "../sets")
    assert result.exit_code == 2
    assert "small letters, digits and hyphens" in result.output


def test_the_mini_scope_reaches_the_passage_read(monkeypatch: pytest.MonkeyPatch) -> None:
    scopes: list[str] = []

    def searched(conn: object, scope: str = "full") -> list[str]:
        scopes.append(scope)
        return [p.passage_id for p in PASSAGES[:1]]

    monkeypatch.setattr(sets_run, "searched_ids", searched)
    result = _run("--max-usd", "0", "--pilot", "0", "--scope", "mini")
    assert result.exit_code == 0, result.output
    assert scopes == ["mini"] and "Items: 1" in result.output


def test_cards_send_the_topic_list_as_shared_text_and_each_mantra_on_its_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    # #121: the gateway caches the shared text with the prompt file, so the topic list is not
    # paid in full in every request.
    mantra = MantraForCard(
        mantra_id="rig/1/1/1",
        mantra_text="कखगा चछजा",
        pada="कखगा । चछजा ॥",
        deity="",
        seer="",
        metre="",
        passages=(CardPassage("a" * 20, "River Notes English", "en", "The river runs."),),
    )
    monkeypatch.setattr(cards_run, "load_topics", lambda version: [("t001", "Water", "जल")])
    monkeypatch.setattr(cards_run, "mantra_ids", lambda conn, scope="full": [mantra.mantra_id])
    monkeypatch.setattr(cards_run, "load_mantras", lambda conn, ids: [mantra])
    monkeypatch.setattr(cards_run, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(sets_run, "save_job_keys", lambda jobs, root=None: None)
    sent: list[tuple[Any, str]] = []

    class _Job:
        job_id = "msgbatch_test"

    async def submit(role: str, prompt: Any, items: Any, **kwargs: Any) -> _Job:
        sent.append((items, kwargs.get("shared", "")))
        return _Job()

    monkeypatch.setattr(cli, "submit_batch", submit)
    result = CliRunner().invoke(cli.app, ["cards", "--max-usd", "5", "--pilot", "1"])
    assert result.exit_code == 0, result.output
    [(items, shared)] = sent
    assert shared == "TOPICS\nt001\tWater\tजल"
    assert items[0].user.startswith("MANTRA\n") and "t001" not in items[0].user
