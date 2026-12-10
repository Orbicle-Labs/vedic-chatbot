"""The answer pipeline, end to end on fakes: a fake retriever and selector, replayed model
calls, invented passages and works. No model is paid."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.pipeline import Event, GapRule, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.understand import References, UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Decision,
    Passage,
    Route,
    Selection,
    Understanding,
)
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

QUESTION = "Why is the lamp kept burning?"
P1 = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="work_a",
    lang="hi",
    text="दीपक सदा जलता है। वह मार्ग दिखाता है।",
)
P2 = Passage(
    passage_id="p2",
    record_id="r2",
    mantra_id="rig/1/1/2",
    work_id="work_b",
    lang="en",
    text="The lamp is a sign of care. It is never left out.",
)
P3 = Passage(
    passage_id="p3",
    record_id="r3",
    mantra_id="rig/1/1/3",
    work_id="work_b",
    lang="en",
    text="An invented passage that is not selected.",
)
WORKS = {
    "work_a": WorkNames(work_id="work_a", title="An Invented Commentary", author="A. Writer"),
    "work_b": WorkNames(work_id="work_b", title="Another Invented Work"),
}
SELECTED = [P1, P2]


class FakeRetriever:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls = 0
        self.error = error

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return [Candidate(passage=p, fused_score=1.0 / (i + 1)) for i, p in enumerate([P1, P2, P3])]


class FakeSelector:
    def __init__(self, selection: Selection) -> None:
        self.selection = selection

    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        return self.selection


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {work_id: WORKS[work_id] for work_id in ids if work_id in WORKS}


def model_out(**changes: Any) -> str:
    fields: dict[str, Any] = {
        "route": "specific",
        "user_language": "en",
        "standalone_question": QUESTION,
        "devanagari": "दीपक को सदा क्यों जलाया जाता है?",
        "english": QUESTION,
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    fields.update(changes)
    return UnderstandOut(**fields).model_dump_json()


def services(
    *,
    can_answer: bool = True,
    retriever: FakeRetriever | None = None,
    find: Any = understand_step.no_references,
) -> Services:
    selection = Selection(passage_ids=["p1", "p2", "p9"], can_answer=can_answer)  # p9: not in pool
    return Services(
        retriever=retriever or FakeRetriever(),
        selector=FakeSelector(selection),
        works=works,
        find_references=find,
        # These replays record no support check, so every sentence is not checked: they test
        # other rules under D-57's "show", not the lead's default "withhold" (2 Dec).
        unchecked_sentence="show",
    )


def kept_out_again(recordings: Path, user: str, understood: str | None) -> None:
    """D-81: a first reading that says out_of_scope is read again by `AGAIN_OUT`. Here the
    second reading keeps it out too, so the first stands, as in the tests written before."""
    if understood is None or understand_step.AGAIN_OUT is None:
        return
    if str(UnderstandOut.model_validate_json(understood).route) != "out_of_scope":
        return
    register_reply(
        recordings,
        role=understand_step.ROLE,
        prompt=understand_step.AGAIN_OUT,
        user=user,
        text=understood,
        schema=UnderstandOut,
    )


def replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    understood: str | None = None,
    segments: list[CannedSegment] | None = None,
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood or model_out(),
        schema=UnderstandOut,
    )
    kept_out_again(env.recordings, understand_step.user_message(QUESTION), understood)
    if segments is not None:
        register_reply(
            env.recordings,
            role=writer.ROLE,
            prompt=writer.PROMPT,
            user=writer.user_message(QUESTION, "en", "Latn"),
            documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
            segments=segments,
        )


async def run(question: str, svc: Services) -> list[Event]:
    return [event async for event in answer_question(question, request_id="req1", services=svc)]


GOOD = [
    ("One commentator says ", []),
    ("the lamp always burns", [("p1", 0, 1)]),
    (". Another calls it ", []),
    ("a sign of care", [("p2", 0, 1)]),
    (".", []),
]


async def test_a_question_runs_end_to_end_into_checked_sentences_and_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, segments=GOOD)
    events = await run(QUESTION, services())
    kinds = [e.kind for e in events]
    assert kinds == ["stage"] * 7 + ["sentence", "sentence", "stage", "references", "done"]
    stages = [(e.stage.stage, e.stage.status) for e in events if e.stage is not None]
    assert stages[:2] == [("understand", "start"), ("understand", "done")]
    references = events[-2]
    assert [r.display for r in references.references] == [
        "Rigveda 1.1.1 · An Invented Commentary, A. Writer",
        "Rigveda 1.1.2 · Another Invented Work",
    ]
    assert references.reference_numbers == {"p1": 1, "p2": 2}
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.fixed_text is None
    assert done.answer is not None and len(done.answer.sentences) == 2
    record = done.record
    assert record is not None
    assert record.selected_ids == ("p1", "p2")  # p9 was not in the pool
    assert record.standalone_question == QUESTION  # for D's approved answers (D2.5)
    assert len(record.call_ids) == 2
    assert (record.sentences_written, record.sentences_shown) == (2, 2)
    assert set(record.stage_ms) == {"understand", "search", "select", "write"}
    # C3.5: each stage's done event counts what it produced, for the page's line.
    counts = {e.stage.stage: e.stage.count for e in events if e.stage and e.stage.status == "done"}
    assert counts == {"understand": None, "search": 3, "select": 2, "write": 2}  # p9: not kept


async def test_a_sentence_without_a_source_is_never_shown_and_too_many_make_it_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    segments: list[CannedSegment] = [
        ("The lamp always burns.", [("p1", 0, 1)]),
        (" This remark has no source.", []),
        (" Nor does this one.", []),
    ]
    replay(tmp_path, monkeypatch, segments=segments)
    events = await run(QUESTION, services())
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["The lamp always burns."]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.fixed_text == fixed_reply("partial", "en", "Latn")
    # Partial because two of three sentences were dropped, not because the writer said so.
    assert done.record is not None and done.record.gap_reported is False


async def test_nothing_the_passages_support_means_not_found_with_the_selected_mantras_related(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, segments=[("NOT_IN_PASSAGES", [])])
    events = await run(QUESTION, services())
    assert [e.kind for e in events if e.kind != "stage"] == ["references", "done"]
    assert [r.display for r in events[-2].related] == ["Rigveda 1.1.1", "Rigveda 1.1.2"]
    assert events[-2].references == ()
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.fixed_text == fixed_reply("not_found_related", "en", "Latn")
    assert done.answer is not None
    assert done.answer.related_mantra_ids == ["rig/1/1/1", "rig/1/1/2"]


async def test_out_of_scope_gets_the_fixed_reply_without_a_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, understood=model_out(route="out_of_scope"))
    retriever = FakeRetriever()
    events = await run(QUESTION, services(retriever=retriever))
    assert retriever.calls == 0
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].fixed_text == fixed_reply("out_of_scope", "en", "Latn")


async def test_contact_details_are_kept_as_typed_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-71: the lead reversed D-67 on 4 Dec. The model call is registered only for the words as
    # typed, so a question that was redacted would find no recording and end in an error.
    typed = "Mail test.user@example.com or call 98765 43210: why is the lamp kept burning?"
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(typed),
        text=model_out(route="out_of_scope", standalone_question=typed),
        schema=UnderstandOut,
    )
    kept_out_again(
        env.recordings,
        understand_step.user_message(typed),
        model_out(route="out_of_scope", standalone_question=typed),
    )
    svc = services()
    assert svc.redact_contacts is False
    events = [event async for event in answer_question(typed, request_id="req1", services=svc)]
    done = events[-1]
    assert done.kind == "done" and done.decision is Decision.DECLINED
    assert done.record is not None and done.record.question == typed


async def test_with_the_setting_on_contact_details_are_redacted_before_anything_reads_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-67, when the setting is on again: the model call is registered only for the redacted
    # words, so a question that reached it unredacted would find no recording and end in an
    # error.
    typed = "Mail test.user@example.com or call 98765 43210: why is the lamp kept burning?"
    redacted = "Mail [e-mail] or call [phone]: why is the lamp kept burning?"
    earlier = [understand_step.Turn(question="My phone is +91 98765 43210", answer="Noted.")]
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(
            redacted, [understand_step.Turn(question="My phone is [phone]", answer="Noted.")]
        ),
        text=model_out(route="out_of_scope", standalone_question=redacted),
        schema=UnderstandOut,
    )
    kept_out_again(
        env.recordings,
        understand_step.user_message(
            redacted, [understand_step.Turn(question="My phone is [phone]", answer="Noted.")]
        ),
        model_out(route="out_of_scope", standalone_question=redacted),
    )
    events = [
        event
        async for event in answer_question(
            typed,
            request_id="req1",
            services=dataclasses.replace(services(), redact_contacts=True),
            earlier=earlier,
        )
    ]
    done = events[-1]
    assert done.kind == "done" and done.decision is Decision.DECLINED
    assert done.record is not None and done.record.question == redacted


async def test_a_measured_answer_run_may_send_a_newer_understand_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #222: only a v4 reply is registered, so the run ends in a decline only if the answer
    # path sent v4. The service's default stays the wired prompt.
    assert services().understand_prompt == understand_step.PROMPT != ("understand", 4)
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=("understand", 4),
        user=understand_step.user_message(QUESTION),
        text=model_out(route="out_of_scope"),
        schema=UnderstandOut,
    )
    measured = dataclasses.replace(services(), understand_prompt=("understand", 4))
    events = await run(QUESTION, measured)
    assert events[-1].kind == "done" and events[-1].decision is Decision.DECLINED
    failed = await run(QUESTION, services())  # the default sends v2, which has no reply here
    assert failed[-1].kind == "error"


@pytest.mark.parametrize("refused", [False, True])
async def test_a_second_reading_of_a_clarify_is_in_the_record(
    refused: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-79: a measured run with understand v14 reads v2 first, then v14 on a clarify. Here v14
    # does not search, so the first reading's question stands, and its call is in the record.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    asked = model_out(route="clarify", clarify_question="Which one?", clarify_options=["a", "b"])
    for prompt, text, stop in (
        (understand_step.PROMPT, asked, "end_turn"),
        (("understand", 14), "" if refused else model_out(route="out_of_scope"), "end_turn"),
    ):
        register_reply(
            env.recordings,
            role=understand_step.ROLE,
            prompt=prompt,
            user=understand_step.user_message(QUESTION),
            text=text,
            schema=UnderstandOut,
            stop_reason="refusal" if refused and text == "" else stop,
        )
    measured = dataclasses.replace(services(), understand_prompt=("understand", 14))
    events = await run(QUESTION, measured)
    done = events[-1]
    assert done.decision is Decision.CLARIFY and done.record is not None
    assert len(done.record.call_ids) == 2  # a refused call was paid for, so it is listed too
    assert done.record.calls_ended == ({"understand.Refused": 1} if refused else {})


async def test_an_unclear_question_gets_one_short_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    understood = model_out(
        route="clarify", clarify_question="Which one?", clarify_options=["a", "b"]
    )
    replay(tmp_path, monkeypatch, understood=understood)
    assert understand_step.AGAIN is not None  # D-79: the second reading asks back too
    register_reply(
        Path(tmp_path) / "recordings",
        role=understand_step.ROLE,
        prompt=understand_step.AGAIN,
        user=understand_step.user_message(QUESTION),
        text=understood,
        schema=UnderstandOut,
    )
    events = await run(QUESTION, services())
    assert [e.kind for e in events if e.kind != "stage"] == ["clarify", "done"]
    assert events[-1].decision is Decision.CLARIFY
    assert events[-1].answer is not None and events[-1].answer.clarify is not None


async def test_when_the_selector_says_the_pool_cannot_answer_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)  # no writer reply registered: a write would fail
    events = await run(QUESTION, services(can_answer=False))
    assert events[-1].kind == "done"
    assert events[-1].decision is Decision.DECLINED
    # D-54: the mantras search found are offered as related, best first.
    related = [r.mantra_id for r in events[-2].related]
    assert related == ["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"]


async def test_with_selector_doubt_write_the_kept_passages_are_written_into_a_partial_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # C4.2: the selector kept passages it labelled as answering but said they do not answer
    # all of the question (D's attr-check-dense: q1024, q1037). The writer and the checks
    # decide, and the answer is partial at most.
    replay(tmp_path, monkeypatch, segments=GOOD)
    svc = dataclasses.replace(services(can_answer=False), selector_doubt="write")
    events = await run(QUESTION, svc)
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert len([e for e in events if e.sentence is not None]) == 2
    assert done.record is not None and done.record.gap_reported


async def test_with_selector_doubt_write_a_selector_that_kept_nothing_still_declines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)  # no writer reply registered: a write would fail
    svc = dataclasses.replace(services(), selector_doubt="write")
    svc = dataclasses.replace(
        svc, selector=FakeSelector(Selection(passage_ids=["p9"], can_answer=False))
    )  # p9 is not in the pool
    events = await run(QUESTION, svc)
    assert events[-1].decision is Decision.DECLINED


async def test_a_named_mantra_that_does_not_exist_is_not_found_without_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: any call would fail
    question = "Rigveda 9.99.9"
    retriever = FakeRetriever()

    def find(text: str) -> References:
        return References(spans=((0, len(text)),))

    events = await run(question, services(retriever=retriever, find=find))
    assert retriever.calls == 0
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].record is not None and events[-1].record.call_ids == ()


async def test_a_failure_ends_the_stream_with_a_safe_reply_and_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)
    events = await run(QUESTION, services(retriever=FakeRetriever(RuntimeError("index down"))))
    last = events[-1]
    assert last.kind == "error"
    assert last.fixed_text == fixed_reply("error", "en", "Latn")
    assert last.record is not None
    assert last.record.error == "RuntimeError"
    assert "index down" not in last.model_dump_json()  # the error's text never travels


async def test_a_sentence_the_support_check_rejects_is_never_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.answer import pipeline
    from vedic.answer.support import Supported
    from vedic.contracts.models import Support

    async def judge(sentence: Any, titles: Any, **_: Any) -> Supported:
        verdict = Support.NOT_SUPPORTED if "sign" in sentence.text else Support.SUPPORTED
        checks = sentence.checks.model_copy(update={"support": verdict})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}))

    monkeypatch.setattr(pipeline, "check_support", judge)
    replay(tmp_path, monkeypatch, segments=GOOD)
    events = await run(QUESTION, services())
    shown = [e.sentence for e in events if e.sentence is not None]
    assert [s.text for s in shown] == ["One commentator says the lamp always burns."]
    assert shown[0].checks.support is Support.SUPPORTED
    done = events[-1]
    assert done.decision is Decision.ANSWERED  # 1 of 2 dropped is not more than half
    assert done.record is not None and done.record.sentences_written == 2
    assert done.record.support == {"supported": 1, "not_supported": 1}
    references = next(e for e in events if e.kind == "references")
    assert [r.mantra_id for r in references.references] == ["rig/1/1/1"]


async def test_each_sentence_a_check_drops_goes_to_on_drop_with_the_check_s_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # C4.2: `vedic answer --show-dropped` reads what the checks drop. The service sets nothing.
    import dataclasses

    from vedic.answer import pipeline
    from vedic.answer.support import Supported
    from vedic.contracts.models import Sentence, Support

    async def judge(sentence: Any, titles: Any, **_: Any) -> Supported:
        verdict = Support.PARTLY if "sign" in sentence.text else Support.SUPPORTED
        checks = sentence.checks.model_copy(update={"support": verdict})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}))

    monkeypatch.setattr(pipeline, "check_support", judge)
    replay(tmp_path, monkeypatch, segments=GOOD)
    assert services().on_drop is None
    dropped: list[tuple[Sentence, str]] = []
    svc = dataclasses.replace(services(), on_drop=lambda s, why: dropped.append((s, why)))
    events = await run(QUESTION, svc)
    assert len([e for e in events if e.sentence is not None]) == 1
    assert [(s.text, why, s.checks.support) for s, why in dropped] == [
        ("Another calls it a sign of care.", "support", Support.PARTLY)
    ]


@pytest.mark.parametrize(
    ("chosen", "sent"),
    [(None, writer.PROMPT), (("write_normal", 2), ("write_normal", 2))],
)
async def test_the_writer_gets_the_service_s_write_prompt_or_else_the_settings_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    chosen: tuple[str, int] | None,
    sent: tuple[str, int],
) -> None:
    # C4.2: a measured run may send a writer version before it is wired; None changes nothing.
    from vedic.answer import pipeline

    replay(tmp_path, monkeypatch, segments=GOOD)
    prompts: list[tuple[str, int]] = []

    async def write(*args: Any, **kwargs: Any) -> Any:
        prompts.append(kwargs["prompt"])
        yield writer.WriterEvent(kind="done")

    monkeypatch.setattr(pipeline, "write", write)
    assert services().write_prompt is None
    await run(QUESTION, dataclasses.replace(services(), write_prompt=chosen))
    assert prompts == [sent]


# C2.5: a named mantra is read from the library, and coverage is answered by code.


class FakeLibrary:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [p for p in (P1, P2, P3) if p.mantra_id in mantra_ids or not mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return [WORKS["work_a"], WORKS["work_b"]] if mantra_id == "rig/1/1/1" else []


def names_mantras(*mantra_ids: str) -> Any:
    def find(text: str) -> References:
        start = text.find("Rigveda")
        span = ((start, start + 13),) if start >= 0 else ()
        return References(mantra_ids=mantra_ids, spans=span)

    return find


async def test_a_named_mantra_is_answered_from_its_own_commentaries_without_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Why is the lamp kept burning in Rigveda 1.1.1?"
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(question),
        text=model_out(standalone_question=question),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(question, "en", "Latn"),
        documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
        segments=GOOD,
    )
    retriever = FakeRetriever()
    svc = Services(
        retriever=retriever,
        selector=FakeSelector(Selection(passage_ids=["p1", "p2"], can_answer=True)),
        works=works,
        find_references=names_mantras("rig/1/1/1", "rig/1/1/2"),
        library=FakeLibrary(),
        # These replays record no support check, so every sentence is not checked: they test
        # other rules under D-57's "show", not the lead's default "withhold" (2 Dec).
        unchecked_sentence="show",
    )
    events = await run(question, svc)
    assert retriever.calls == 0
    assert events[-1].decision is Decision.ANSWERED
    assert events[-1].record is not None
    assert events[-1].record.route is Route.REFERENCE
    assert events[-1].record.candidate_ids == ("p1", "p2")


async def test_coverage_is_answered_by_code_from_the_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Which works comment on Rigveda 1.1.1?"
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(question),
        text=model_out(route="coverage", standalone_question=question),
        schema=UnderstandOut,
    )
    retriever = FakeRetriever()
    svc = Services(
        retriever=retriever,
        selector=FakeSelector(Selection(passage_ids=[], can_answer=False)),
        works=works,
        find_references=names_mantras("rig/1/1/1"),
        library=FakeLibrary(),
    )
    events = await run(question, svc)
    assert retriever.calls == 0
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.fixed_text == (
        "These works in the library comment on Rigveda 1.1.1: "
        "An Invented Commentary, A. Writer; Another Invented Work."
    )
    assert done.record is not None and done.record.call_ids != ()  # only the understand call


def test_coverage_with_no_work_says_so_in_the_reply_language() -> None:
    from vedic.answer.paths import coverage_text

    text = coverage_text(FakeLibrary(), "rig/1/1/9", language="hi", script="Deva")
    assert text == "पुस्तकालय के किसी ग्रन्थ में ऋग्वेद 1.1.9 पर टीका नहीं है।"


async def test_small_talk_gets_its_fixed_reply_with_no_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: any call would fail
    retriever = FakeRetriever()
    events = await run("Namaste!", services(retriever=retriever))
    assert retriever.calls == 0
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].fixed_text == fixed_reply("greeting", "hi", "Latn")
    assert events[-1].record is not None and events[-1].record.call_ids == ()


async def test_an_approved_answer_is_served_with_its_mark_and_no_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from vedic.answer import approved as approved_step
    from vedic.contracts.models import Citation, Sentence
    from vedic.llm.testing import register_vectors

    stored = approved_step.ApprovedAnswer(
        approved_answer_id="aa1",
        question="Why is the lamp always kept lit?",
        language="en",
        sentences=(
            Sentence(
                text="The commentator says the lamp always burns.",
                citations=[Citation(passage_id="p1", cited_text="x", start_block=0, end_block=1)],
            ),
        ),
    )

    class Store:
        async def nearest(self, vector: Sequence[float], k: int) -> list[Any]:
            return [(stored, 0.95)]

    replay(tmp_path, monkeypatch)
    recordings = tmp_path / "recordings"
    register_vectors(
        recordings,
        texts=[approved_step.question_text(QUESTION)],
        dim=approved_step.EMBED_DIM,
        vectors=[[0.01] * approved_step.EMBED_DIM],
    )
    register_reply(
        recordings,
        role=approved_step.ROLE,
        prompt=approved_step.PROMPT,
        user=approved_step.user_message(QUESTION, stored.question),
        text=json.dumps({"verdict": "same"}),
        schema=approved_step.MatchOut,
    )
    retriever = FakeRetriever()
    svc = Services(
        retriever=retriever,
        selector=FakeSelector(Selection(passage_ids=[], can_answer=False)),
        works=works,
        approved=Store(),
    )
    events = await run(QUESTION, svc)
    assert retriever.calls == 0
    done = events[-1]
    assert done.decision is Decision.APPROVED
    assert done.answer is not None and done.answer.approved_answer_id == "aa1"
    assert [e.sentence.text for e in events if e.sentence is not None] == [stored.sentences[0].text]
    assert done.record is not None and len(done.record.call_ids) == 2  # understand and the match


async def test_a_cut_off_writer_keeps_its_checked_sentences_and_its_cost_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=model_out(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
        segments=[("The lamp always burns.", [("p1", 0, 1)]), (" And then the", [])],
        stop_reason="max_tokens",
        input_tokens=1000,
        output_tokens=1200,
    )
    events = await run(QUESTION, services())
    assert [e.sentence.text for e in events if e.sentence is not None] == ["The lamp always burns."]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None
    assert len(done.record.call_ids) == 2  # understand, and the cut-off writer
    assert done.record.cost_usd > 0
    assert done.record.gap_reported is True  # partial because the writer was cut off
    assert done.record.calls_ended == {"write.Truncated": 1}


async def test_a_writer_cut_off_before_its_first_sentence_is_a_decline_the_record_tells_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # C on #201: the visitor gets the not-found reply, as nothing passed the checks, but the
    # record names the cut-off, so a run never counts it as the writer's own "not there".
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=model_out(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
        segments=[("The lamp is", [])],
        stop_reason="max_tokens",
        input_tokens=1000,
        output_tokens=1200,
    )
    events = await run(QUESTION, services())
    assert [e for e in events if e.sentence is not None] == []
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.record is not None and done.record.sentences_written == 0
    assert done.record.calls_ended == {"write.Truncated": 1}
    assert len(done.record.call_ids) == 2 and done.record.error is None


async def test_a_support_check_cut_off_is_counted_and_its_sentence_shown_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.answer import pipeline
    from vedic.answer.support import Supported
    from vedic.contracts.models import Support
    from vedic.llm.errors import Truncated

    async def judge(sentence: Any, titles: Any, **_: Any) -> Supported:
        if "sign" in sentence.text:
            return Supported(sentence=sentence, ended=Truncated("x", call_id="c-s", cost_usd=0.5))
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}))

    monkeypatch.setattr(pipeline, "check_support", judge)
    replay(tmp_path, monkeypatch, segments=GOOD)
    events = await run(QUESTION, services())
    shown = [e.sentence for e in events if e.sentence is not None]
    assert [s.checks.support for s in shown] == [Support.SUPPORTED, Support.NOT_CHECKED]
    done = events[-1]
    assert done.record is not None
    assert done.record.calls_ended == {"support.Truncated": 1}
    assert "c-s" in done.record.call_ids and done.record.cost_usd >= 0.5


async def test_a_cut_off_call_that_fails_the_answer_is_named_by_the_stage_left_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm.errors import Truncated

    class CutSelector(FakeSelector):
        async def select(
            self, understanding: Understanding, candidates: Sequence[Candidate]
        ) -> Selection:
            raise Truncated("x", call_id="c-sel", cost_usd=0.01)

    replay(tmp_path, monkeypatch)
    unused = Selection(passage_ids=[], can_answer=False)
    svc = dataclasses.replace(services(), selector=CutSelector(unused))
    events = await run(QUESTION, svc)
    last = events[-1]
    assert last.kind == "error" and last.record is not None
    assert last.record.error == "Truncated"
    assert last.record.calls_ended == {"select.Truncated": 1}


# D-54: a sentence that names a mantra it does not cite is dropped, and the record says why.


async def test_a_sentence_naming_a_mantra_it_does_not_cite_is_dropped_and_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def find(text: str) -> References:
        if "Rigveda 1.1.3" in text:
            return References(mantra_ids=("rig/1/1/3",), spans=((0, 13),), groups=(("rig/1/1/3",),))
        return References()

    segments: list[CannedSegment] = [
        ("The lamp always burns.", [("p1", 0, 1)]),
        (" Rigveda 1.1.3 says the lamp is a sign of care.", [("p2", 0, 1)]),
        # Not "It is ...": since C4.2 of 4 Dec, "it" after another source is an attribution drop.
        (" The lamp is a sign of care.", [("p2", 0, 1)]),
    ]
    replay(tmp_path, monkeypatch, segments=segments)
    events = await run(QUESTION, services(find=find))
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["The lamp always burns.", "The lamp is a sign of care."]
    record = events[-1].record
    assert record is not None
    assert record.dropped == {"uncited_mantra": 1}
    assert record.sentences_written == 3


async def test_a_decline_offers_at_most_five_related_mantras_and_never_the_named_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Why is the lamp kept burning in Rigveda 1.1.4?"
    pool = [
        Passage(
            passage_id=f"q{n}",
            record_id=f"rq{n}",
            mantra_id=f"rig/1/1/{n}",
            work_id="work_a",
            lang="en",
            text="An invented passage.",
        )
        for n in (4, 4, 5, 6, 7, 8, 9, 10)
    ]

    class PoolRetriever:
        async def retrieve(self, understanding: Understanding) -> list[Candidate]:
            return [Candidate(passage=p, fused_score=1.0) for p in pool]

    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(question),
        text=model_out(standalone_question=question, route="compare"),
        schema=UnderstandOut,
    )
    svc = Services(
        retriever=PoolRetriever(),
        selector=FakeSelector(Selection(passage_ids=[], can_answer=False)),
        works=works,
        find_references=names_mantras("rig/1/1/4"),
    )
    events = await run(question, svc)
    done = events[-1]
    assert done.answer is not None
    assert done.answer.related_mantra_ids == [
        "rig/1/1/5",
        "rig/1/1/6",
        "rig/1/1/7",
        "rig/1/1/8",
        "rig/1/1/9",
    ]


async def test_a_decline_with_nothing_related_keeps_the_plain_not_found_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class EmptyRetriever:
        async def retrieve(self, understanding: Understanding) -> list[Candidate]:
            return []

    replay(tmp_path, monkeypatch)
    svc = Services(
        retriever=EmptyRetriever(),
        selector=FakeSelector(Selection(passage_ids=[], can_answer=False)),
        works=works,
    )
    events = await run(QUESTION, svc)
    assert [e.kind for e in events if e.kind != "stage"] == ["done"]
    assert events[-1].fixed_text == fixed_reply("not_found", "en", "Latn")


async def test_with_the_support_check_off_every_sentence_passing_the_code_checks_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # check-v0 builds its true points from such a run, so no point was filtered by the check.
    replay(tmp_path, monkeypatch, segments=GOOD)
    calls: list[str] = []

    async def no_call(*args: Any, **kwargs: Any) -> Any:
        calls.append("support")
        raise AssertionError("the support check must not be called")

    monkeypatch.setattr("vedic.answer.pipeline.check_support", no_call)
    events = await run(QUESTION, dataclasses.replace(services(), support_check=False))
    shown = [e.sentence for e in events if e.sentence is not None]
    assert len(shown) == 2
    assert {s.checks.support.value for s in shown} == {"not_checked"}
    assert calls == []


# C4.2: the attribution setting. The check is the default (D-65); off stays for measured runs.

POINTING: list[CannedSegment] = [
    ("An Invented Commentary says the lamp always burns.", [("p1", 0, 1)]),
    (" He also calls it a sign of care.", [("p2", 0, 1)]),  # p2 is another work's passage
]


def attribution_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prompt: tuple[str, int]
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=model_out(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=prompt,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(SELECTED, document_titles(SELECTED, WORKS)),
        segments=POINTING,
    )


def test_the_attribution_mend_is_the_default() -> None:
    # D-65 made "check" the default (#116); D-84 made "mend" the default (10 Dec).
    assert services().attribution == "mend"


async def test_with_attribution_off_a_pointing_sentence_is_shown_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attribution_replay(tmp_path, monkeypatch, writer.PROMPT)
    events = await run(QUESTION, dataclasses.replace(services(), attribution="off"))
    assert len([e for e in events if e.sentence is not None]) == 2


async def test_by_default_a_sentence_pointing_to_another_work_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attribution_replay(tmp_path, monkeypatch, writer.PROMPT)
    events = await run(QUESTION, services())
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["An Invented Commentary says the lamp always burns."]
    record = events[-1].record
    assert record is not None and record.dropped == {"attribution": 1}


def writer_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, segments: list[CannedSegment]
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=model_out(),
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


async def test_a_pointing_sentence_after_only_dropped_sentences_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A live answer opened with "It adds that ...": the sentence it pointed at had been
    # dropped, so the reader saw nothing it could point to (C4.2).
    writer_replay(
        tmp_path,
        monkeypatch,
        [
            ("An opening remark with no source.", []),
            (" He also calls it a sign of care.", [("p2", 0, 1)]),
            (" Another Invented Work calls the lamp a sign of care.", [("p2", 0, 1)]),
        ],
    )
    events = await run(QUESTION, services())
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["Another Invented Work calls the lamp a sign of care."]
    record = events[-1].record
    assert record is not None and record.dropped == {"source": 1, "attribution": 1}


async def test_a_pointing_word_in_the_first_sentence_written_is_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing came before it: the word points at the question's own subject.
    writer_replay(tmp_path, monkeypatch, [("He calls the lamp a sign of care.", [("p2", 0, 1)])])
    events = await run(QUESTION, services())
    assert [e.sentence.text for e in events if e.sentence is not None] == [
        "He calls the lamp a sign of care."
    ]


# The mend of 10 Dec (`attribution` "mend", the default since D-84): an uncited sentence that
# names the work the next sentence cites borrows its citations, and the pointing sentence after
# it then has it to point at. The check alone drops both: the first as uncited, the second
# after nothing shown.
NAMED_THEN_CITED: list[CannedSegment] = [
    ("Writer's commentary explains the lamp.", []),  # "Writer": work_a's author
    (" He says the lamp always burns.", [("p1", 0, 1)]),
]


async def test_with_the_check_alone_the_named_sentence_and_the_pointer_after_it_are_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer_replay(tmp_path, monkeypatch, NAMED_THEN_CITED)
    events = await run(QUESTION, dataclasses.replace(services(), attribution="check"))
    assert [e.sentence for e in events if e.sentence is not None] == []
    record = events[-1].record
    assert record is not None and record.dropped == {"source": 1, "attribution": 1}


async def test_with_the_mend_the_named_sentence_borrows_and_both_are_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer_replay(tmp_path, monkeypatch, NAMED_THEN_CITED)
    events = await run(QUESTION, dataclasses.replace(services(), attribution="mend"))
    shown = [e.sentence for e in events if e.sentence is not None]
    assert [s.text for s in shown] == [
        "Writer's commentary explains the lamp.",
        "He says the lamp always burns.",
    ]
    assert [c.passage_id for c in shown[0].citations] == ["p1"]  # borrowed, then checked
    assert shown[0].checks.id_ok and shown[0].checks.span_ok
    record = events[-1].record
    assert record is not None and record.dropped == {}


async def test_with_the_mend_a_borrowed_sentence_gets_its_own_support_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.answer import pipeline
    from vedic.answer.support import Supported
    from vedic.contracts.models import Support

    writer_replay(tmp_path, monkeypatch, NAMED_THEN_CITED)
    asked: list[str] = []

    async def judge(sentence: Any, titles: Any, **_: Any) -> Supported:
        asked.append(sentence.text)
        verdict = Support.PARTLY if sentence.text.startswith("Writer") else Support.SUPPORTED
        checks = sentence.checks.model_copy(update={"support": verdict})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}))

    monkeypatch.setattr(pipeline, "check_support", judge)
    events = await run(QUESTION, dataclasses.replace(services(), attribution="mend"))
    assert asked == ["Writer's commentary explains the lamp.", "He says the lamp always burns."]
    # The borrowed sentence is only partly borne out: dropped, so the pointer after it is
    # compared with nothing shown, as today.
    assert [e.sentence for e in events if e.sentence is not None] == []
    record = events[-1].record
    assert record is not None and record.dropped == {"support": 1, "attribution": 1}


@pytest.mark.parametrize(
    "segments",
    [
        # Names the other work: nothing is borrowed.
        [
            ("Another Invented Work explains the lamp.", []),
            (" He says the lamp always burns.", [("p1", 0, 1)]),
        ],
        # Names no work.
        [("An opening remark.", []), (" He says the lamp always burns.", [("p1", 0, 1)])],
    ],
)
async def test_with_the_mend_nothing_is_borrowed_from_a_name_the_code_is_not_sure_of(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, segments: list[CannedSegment]
) -> None:
    writer_replay(tmp_path, monkeypatch, segments)
    events = await run(QUESTION, dataclasses.replace(services(), attribution="mend"))
    assert [e.sentence for e in events if e.sentence is not None] == []
    record = events[-1].record
    assert record is not None and record.dropped == {"source": 1, "attribution": 1}


async def test_with_the_mend_an_uncited_sentence_at_the_end_is_still_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer_replay(
        tmp_path,
        monkeypatch,
        [
            ("An Invented Commentary says the lamp always burns.", [("p1", 0, 1)]),
            (" Writer's commentary ends here.", []),
            (" Writer adds nothing more.", []),
        ],
    )
    events = await run(QUESTION, dataclasses.replace(services(), attribution="mend"))
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["An Invented Commentary says the lamp always burns."]
    record = events[-1].record
    assert record is not None and record.sentences_written == 3  # none is lost waiting
    assert record.dropped == {"source": 2}


async def test_name_and_check_asks_the_writer_with_the_naming_prompt_and_still_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Recorded only for the naming prompt: the call would fail with any other version.
    attribution_replay(tmp_path, monkeypatch, writer.PROMPT_NAMING)
    svc = dataclasses.replace(services(), attribution="name_and_check")
    events = await run(QUESTION, svc)
    record = events[-1].record
    assert record is not None and record.error is None
    assert record.dropped == {"attribution": 1}


@pytest.mark.parametrize("gap_rule", ["missing_only", "missing_only_normal"])
async def test_with_the_strict_gap_rule_the_writer_is_asked_with_its_own_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gap_rule: GapRule
) -> None:
    # Recorded only for write_normal v4: any other version would fail the call. Both strict
    # rules are strict on the normal path; only missing_only is strict on the deep path too.
    attribution_replay(tmp_path, monkeypatch, ("write_normal", 4))
    svc = dataclasses.replace(services(), gap_rule=gap_rule)
    events = await run(QUESTION, svc)
    record = events[-1].record
    assert record is not None and record.error is None
    assert record.sentences_written == 2


async def test_the_record_says_which_search_arms_found_the_pool_and_the_kept_passages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class ArmRetriever:
        async def retrieve(self, understanding: Understanding) -> list[Candidate]:
            return [
                Candidate(passage=P1, fused_score=1.0, arms=["dense_passage", "kw_passage"]),
                Candidate(passage=P2, fused_score=0.5, arms=["kw_passage"]),
                Candidate(passage=P3, fused_score=0.3, arms=["dense_passage"]),
            ]

    replay(tmp_path, monkeypatch, segments=GOOD)
    svc = dataclasses.replace(services(), retriever=ArmRetriever())
    events = await run(QUESTION, svc)
    record = events[-1].record
    assert record is not None
    assert record.pool_arms == {"dense_passage": 2, "kw_passage": 2}
    assert record.selected_arms == {"dense_passage": 1, "kw_passage": 2}  # p1 and p2 kept


# B3.3 (#156): the dense arm's query embedding starts while the model routes the question,
# and only for a question that can reach search.


class PreparingRetriever(FakeRetriever):
    def __init__(self) -> None:
        super().__init__()
        self.prepared: list[str] = []

    def prepare(self, question: str) -> None:
        self.prepared.append(question)


async def test_a_plain_question_starts_the_embedding_before_it_is_understood(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, segments=GOOD)
    retriever = PreparingRetriever()
    events = await run(QUESTION, services(retriever=retriever))
    assert retriever.prepared == [QUESTION]
    assert retriever.calls == 1
    assert events[-1].decision is Decision.ANSWERED


async def test_the_text_prepared_is_the_typed_form_that_search_looks_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Session B's dense arm keys the prepared vector by the typed form it gets at search
    # (#156). If C prepared another text, such as the question before its spacing is cleaned,
    # search would log `dense_not_prepared` and embed again.
    class Looking(PreparingRetriever):
        def __init__(self) -> None:
            super().__init__()
            self.looked_up: list[str] = []

        async def retrieve(self, understanding: Understanding) -> list[Candidate]:
            self.looked_up.append(understanding.forms.original)
            return await super().retrieve(understanding)

    replay(tmp_path, monkeypatch, segments=GOOD)
    retriever = Looking()
    await run("  Why is the lamp   kept burning?  ", services(retriever=retriever))
    assert retriever.prepared == retriever.looked_up == [QUESTION]


@pytest.mark.parametrize(
    ("question", "mode"),
    [
        ("Namaste", "normal"),  # small talk: a fixed reply
        ("Rigveda 9.99.9", "normal"),  # a bare reference: no model, no search
        ("Why is the lamp kept burning in Rigveda 1.1.1?", "normal"),  # a named mantra's own path
        (QUESTION, "approved_only"),  # no Claude call, no search
    ],
)
async def test_a_question_that_cannot_reach_search_pays_for_no_embedding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str, mode: Any
) -> None:
    replay(tmp_path, monkeypatch)
    register_reply(
        tmp_path / "recordings",
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(question),
        text=model_out(standalone_question=question),
        schema=UnderstandOut,
    )
    retriever = PreparingRetriever()
    svc = services(retriever=retriever, find=names_mantras("rig/1/1/1"))
    _ = [e async for e in answer_question(question, request_id="r", services=svc, mode=mode)]
    assert retriever.prepared == []


async def test_a_list_question_pays_for_no_embedding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    from vedic.answer.lists import Listing, ListRow

    def lists(text: str) -> Listing | None:
        return Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=("rig/1/1/1",)),))

    retriever = PreparingRetriever()
    svc = dataclasses.replace(services(retriever=retriever), find_list=lists)
    _ = await run("Which mantras have the deity Testadeva?", svc)
    assert retriever.prepared == []
