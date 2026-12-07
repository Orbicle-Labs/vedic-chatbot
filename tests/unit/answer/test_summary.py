"""D-78, the summary of a written answer (under its statements since D-79): what code keeps,
the time limit, and the pipeline's events and record. Invented text only. No model is paid."""

from __future__ import annotations

import asyncio
import json
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import summary, writer
from vedic.answer import understand as understand_step
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.summary import (
    SummaryOut,
    SummarySentence,
    SummarySettings,
    due,
    has_quotation_mark,
    summarize,
    user_message,
)
from vedic.answer.support import Supported
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    Selection,
    Sentence,
    SentenceChecks,
    Support,
    Understanding,
)
from vedic.llm import GatewayError, Reply, Truncated
from vedic.llm.claude import build_request
from vedic.llm.gateway import Structured, Usage
from vedic.llm.prompts import load_prompt
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
TITLES = {"p1": "The Zorvexian Gloss", "p2": "Another Invented Work"}


def reply(role: str, cost: float = 0.002) -> Reply:
    return Reply(
        call_id=f"c-{role}",
        role=role,
        model="invented",
        prompt=f"{role}/v1",
        prompt_sha="x",
        text="{}",
        stop_reason="end_turn",
        usage=Usage(input_tokens=1, output_tokens=1),
        cost_usd=cost,
        cost_complete=True,
        duration_ms=1,
        attempts=1,
        mode="replay",
    )


def statement(text: str, *passage_ids: str) -> Sentence:
    citations = [
        Citation(passage_id=pid, cited_text=f"{text} (cited)", start_block=0, end_block=1)
        for pid in passage_ids
    ]
    return Sentence(text=text, citations=citations, checks=SentenceChecks(id_ok=True, span_ok=True))


STATEMENTS = [
    statement("The Zorvexian Gloss says the lamp burns all night.", "p1"),
    statement("Another Invented Work calls the lamp a sign of care.", "p2"),
    statement("The Zorvexian Gloss adds that the lamp shows the way.", "p1"),
]


def fake_model(
    monkeypatch: pytest.MonkeyPatch, written: Sequence[tuple[str, list[int]]]
) -> list[str]:
    """The summarize call returns `written`; the messages it got are kept."""
    sent: list[str] = []

    async def complete(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        sent.append(user)
        value = SummaryOut.model_validate(
            {"sentences": [{"text": t, "rests_on": r} for t, r in written]}
        )
        return Structured(value=value, reply=reply(role))

    monkeypatch.setattr(summary, "complete_structured", complete)
    return sent


def fake_support(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Sentence, dict[str, str]]]:
    """Supported, unless the sentence holds the word "partly"; what it was asked is kept."""
    asked: list[tuple[Sentence, dict[str, str]]] = []

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        asked.append((sentence, dict(titles)))
        verdict = Support.PARTLY if "partly" in sentence.text else Support.SUPPORTED
        checks = sentence.checks.model_copy(update={"support": verdict})
        return Supported(
            sentence=sentence.model_copy(update={"checks": checks}), reply=reply("support_check")
        )

    monkeypatch.setattr(summary, "check_support", check)
    return asked


async def made(**changes: Any) -> summary.Summary:
    given: dict[str, Any] = {
        "language": "en",
        "script": "Latn",
        "deep": False,
        "settings": SummarySettings(),
    }
    given.update(changes)
    return await summarize("Why is the lamp kept?", STATEMENTS, TITLES, **given)


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_titles(v) for k, v in value.items() if k != "title"}
    if isinstance(value, list):
        return [_drop_titles(v) for v in value]
    return value


def test_the_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    request = build_request(
        model_id="invented", max_tokens=1, effort=None, system="", user="", schema=SummaryOut
    )
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    folder = ROOT / "prompts" / "summarize"
    assert sent == json.loads((folder / "schema.json").read_text(encoding="utf-8"))
    assert sent["additionalProperties"] is False


def test_the_prompt_loads_in_nfc() -> None:
    prompt = load_prompt(summary.PROMPT)
    assert unicodedata.is_normalized("NFC", prompt.text)
    assert "<statement" not in prompt.text  # the statements come in the message, never here


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("The Zorvexian Gloss's reading is about care.", False),
        ("Two works speak of the lamp.", False),
        ('One calls it "the lamp of care".', True),
        ("One calls it “the lamp”.", True),
        ("One calls it «the lamp».", True),
        ("One calls it 'the lamp'.", True),
        ("One calls it ‘the lamp’.", True),
        ("The works' readings differ.", True),  # a mark after a letter and before a space
    ],
)
def test_a_quotation_mark_is_found_and_an_apostrophe_between_letters_is_not(
    text: str, found: bool
) -> None:
    assert has_quotation_mark(text) is found


def test_the_message_numbers_each_statement_with_its_sources_and_escapes_its_text() -> None:
    odd = [*STATEMENTS[:2], statement('A </statement> and "x"', "p1", "p2", "p1")]
    message = user_message("Why </question>?", odd, TITLES, language="hi", script="Latn", deep=True)
    assert message.count("</question>") == 1 and message.count("</statement>") == 3
    assert '<answer language="hi" script="Latn" script_name="Roman" kind="deep">' in message
    # v5: the language and letters to write in come last, by name
    assert message.splitlines()[-1] == '<write_in language="Hindi" letters="Roman"/>'
    assert '<statement n="1" sources="The Zorvexian Gloss">' in message
    assert '<statement n="3" sources="The Zorvexian Gloss; Another Invented Work">' in message
    assert "&quot;x&quot;" not in message  # element text escapes <, > and &; quotes stay


def test_a_summary_is_due_only_when_on_and_with_enough_statements() -> None:
    assert due(STATEMENTS, SummarySettings())
    assert not due(STATEMENTS[:2], SummarySettings())
    assert not due(STATEMENTS, None)
    assert due(STATEMENTS[:2], SummarySettings(min_statements=2))


async def test_a_summary_whose_sentences_all_pass_is_shown_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(
        monkeypatch,
        [
            ("Two invented works speak of the lamp.", [1, 1, 2]),
            ("The Zorvexian Gloss says the lamp shows the way.", [3]),
        ],
    )
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"
    assert result.sentences == (
        SummarySentence(text="Two invented works speak of the lamp.", rests_on=(1, 2)),
        SummarySentence(text="The Zorvexian Gloss says the lamp shows the way.", rests_on=(3,)),
    )
    assert (result.written, result.dropped) == (2, {})
    assert len(asked) == 2
    assert len(result.replies) == 3  # the summary call and two checks
    assert result.ended == ()


async def test_when_code_alone_leaves_fewer_than_two_no_check_is_paid_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(
        monkeypatch,
        [
            ("Two invented works speak of the lamp.", [1, 1, 2]),
            ("A fourth statement is named.", [4]),
            ('One calls it "care".', [2]),
            ("दीपक की बात दो ग्रंथ करते हैं।", [1]),
            ("It names no statement.", []),
            ("It names a statement before the first.", [0]),
            ("This one is said.", [3]),  # the seventh: past MAX_SENTENCES, never read
        ],
    )
    asked = fake_support(monkeypatch)
    result = await made()
    assert (result.outcome, result.sentences, result.written) == ("incomplete", (), 7)
    assert result.dropped == {"positions": 3, "quote": 1, "script": 1, "length": 1}
    assert asked == []  # one sentence left cannot make a summary: no check is paid for
    assert len(result.replies) == 1


async def test_with_only_one_sentence_passing_no_summary_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(
        monkeypatch,
        [
            ("Two invented works speak of the lamp.", [1, 2]),
            ("This one is partly said.", [3]),
        ],
    )
    asked = fake_support(monkeypatch)
    result = await made()
    assert (result.outcome, result.sentences, result.written) == ("incomplete", (), 2)
    assert result.dropped == {"support": 1}
    assert len(asked) == 2


async def test_the_support_check_reads_the_statements_a_sentence_rests_on_under_their_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(
        monkeypatch,
        [
            ("Two invented works speak of the lamp.", [2, 1]),
            ("The Zorvexian Gloss says the lamp shows the way.", [3]),
        ],
    )
    asked = fake_support(monkeypatch)
    await made()
    (sentence, titles), _ = asked
    assert [c.cited_text for c in sentence.citations] == [STATEMENTS[1].text, STATEMENTS[0].text]
    assert titles == {"statement-2": "Another Invented Work", "statement-1": "The Zorvexian Gloss"}


async def test_a_reply_of_three_with_one_code_failure_shows_the_other_two(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(
        monkeypatch,
        [
            ("The Zorvexian Gloss says the lamp burns all night.", [1]),
            ('Another Invented Work calls it "care".', [2]),
            ("The Zorvexian Gloss says the lamp shows the way.", [3]),
        ],
    )
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"
    assert [s.rests_on for s in result.sentences] == [(1,), (3,)]
    assert (result.written, result.dropped) == (3, {"quote": 1})
    assert len(asked) == 2  # the one code left out is not checked


FOUR_GOOD = [
    ("The Zorvexian Gloss says the lamp burns all night.", [1]),
    ("Another Invented Work calls the lamp a sign of care.", [2]),
    ("The Zorvexian Gloss says the lamp shows the way.", [3]),
    ("Both invented works speak of the lamp.", [1, 2]),
]


async def test_a_reply_of_four_with_one_support_failure_shows_the_other_three_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = [FOUR_GOOD[0], ("Another Invented Work is partly said.", [2]), *FOUR_GOOD[2:]]
    fake_model(monkeypatch, written)
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"
    assert [s.text for s in result.sentences] == [FOUR_GOOD[0][0], FOUR_GOOD[2][0], FOUR_GOOD[3][0]]
    assert [s.rests_on for s in result.sentences] == [(1,), (3,), (1, 2)]
    assert (result.written, result.dropped) == (4, {"support": 1})
    assert len(asked) == 4


async def test_a_reply_of_four_with_one_code_failure_checks_the_rest_and_shows_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = [*FOUR_GOOD[:3], ('Both invented works speak of "the lamp".', [1, 2])]
    fake_model(monkeypatch, written)
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"
    assert [s.text for s in result.sentences] == [text for text, _ in FOUR_GOOD[:3]]
    assert (result.written, result.dropped) == (4, {"quote": 1})
    assert len(asked) == 3  # the left-out sentence is not checked; the others are


async def test_two_failures_in_a_reply_of_four_leave_two_and_they_are_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = [
        FOUR_GOOD[0],
        ('Another Invented Work calls it "care".', [2]),
        ("The Zorvexian Gloss is partly said.", [3]),
        FOUR_GOOD[3],
    ]
    fake_model(monkeypatch, written)
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"
    assert [s.text for s in result.sentences] == [FOUR_GOOD[0][0], FOUR_GOOD[3][0]]
    assert (result.written, result.dropped) == (4, {"quote": 1, "support": 1})
    assert len(asked) == 3


async def test_three_failures_in_a_reply_of_four_leave_one_and_no_summary_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = [
        FOUR_GOOD[0],
        ('Another Invented Work calls it "care".', [2]),
        ("The Zorvexian Gloss is partly said.", [3]),
        ("Both invented works are partly said.", [1, 2]),
    ]
    fake_model(monkeypatch, written)
    asked = fake_support(monkeypatch)
    result = await made()
    assert (result.outcome, result.sentences, result.written) == ("incomplete", (), 4)
    assert result.dropped == {"quote": 1, "support": 2}
    assert len(asked) == 3


@pytest.mark.parametrize(
    ("first", "dropped", "checks"),
    [
        (("The Zorvexian Gloss is partly said.", [1]), {"support": 1}, 4),
        (('The Zorvexian Gloss calls it "the lamp".', [1]), {"quote": 1}, 3),
    ],
)
async def test_a_first_sentence_that_fails_is_left_out_like_any_other(
    monkeypatch: pytest.MonkeyPatch,
    first: tuple[str, list[int]],
    dropped: dict[str, int],
    checks: int,
) -> None:
    fake_model(monkeypatch, [first, *FOUR_GOOD[1:]])
    asked = fake_support(monkeypatch)
    result = await made()
    assert result.outcome == "shown"  # D-79: the summary closes the answer, no lead sentence
    assert [s.text for s in result.sentences] == [text for text, _ in FOUR_GOOD[1:]]
    assert (result.written, result.dropped) == (4, dropped)
    assert len(asked) == checks  # a sentence code rules out pays for no check


async def test_a_support_check_that_is_cut_off_counts_as_failed_and_its_call_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D's point on landing 89: a check that gives no verdict never lets a sentence through."""
    cut = Truncated("no verdict", call_id="c-cut", cost_usd=0.001)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        if "cut short" in sentence.text:
            unchecked = sentence.checks.model_copy(update={"support": Support.NOT_CHECKED})
            return Supported(sentence=sentence.model_copy(update={"checks": unchecked}), ended=cut)
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(
            sentence=sentence.model_copy(update={"checks": checks}), reply=reply("support_check")
        )

    monkeypatch.setattr(summary, "check_support", check)
    fake_model(monkeypatch, [FOUR_GOOD[0], ("Its check is cut short here.", [2]), FOUR_GOOD[2]])
    result = await made()
    assert result.outcome == "shown"
    assert [s.rests_on for s in result.sentences] == [(1,), (3,)]
    assert (result.written, result.dropped) == (3, {"support": 1})
    assert result.ended == (cut,)  # paid for, so the record counts it


def test_v8_changes_only_v7_s_opening_line_and_the_reason_in_its_first_sentence_rule() -> None:
    """D-79: the summary closes the answer, and a lost first sentence no longer hides it."""
    folder = ROOT / "prompts" / "summarize"
    v7 = (folder / "v7.md").read_text(encoding="utf-8").splitlines()
    v8 = (folder / "v8.md").read_text(encoding="utf-8").splitlines()
    changed = [n for n, (old, new) in enumerate(zip(v7, v8, strict=True)) if old != new]
    assert changed == [0, 7]
    assert "on top" in v7[0] and "on top" not in v8[0] and "closes an answer" in v8[0]
    reason = ", because a summary whose first sentence does not hold is not shown:"
    assert v8[7] == v7[7].replace(reason, ":") != v7[7]


@pytest.mark.parametrize(("deep", "outcome"), [(True, "shown"), (False, "late")])
async def test_a_deep_answer_has_its_own_longer_time_limit(
    monkeypatch: pytest.MonkeyPatch, deep: bool, outcome: str
) -> None:
    written = FOUR_GOOD[:2]
    value = SummaryOut.model_validate(
        {"sentences": [{"text": t, "rests_on": r} for t, r in written]}
    )

    async def slow(role: str, *args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.1)
        return Structured(value=value, reply=reply(role))

    monkeypatch.setattr(summary, "complete_structured", slow)
    fake_support(monkeypatch)
    settings = SummarySettings(time_limit_s=0.02, deep_time_limit_s=2.0)
    result = await made(deep=deep, settings=settings)
    assert result.outcome == outcome


async def test_a_summary_past_its_time_limit_is_late_and_shows_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(1)

    monkeypatch.setattr(summary, "complete_structured", slow)
    result = await made(settings=SummarySettings(time_limit_s=0.02))
    assert (result.outcome, result.sentences) == ("late", ())


async def test_with_no_time_left_in_the_request_no_call_is_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = fake_model(monkeypatch, [("Two invented works speak of the lamp.", [1])])
    result = await made(time_left_s=0.0)
    assert result.outcome == "late" and sent == []


async def test_a_failed_summary_call_shows_nothing_and_a_cut_off_one_is_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fails(*args: Any, **kwargs: Any) -> Any:
        raise GatewayError("invented failure")

    monkeypatch.setattr(summary, "complete_structured", fails)
    assert (await made()).outcome == "failed"

    cut = Truncated("no answer", call_id="c-sum", cost_usd=0.003)

    async def cut_off(*args: Any, **kwargs: Any) -> Any:
        raise cut

    monkeypatch.setattr(summary, "complete_structured", cut_off)
    result = await made()
    assert (result.outcome, result.ended) == ("failed", (cut,))


async def test_a_reply_with_no_sentence_is_an_empty_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(monkeypatch, [])
    asked = fake_support(monkeypatch)
    result = await made()
    assert (result.outcome, result.sentences, result.written) == ("empty", (), 0)
    assert asked == []


# ---------------------------------------------------------------- in the pipeline

QUESTION = "Why is the lamp kept burning?"
P1 = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="work_a",
    lang="en",
    text="The lamp burns all night. It shows the way.",
)
P2 = Passage(
    passage_id="p2",
    record_id="r2",
    mantra_id="rig/1/1/2",
    work_id="work_b",
    lang="en",
    text="The lamp is a sign of care. It is never left out.",
)
WORKS = {
    "work_a": WorkNames(work_id="work_a", title="The Zorvexian Gloss"),
    "work_b": WorkNames(work_id="work_b", title="Another Invented Work"),
}
SELECTED = [P1, P2]
THREE: list[CannedSegment] = [
    ("One commentator says ", []),
    ("the lamp burns all night", [("p1", 0, 1)]),
    (". Another calls it ", []),
    ("a sign of care", [("p2", 0, 1)]),
    (". The care ", []),
    ("is never left out", [("p2", 1, 2)]),
    (".", []),
]


class FakeRetriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in SELECTED]


class FakeSelector:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        return Selection(passage_ids=["p1", "p2"], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {work_id: WORKS[work_id] for work_id in ids if work_id in WORKS}


def services(settings: SummarySettings | None) -> Services:
    return Services(
        retriever=FakeRetriever(),
        selector=FakeSelector(),
        works=works,
        find_references=understand_step.no_references,
        unchecked_sentence="show",  # no support check is recorded for the statements
        summary=settings,
    )


def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, segments: list[CannedSegment]) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    understood = UnderstandOut(
        route="specific",
        user_language="en",
        standalone_question=QUESTION,
        devanagari="दीपक",
        english=QUESTION,
        sanskrit_terms=[],
        commentators=[],
        word_asked=None,
        clarify_question=None,
        clarify_options=[],
    )
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood.model_dump_json(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
        segments=segments,
    )


async def run(svc: Services) -> list[Event]:
    return [event async for event in answer_question(QUESTION, request_id="req1", services=svc)]


async def test_with_the_switch_on_a_written_answer_gets_its_summary_just_before_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, THREE)
    sent = fake_model(
        monkeypatch,
        [
            ("Two invented works speak of the lamp.", [1, 2]),
            ("Another Invented Work says the care is never left out.", [3]),
        ],
    )
    fake_support(monkeypatch)
    events = await run(services(SummarySettings()))
    kinds = [e.kind for e in events]
    assert kinds.count("sentence") == 3
    assert kinds[-5:] == ["references", "stage", "stage", "summary", "done"]
    stages = [(e.stage.stage, e.stage.status, e.stage.count) for e in events[-4:-2] if e.stage]
    assert stages == [("summary", "start", None), ("summary", "done", 2)]
    assert events[-2].summary == (
        SummarySentence(text="Two invented works speak of the lamp.", rests_on=(1, 2)),
        SummarySentence(
            text="Another Invented Work says the care is never left out.", rests_on=(3,)
        ),
    )
    assert "The Zorvexian Gloss" in sent[0] and "Another Invented Work" in sent[0]
    done = events[-1]
    assert done.decision is Decision.ANSWERED and done.answer is not None
    assert len(done.answer.sentences) == 3  # the statements stay as they are
    record = done.record
    assert record is not None
    assert record.summary == events[-2].summary
    assert (record.summary_outcome, record.summary_written, record.summary_dropped) == (
        "shown",
        2,
        {},
    )
    assert record.summary_ms is not None and "summary" in record.stage_ms
    assert {"c-summarize", "c-support_check"} <= set(record.call_ids)
    assert record.cost_usd >= 0.004  # the summary's call and its check are counted


async def test_with_the_switch_off_the_answer_is_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, THREE)
    sent = fake_model(monkeypatch, [("Two invented works speak of the lamp.", [1, 2])])
    events = await run(services(None))
    assert "summary" not in [e.kind for e in events]
    assert sent == []
    record = events[-1].record
    assert record is not None and record.summary_outcome is None and record.summary == ()


async def test_an_answer_with_fewer_statements_than_the_minimum_gets_no_summary_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, [*THREE[:4], (".", [])])
    sent = fake_model(monkeypatch, [("Two invented works speak of the lamp.", [1, 2])])
    events = await run(services(SummarySettings()))
    done = events[-1]
    assert done.answer is not None and len(done.answer.sentences) == 2
    assert sent == [] and "summary" not in [e.kind for e in events]
    assert done.record is not None and done.record.summary_outcome is None


async def test_a_summary_that_fails_leaves_the_answer_as_it_would_be_without_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, THREE)

    async def fails(*args: Any, **kwargs: Any) -> Any:
        raise GatewayError("invented failure")

    monkeypatch.setattr(summary, "complete_structured", fails)
    events = await run(services(SummarySettings()))
    done = events[-1]
    assert done.kind == "done" and done.decision is Decision.ANSWERED
    assert done.answer is not None and len(done.answer.sentences) == 3
    assert "summary" not in [e.kind for e in events]
    assert done.record is not None and done.record.summary_outcome == "failed"
