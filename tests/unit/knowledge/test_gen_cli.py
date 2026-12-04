"""The --max-usd contract of `vedic gen sets` (CLAUDE.md rule 4), and what `vedic gen cards`
sends. No database and no paid call: the reads and the batch calls are replaced."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.knowledge import cards_run, cli, sets_run, topics_run
from vedic.knowledge import translations as tr
from vedic.knowledge.cards import CardPassage, MantraForCard
from vedic.knowledge.sets import ROLE, ROLE_NO_THINKING, PassageForSets, item_key
from vedic.llm import ledger
from vedic.llm.batch import batch_hold_usd
from vedic.llm.config import Role, model_book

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
def _no_database(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The stores live under a temporary work folder: a test never reads or writes the real
    # ones, such as an experiment's recorded setting on the laptop that runs the sets.
    monkeypatch.setattr(sets_run, "get_settings", lambda: SimpleNamespace(work_dir=tmp_path))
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


# #283: the sets without thinking are sent with their own role, so no run edits
# config/models.yaml, and an experiment's store keeps the one setting it was made with.


def _no_thinking_role(**changes: Any) -> Role:
    base = model_book().role(ROLE)
    return base.model_copy(update={"name": ROLE_NO_THINKING, "no_thinking": True, **changes})


def _with_role(monkeypatch: pytest.MonkeyPatch, role: Role | None) -> None:
    """The config's model book, with `role` as sets_no_thinking, or without that role."""
    book = model_book()
    roles = {name: r for name, r in book.roles.items() if name != ROLE_NO_THINKING}
    if role is not None:
        roles[ROLE_NO_THINKING] = role
    patched = book.model_copy(update={"roles": roles})
    monkeypatch.setattr(cli, "model_book", lambda: patched)
    # The gateway reads config/models.yaml itself, where this role is not, so its hold (#335)
    # is left out of these tests of the role.
    monkeypatch.setattr(cli, "batch_hold_usd", lambda *args, **kwargs: 0.0)


def _sending(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The roles of the batches sent, with no paid call."""
    roles: list[str] = []

    class _Job:
        job_id = "msgbatch_test"

    async def submit(role: str, prompt: Any, items: Any, **kwargs: Any) -> _Job:
        roles.append(role)
        return _Job()

    monkeypatch.setattr(cli, "submit_batch", submit)
    return roles


def test_a_no_thinking_batch_goes_with_its_own_role_and_the_store_records_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_role(monkeypatch, _no_thinking_role())
    roles = _sending(monkeypatch)
    result = _run("--max-usd", "5", "--pilot", "3", "--experiment", "no-thinking", "--no-thinking")
    assert result.exit_code == 0, result.output
    assert roles == [ROLE_NO_THINKING]
    assert "Thinking off: role sets_no_thinking" in result.output
    assert sets_run.recorded_role(sets_run.store_dir("no-thinking")) == ROLE_NO_THINKING


def test_the_product_run_still_goes_with_the_role_sets_and_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roles = _sending(monkeypatch)
    result = _run("--max-usd", "5", "--pilot", "3")
    assert result.exit_code == 0, result.output
    assert roles == [ROLE]
    assert sets_run.recorded_role(sets_run.store_dir()) is None


def test_an_estimate_only_records_no_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_role(monkeypatch, _no_thinking_role())
    result = _run("--max-usd", "0", "--pilot", "3", "--experiment", "no-thinking", "--no-thinking")
    assert result.exit_code == 0, result.output
    assert sets_run.recorded_role(sets_run.store_dir("no-thinking")) is None


def test_no_thinking_needs_an_experiment(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_role(monkeypatch, _no_thinking_role())
    result = _run("--max-usd", "0", "--no-thinking")
    assert result.exit_code == 2
    assert "--no-thinking needs --experiment" in result.output


def test_no_thinking_is_refused_until_its_role_is_in_the_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_role(monkeypatch, None)
    result = _run("--max-usd", "0", "--experiment", "no-thinking", "--no-thinking")
    assert result.exit_code == 2
    assert "Session D adds it" in result.output


@pytest.mark.parametrize(
    "change", [{"max_tokens": 4000}, {"effort": "medium"}, {"no_thinking": False}]
)
def test_a_no_thinking_role_that_changes_more_than_thinking_is_refused(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]
) -> None:
    _with_role(monkeypatch, _no_thinking_role(**change))
    result = _run("--max-usd", "0", "--experiment", "no-thinking", "--no-thinking")
    assert result.exit_code == 2
    assert "nothing else changed" in result.output


@pytest.mark.parametrize(
    ("made_with", "flags"), [(ROLE_NO_THINKING, ()), (ROLE, ("--no-thinking",))]
)
def test_a_store_made_with_one_setting_refuses_the_other(
    monkeypatch: pytest.MonkeyPatch, made_with: str, flags: tuple[str, ...]
) -> None:
    _with_role(monkeypatch, _no_thinking_role())
    sets_run.record_role(sets_run.store_dir("no-thinking"), made_with)
    result = _run("--max-usd", "0", "--experiment", "no-thinking", *flags)
    assert result.exit_code == 2
    assert f"was made with the role {made_with}" in result.output


def test_a_store_keeps_the_role_of_its_first_batch(tmp_path: Path) -> None:
    sets_run.record_role(tmp_path, ROLE_NO_THINKING)
    sets_run.record_role(tmp_path, ROLE)
    assert sets_run.recorded_role(tmp_path) == ROLE_NO_THINKING


def test_the_mini_scope_reaches_the_passage_read(monkeypatch: pytest.MonkeyPatch) -> None:
    scopes: list[str] = []

    def searched(conn: object, scope: str = "full") -> list[str]:
        scopes.append(scope)
        return [p.passage_id for p in PASSAGES[:1]]

    monkeypatch.setattr(sets_run, "searched_ids", searched)
    result = _run("--max-usd", "0", "--pilot", "0", "--scope", "mini")
    assert result.exit_code == 0, result.output
    assert scopes == ["mini"] and "Items: 1" in result.output


MANTRA = MantraForCard(
    mantra_id="rig/1/1/1",
    mantra_text="कखगा चछजा",
    pada="कखगा । चछजा ॥",
    deity="",
    seer="",
    metre="",
    passages=(CardPassage("a" * 20, "River Notes English", "en", "The river runs."),),
)


def _one_mantra_for_cards(monkeypatch: pytest.MonkeyPatch, store: Any) -> None:
    monkeypatch.setattr(cards_run, "load_topics", lambda version: [("t001", "Water", "जल")])
    monkeypatch.setattr(cards_run, "mantra_ids", lambda conn, scope="full": [MANTRA.mantra_id])
    monkeypatch.setattr(cards_run, "load_mantras", lambda conn, ids: [MANTRA])
    monkeypatch.setattr(cards_run, "store_dir", lambda: store)
    monkeypatch.setattr(sets_run, "save_job_keys", lambda jobs, root=None: None)


def test_cards_send_the_topic_list_as_shared_text_and_each_mantra_on_its_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    # #121: the gateway caches the shared text with the prompt file, so the topic list is not
    # paid in full in every request.
    _one_mantra_for_cards(monkeypatch, tmp_path)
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


# Every call of `vedic gen` carries its command's tag, so `vedic ops spend` names its origin:
# a call with no tag is of unknown origin (#271). The batch's cost is logged when it is fetched,
# so the fetch must be inside the tag as well as the submit.


class _Stop(Exception):
    """Ends the command at its first call, once the call's tag is seen."""


def _seeing_the_tag(seen: list[str | None]) -> Any:
    async def call(*args: Any, **kwargs: Any) -> None:
        seen.append(ledger._TAG.get())
        raise _Stop

    return call


def test_a_sets_batch_is_sent_under_the_tag_gen_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str | None] = []
    monkeypatch.setattr(cli, "submit_batch", _seeing_the_tag(seen))
    result = _run("--max-usd", "5", "--pilot", "3")
    assert isinstance(result.exception, _Stop), result.output
    assert seen == ["gen-sets"]


def test_an_experiments_batch_is_fetched_under_its_own_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Ended:
        status = "ended"

    seen: list[str | None] = []

    async def poll(job_id: str, **kwargs: Any) -> _Ended:
        seen.append(ledger._TAG.get())
        return _Ended()

    monkeypatch.setattr(sets_run, "done_keys", lambda root=None: _Everything())
    monkeypatch.setattr(sets_run, "pending_job_keys", lambda root=None: {"msgbatch_ended": {}})
    monkeypatch.setattr(cli, "poll_batch", poll)
    monkeypatch.setattr(cli, "fetch_batch", _seeing_the_tag(seen))
    result = _run("--max-usd", "0", "--pilot", "3", "--experiment", "no-thinking")
    assert isinstance(result.exception, _Stop), result.output
    assert seen == ["gen-sets-no-thinking", "gen-sets-no-thinking"]  # the poll, then the fetch


def test_a_cards_batch_is_sent_under_the_tag_of_its_topic_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    _one_mantra_for_cards(monkeypatch, tmp_path)
    seen: list[str | None] = []
    monkeypatch.setattr(cli, "submit_batch", _seeing_the_tag(seen))
    result = CliRunner().invoke(cli.app, ["cards", "--max-usd", "5", "--pilot", "1"])
    assert isinstance(result.exception, _Stop), result.output
    assert seen == ["gen-cards-v1"]


def test_a_translations_batch_is_sent_under_the_tag_gen_translations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passage = tr.PassageToTranslate("c" * 20, "en", "The river runs past the old mill.")
    monkeypatch.setattr(cli, "_translation_passages", lambda scope, pilot: [passage])
    seen: list[str | None] = []
    monkeypatch.setattr(cli, "submit_batch", _seeing_the_tag(seen))
    result = CliRunner().invoke(cli.app, ["translations", "--max-usd", "5"])
    assert isinstance(result.exception, _Stop), result.output
    assert seen == ["gen-translations"]


def test_the_topic_lists_call_is_made_under_the_tag_gen_topics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(topics_run, "subject_lines", lambda conn: ["Rivers and rain"] * 3)
    monkeypatch.setattr(topics_run, "load_draft", lambda key: None)
    seen: list[str | None] = []
    monkeypatch.setattr(cli, "complete_structured", _seeing_the_tag(seen))
    result = CliRunner().invoke(cli.app, ["topics", "--max-usd", "5"])
    assert isinstance(result.exception, _Stop), result.output
    assert seen == ["gen-topics"]


def test_a_command_that_stops_leaves_no_tag_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str | None] = []
    monkeypatch.setattr(cli, "submit_batch", _seeing_the_tag(seen))
    result = _run("--max-usd", "5", "--pilot", "3")
    assert isinstance(result.exception, _Stop) and seen == ["gen-sets"]
    assert ledger._TAG.get() is None


# #335: a batch command prints what the gateway holds against the daily cap until the batches
# are fetched, for the very batches it sends. The gateway's own test holds that the figure is
# the one submit_batch takes.

Batch = tuple[str, Any, list[str], Any, str]  # role, prompt, user turns, schema, shared text


def _holding_and_sending(monkeypatch: pytest.MonkeyPatch) -> tuple[list[Batch], list[Batch]]:
    """The batches the hold was asked for, and the batches sent, with no paid call."""
    held: list[Batch] = []
    sent: list[Batch] = []

    def hold(role: str, prompt: Any, users: Any, *, schema: Any = None, shared: str = "") -> float:
        held.append((role, prompt, list(users), schema, shared))
        return batch_hold_usd(role, prompt, users, schema=schema, shared=shared)

    class _Job:
        job_id = "msgbatch_test"

    async def submit(role: str, prompt: Any, items: Any, **kwargs: Any) -> _Job:
        users = [item.user for item in items]
        sent.append((role, prompt, users, kwargs.get("schema"), kwargs.get("shared", "")))
        return _Job()

    monkeypatch.setattr(cli, "batch_hold_usd", hold)
    monkeypatch.setattr(cli, "submit_batch", submit)
    return held, sent


def _printed_hold(output: str) -> str:
    [figure] = re.findall(r"The gateway holds at most \$([0-9.]+)", output)
    return str(figure)


def _hold_of(batches: list[Batch]) -> float:
    return sum(batch_hold_usd(r, p, u, schema=s, shared=sh) for r, p, u, s, sh in batches)


def test_the_sets_print_the_gateways_hold_for_the_batches_they_send(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held, sent = _holding_and_sending(monkeypatch)
    result = _run("--max-usd", "5", "--pilot", "3", "--batch-items", "2")
    assert result.exit_code == 0, result.output
    assert len(sent) == 2 and held == sent
    assert _hold_of(sent) > 0 and _printed_hold(result.output) == f"{_hold_of(sent):.2f}"
    assert "until the 2 batches are fetched" in result.output


def test_max_usd_zero_prints_the_gateways_hold_too(monkeypatch: pytest.MonkeyPatch) -> None:
    held, sent = _holding_and_sending(monkeypatch)
    result = _run("--max-usd", "0", "--pilot", "3")
    assert result.exit_code == 0, result.output
    assert len(held) == 1 and not sent
    assert "until the batch is fetched" in result.output and "estimate only" in result.output


def test_the_cards_print_the_gateways_hold_with_their_shared_topic_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    _one_mantra_for_cards(monkeypatch, tmp_path)
    held, sent = _holding_and_sending(monkeypatch)
    result = CliRunner().invoke(cli.app, ["cards", "--max-usd", "5", "--pilot", "1"])
    assert result.exit_code == 0, result.output
    assert held == sent and sent[0][4] == "TOPICS\nt001\tWater\tजल"
    assert _printed_hold(result.output) == f"{_hold_of(sent):.2f}"


def test_the_translations_print_the_gateways_hold_for_the_batches_they_send(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passage = tr.PassageToTranslate("c" * 20, "en", "The river runs past the old mill.")
    monkeypatch.setattr(cli, "_translation_passages", lambda scope, pilot: [passage])
    monkeypatch.setattr(sets_run, "save_job_keys", lambda jobs, root=None: None)
    held, sent = _holding_and_sending(monkeypatch)
    result = CliRunner().invoke(cli.app, ["translations", "--max-usd", "5"])
    assert result.exit_code == 0, result.output
    assert len(sent) == 1 and held == sent
    assert _printed_hold(result.output) == f"{_hold_of(sent):.2f}"
