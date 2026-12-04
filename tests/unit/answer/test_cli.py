"""`vedic answer ask`: one question from the terminal. Fakes and invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from vedic.answer import cli
from vedic.answer.pipeline import Event, Services
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.cli import app as vedic_app
from vedic.contracts.models import (
    Candidate,
    Clarify,
    Decision,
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
def audit_rows(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Session D's audit writer, faked: the rows it was given, and nothing written anywhere."""
    rows: list[tuple[Any, ...]] = []

    def record_question(
        request_id: str,
        session_id: str,
        earlier: Sequence[Any],
        record: Any,
        shown: dict[str, Any] | None = None,
    ) -> None:
        rows.append((request_id, session_id, tuple(earlier), record, shown))

    monkeypatch.setattr("vedic.ops.audit.record_question", record_question)
    return rows


@pytest.fixture
def fake_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit_rows: list[tuple[Any, ...]]
) -> list[str]:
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
    assert "All calls, the selector's included: $0.0000" in result.output


def test_each_question_writes_its_audit_row_with_a_cli_request_id(
    fake_services: list[str], audit_rows: list[tuple[Any, ...]]
) -> None:
    # Rule 11: every answer writes an audit row, from the terminal as from the API.
    result = runner.invoke(vedic_app, ["answer", "ask", "Namaste"])
    assert result.exit_code == 0, result.output
    [(request_id, session_id, earlier, record, shown)] = audit_rows
    assert request_id.startswith("cli-") and record.request_id == request_id
    assert (session_id, earlier) == ("cli", ())
    assert record.decision is Decision.DECLINED and record.question == "Namaste"
    assert shown is not None and shown["decision"] == "declined"  # as the page drew it


def test_a_question_that_ends_in_an_error_still_writes_its_audit_row(
    fake_services: list[str], audit_rows: list[tuple[Any, ...]]
) -> None:
    # Nothing is recorded in the gateway, so the understand step's call fails.
    result = runner.invoke(vedic_app, ["answer", "ask", "Why is the invented lamp kept lit?"])
    assert result.exit_code == 1
    [(request_id, _, _, record, _)] = audit_rows
    assert request_id.startswith("cli-") and record.error is not None


@pytest.mark.parametrize(
    "args",
    [
        ["--scope", "everything"],
        ["--mode", "fast"],
        ["--attribution", "maybe"],
        ["--gap-rule", "sometimes"],
        ["--selector-doubt", "perhaps"],
        ["--support-prompt", "99"],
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


def test_a_support_prompt_version_is_taken_only_when_its_file_exists() -> None:
    # C4.2: a version measured before wiring, for one question. 0 keeps C's.
    assert cli.support_prompt(0) is None
    assert cli.support_prompt(2) == ("support_check", 2)
    assert cli.measured_prompt("write_normal", 6) == ("write_normal", 6)
    with pytest.raises(typer.BadParameter):
        cli.support_prompt(99)
    with pytest.raises(typer.BadParameter):
        cli.measured_prompt("write_normal", 99)


def test_the_dropped_sentences_are_listed_with_their_check_and_verdict() -> None:
    from vedic.contracts.models import Citation, SentenceChecks, Support

    partly = SentenceChecks(id_ok=True, span_ok=True, support=Support.PARTLY)

    def cite(pid: str) -> Citation:
        return Citation(passage_id=pid, cited_text="x", start_block=0, end_block=1)

    out = cli.dropped_lines(
        [
            (Sentence(text="An invented uncited line."), "source"),
            (
                Sentence(text="An invented added claim.", checks=partly, citations=[cite("p1")]),
                "support",
            ),
            (
                Sentence(text="An invented stray cite.", citations=[cite("p1"), cite("p7")]),
                "source",
            ),
        ],
        read_ids=("p1", "p2"),
    )
    assert out == [
        "",
        "Dropped by the checks: 3",
        "  [source, support not_checked, no citation] An invented uncited line.",
        "  [support, support partly, cites p1] An invented added claim.",
        "  [source, support not_checked, cites p1, p7*] An invented stray cite.",
    ]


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
