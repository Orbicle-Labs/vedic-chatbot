"""`vedic answer ask`: one question from the terminal. Fakes and invented text only."""

from __future__ import annotations

import io
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from vedic.answer import cli
from vedic.answer.pipeline import AskRecord, Event, Services
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.summary import SummarySentence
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


def test_a_stdout_sent_to_a_file_takes_devanagari_after_utf8_stdout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Brain, 7 Dec: `ask ... --record` sent to a file ended in a UnicodeEncodeError, because a
    # redirected stdout on Windows is cp1252. Invented text: नोरवा ज़ेलिक.
    raw = io.BytesIO()
    redirected = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", redirected)
    with pytest.raises(UnicodeEncodeError):
        redirected.write("नोरवा ज़ेलिक")
    cli.utf8_stdout()
    redirected.write("नोरवा ज़ेलिक\n")
    redirected.flush()
    assert raw.getvalue().decode("utf-8").splitlines() == ["नोरवा ज़ेलिक"]


def test_utf8_stdout_leaves_a_utf8_stream_and_a_plain_string_buffer_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    already = io.TextIOWrapper(io.BytesIO(), encoding="UTF-8")
    monkeypatch.setattr(sys, "stdout", already)
    cli.utf8_stdout()
    assert already.encoding == "UTF-8"  # not reconfigured: the name is read loosely
    plain = io.StringIO()
    monkeypatch.setattr(sys, "stdout", plain)
    cli.utf8_stdout()  # not a text wrapper over bytes: nothing to change, and no error
    plain.write("नोरवा")
    assert plain.getvalue() == "नोरवा"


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


def test_the_summary_is_shown_with_its_statements_and_counted_on_the_numbers_line() -> None:
    summary = (
        SummarySentence(text="An Invented Work says the lamp burns.", rests_on=(1, 3)),
        SummarySentence(text="Another Invented Work calls it care.", rests_on=(2,)),
    )
    assert cli.lines(Event(kind="summary", summary=summary)) == [
        "",
        "Summary (under the answer on the page):",
        "  An Invented Work says the lamp burns. (statements 1, 3)",
        "  Another Invented Work calls it care. (statements 2)",
    ]
    assert cli.lines(Event(kind="summary")) == []
    shown = AskRecord(
        request_id="r",
        question="Why the invented lamp?",
        summary=summary,
        summary_outcome="shown",
        summary_written=3,
    )
    late = AskRecord(request_id="r", question="Why the invented lamp?", summary_outcome="late")
    assert cli.lines(Event(kind="done", record=shown))[-1].endswith(", summary shown 2 of 3")
    assert cli.lines(Event(kind="done", record=late))[-1].endswith(", summary late")
    none_due = AskRecord(request_id="r", question="Why the invented lamp?")
    assert "summary" not in cli.lines(Event(kind="done", record=none_due))[-1]


def _row(qid: str, count: int, decision: str = "answered") -> dict[str, Any]:
    sentence = {"text": f"Invented statement of {qid}.", "citations": []}
    return {"qid": qid, "decision": decision, "sentences": [sentence] * count}


def test_the_summary_trial_picks_one_normal_english_one_deep_and_one_hindi_answer() -> None:
    answers = {
        "q1": _row("q1", 2),
        "q2": _row("q2", 4),
        "q3": _row("q3", 5),
        "q4": _row("q4", 3, decision="declined"),
        "q5": _row("q5", 3),
        "q6": _row("q6", 6),
    }
    traces: dict[str, dict[str, Any]] = {
        "q1": {"group": "en"},
        "q2": {"group": "en"},
        "q3": {"group": "en", "deep_parts": 3},
        "q4": {"group": "hi"},
        "q5": {"group": "hi"},
        "q6": {"group": "hi", "deep_parts": 2},
    }

    assert cli.pick_trial(answers, traces, 3) == [
        ("q2", "normal en"),
        ("q3", "deep"),
        ("q5", "normal hi"),
    ]
    assert cli.pick_trial(answers, traces, 3, each=2) == [
        ("q2", "normal en"),
        ("q3", "deep"),
        ("q6", "deep"),
        ("q5", "normal hi"),
    ]


def test_the_summary_trial_reads_each_tags_call_times_from_the_call_log(tmp_path: Path) -> None:
    from vedic.llm.ledger import CallRecord

    def record(tag: str, role: str, ms: int, out: int, status: str = "ok") -> str:
        return CallRecord(
            ts="2026-12-06T00:00:00+00:00",
            day="2026-12-06",
            call_id=f"{tag}-{role}-{ms}",
            attempt=1,
            provider="anthropic",
            model="a-model",
            role=role,
            status=status,  # type: ignore[arg-type]
            stop_reason="end_turn" if status == "ok" else None,
            output_tokens=out,
            duration_ms=ms,
            tag=tag,
        ).model_dump_json()

    log = tmp_path / "calls.jsonl"
    lines = [
        record("cli-summary-trial-a", "summarize", 4000, 250),
        record("cli-summary-trial-a", "support_check", 900, 12),
        record("cli-summary-trial-a", "support_check", 1200, 12),
        record("cli-other", "summarize", 1, 1),
        record("cli-summary-trial-b", "summarize", 6000, 600),
        record("cli-summary-trial-b", "support_check", 800, 0, status="error"),
    ]
    log.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    times = cli.call_times(["cli-summary-trial-a", "cli-summary-trial-b", "cli-none"], log)

    assert times["cli-summary-trial-a"] == (
        "summarize 4000 ms, 250 tokens out, end_turn; 2 checks, slowest 1200 ms, {'ok': 2}"
    )
    assert times["cli-summary-trial-b"] == (
        "summarize 6000 ms, 600 tokens out, end_turn; 1 checks, slowest 800 ms, {'error': 1}"
    )
    assert times["cli-none"] == "no call"


def trial_folder(tmp_path: Path) -> Path:
    """A recorded run of one invented answer of three statements."""
    folder = tmp_path / "run-x"
    folder.mkdir()
    set_path = tmp_path / "set.jsonl"
    set_path.write_text('{"qid": "q2", "question": "An invented question?"}\n', encoding="utf-8")
    (folder / "run.json").write_text(
        f'{{"scope": "mini", "set_path": "{set_path.as_posix()}"}}', encoding="utf-8"
    )
    (folder / "answers.jsonl").write_text(
        '{"qid": "q2", "decision": "answered", "sentences": ['
        + ", ".join(f'{{"text": "Invented statement {n}.", "citations": []}}' for n in range(3))
        + "]}\n",
        encoding="utf-8",
    )
    (folder / "traces.jsonl").write_text('{"qid": "q2", "group": "en"}\n', encoding="utf-8")
    return folder


def fake_trial(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """No Qdrant, no model and no call log; the settings each summary was asked with are kept."""
    from vedic.answer import summary

    asked: list[Any] = []

    async def no_works(scope: str, passage_ids: list[str]) -> dict[str, str]:
        return {}

    async def fake_summarize(*args: Any, **kwargs: Any) -> summary.Summary:
        asked.append(kwargs["settings"])
        made = summary.SummarySentence(text="An invented summary line.", rests_on=(1, 2))
        return summary.Summary(outcome="shown", sentences=(made,), written=1, ms=900)

    monkeypatch.setattr(cli, "_work_ids", no_works)
    monkeypatch.setattr(summary, "summarize", fake_summarize)
    monkeypatch.setattr(cli, "call_times", lambda tags: dict.fromkeys(tags, "no call"))
    return asked


def test_the_summary_trial_prints_ids_and_counts_and_writes_the_text_outside_the_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = trial_folder(tmp_path)
    fake_trial(monkeypatch)
    target = tmp_path / "out.md"

    result = runner.invoke(
        vedic_app, ["answer", "summary-trial", str(folder), "--qid", "q2", "--out", str(target)]
    )

    assert result.exit_code == 0, result.output
    assert "q2 (chosen, 3 statements): shown, 900 ms" in result.output
    assert "rests_on [1,2]" in result.output
    assert "Invented statement" not in result.output
    assert "An invented summary line." not in result.output
    written = target.read_text(encoding="utf-8")
    assert "- (1,2) An invented summary line." in written
    assert "3. [] Invented statement 2." in written


def test_the_summary_trial_tries_another_prompt_version_without_wiring_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.answer import summary

    folder = trial_folder(tmp_path)
    asked = fake_trial(monkeypatch)
    args = ["answer", "summary-trial", str(folder), "--qid", "q2", "--out", str(tmp_path / "o.md")]

    tried = runner.invoke(vedic_app, [*args, "--prompt", "6"])
    wired = runner.invoke(vedic_app, args)
    unknown = runner.invoke(vedic_app, [*args, "--prompt", "99"])

    assert tried.exit_code == 0 and "Prompt summarize v6," in tried.output
    assert [s.prompt for s in asked] == [("summarize", 6), summary.PROMPT]
    assert wired.exit_code == 0 and f"Prompt summarize v{summary.PROMPT[1]}," in wired.output
    assert unknown.exit_code == 2 and "no prompts/summarize/v99.md" in unknown.output


def test_the_summary_trial_refuses_more_than_nine_answers_or_an_unknown_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "run-y"
    folder.mkdir()
    (folder / "run.json").write_text('{"scope": "mini", "question_set": "none"}', encoding="utf-8")
    (folder / "answers.jsonl").write_text('{"qid": "q1", "sentences": []}\n', encoding="utf-8")
    (folder / "traces.jsonl").write_text('{"qid": "q1"}\n', encoding="utf-8")
    monkeypatch.setattr(cli, "_jsonl", lambda path: [{"qid": "q1", "question": "?"}])

    many = [arg for n in range(10) for arg in ("--qid", f"q{n}")]
    too_many = runner.invoke(vedic_app, ["answer", "summary-trial", str(folder), *many])
    unknown = runner.invoke(vedic_app, ["answer", "summary-trial", str(folder), "--qid", "q9"])

    assert too_many.exit_code == 2
    assert "at most 9" in too_many.output
    assert unknown.exit_code == 2
    assert "q9" in unknown.output
