"""`vedic answer ask`: one question from the terminal. Fakes and invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.answer import cli
from vedic.answer.pipeline import Event, Services
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.cli import app as vedic_app
from vedic.contracts.models import (
    Candidate,
    Clarify,
    Reference,
    Selection,
    Sentence,
    StageEvent,
    Understanding,
)
from vedic.llm.testing import temp_gateway

runner = CliRunner()


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("small talk never searches")


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("small talk never selects")


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {}


@pytest.fixture
def fake_services(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing recorded: any model call would fail
    built: list[str] = []

    async def build(scope: str) -> Services:
        built.append(scope)
        return Services(retriever=NoSearch(), selector=NoSelect(), works=works)

    monkeypatch.setattr("vedic.answer.services.build_services", build)
    return built


def test_the_answer_group_is_on_the_vedic_command() -> None:
    result = runner.invoke(vedic_app, ["--help"])
    assert result.exit_code == 0 and "answer" in result.output


def test_one_question_is_answered_with_its_decision_and_record(fake_services: list[str]) -> None:
    result = runner.invoke(vedic_app, ["answer", "ask", "Namaste", "--record"])
    assert result.exit_code == 0, result.output
    assert fake_services == ["mini"]
    assert fixed_reply("greeting", "hi", "Latn") in result.output
    assert "Decision: declined" in result.output
    assert '"request_id": "cli-' in result.output  # the record, with this command's request ID


@pytest.mark.parametrize(
    "args",
    [
        ["--scope", "everything"],
        ["--mode", "fast"],
        ["--attribution", "maybe"],
        ["--gap-rule", "sometimes"],
        ["--selector-doubt", "perhaps"],
    ],
)
def test_an_unknown_setting_is_refused_before_anything_runs(
    fake_services: list[str], args: list[str]
) -> None:
    result = runner.invoke(vedic_app, ["answer", "ask", "Namaste", *args])
    assert result.exit_code != 0
    assert fake_services == []  # refused before the database or Qdrant is touched


def test_the_settings_change_only_what_is_named() -> None:
    assert cli.switches("off", "", "write") == {"attribution": "off", "selector_doubt": "write"}
    assert cli.switches("", "", "") == {}


def test_each_event_is_shown_as_the_page_draws_it() -> None:
    ref = Reference(mantra_id="rig/1/1/1", work_id="w", display="Rigveda 1.1.1 · An Invented Work")
    stage = StageEvent(
        request_id="r", stage="search", status="done", message_key="stage.search", elapsed_ms=12,
        count=3,
    )  # fmt: skip
    assert cli.lines(Event(kind="stage", stage=stage)) == ["  . search (12 ms, 3)"]
    asked = Clarify(question="Which invented lamp?", options=["The first", "The second"])
    assert cli.lines(Event(kind="clarify", clarify=asked)) == [
        "Which invented lamp?",
        "  - The first",
        "  - The second",
    ]
    sentence = Sentence(text="An invented sentence.")
    assert cli.lines(Event(kind="sentence", sentence=sentence)) == ["An invented sentence."]
    assert cli.lines(Event(kind="references", references=(ref,))) == [
        "",
        "References:",
        "  [1] Rigveda 1.1.1 · An Invented Work",
    ]
