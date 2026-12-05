"""The deep path end to end on fakes (C3.3 to C3.6): plan, search per part, read, write part
by part, one Opus check, and the answer shown part by part after its check. Replayed model
calls and invented text only; no model is paid."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from vedic.answer import deep_check, deep_writer, planner
from vedic.answer import understand as understand_step
from vedic.answer.collect import DeepSettings
from vedic.answer.deep import PartSentence, Written
from vedic.answer.deep_check import CheckOut, VerdictOut
from vedic.answer.pipeline import Event, GapRule, Services, _headings, answer_question
from vedic.answer.planner import PlanOut, SubQuestionOut, Topic
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.answer.writer import documents_for
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    QuestionForms,
    Route,
    Selection,
    Sentence,
    SentenceChecks,
    Support,
    Understanding,
)
from vedic.llm.errors import CallEnded, Refused, Truncated
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

QUESTION = "What do the commentaries teach about the invented lamp?"
SUBS = ["Why is the invented lamp kept burning?", "What does the invented lamp stand for?"]
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


def piece(mantra: str, n: int, text: str) -> Passage:
    return Passage(
        passage_id=f"{mantra}#{n}",
        record_id=f"wa|{mantra}",
        mantra_id=mantra,
        work_id="wa",
        lang="en",
        text=text,
    )


LIBRARY = [
    piece("rig/1/1/1", 1, "The lamp always burns."),
    piece("rig/1/1/1", 2, "It shows the way."),
    piece("rig/1/1/2", 1, "The lamp is a sign of care."),
]


class Library:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [p for p in LIBRARY if p.mantra_id in mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


class Retriever:
    """The first part finds mantra 1, the second finds mantras 2 and then 1."""

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        first = understanding.standalone_question == SUBS[0]
        found = [LIBRARY[0]] if first else [LIBRARY[2], LIBRARY[1]]
        return [Candidate(passage=p, fused_score=1.0) for p in found]


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("the deep path does not use the selector")


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {w: WORKS[w] for w in ids if w in WORKS}


def services() -> Services:
    return Services(
        retriever=Retriever(),
        selector=NoSelect(),
        works=works,
        library=Library(),
        deep=DeepSettings(max_mantras=5, max_read_tokens=10_000, time_limit_s=40),
    )


def understood(route: str = "theme") -> str:
    return UnderstandOut(
        route=route,  # type: ignore[arg-type]
        user_language="en",
        standalone_question=QUESTION,
        devanagari="",
        english=QUESTION,
        sanskrit_terms=[],
        commentators=[],
        word_asked=None,
        clarify_question=None,
        clarify_options=[],
    ).model_dump_json()


def checked(text: str, passage: Passage, cited: str) -> Sentence:
    citation = Citation(passage_id=passage.passage_id, cited_text=cited, start_block=0, end_block=1)
    return Sentence(
        text=text, citations=[citation], checks=SentenceChecks(id_ok=True, span_ok=True)
    )


def record_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    segments: list[CannedSegment],
    verdicts: list[VerdictOut],
    sentences: list[Sentence],
    writer_prompt: tuple[str, int] = deep_writer.PROMPT,
    route: str = "theme",
    shortlist: Sequence[Topic] = (),
    chosen: Sequence[str] = (),
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(route),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=planner.ROLE,
        prompt=planner.PROMPT,
        user=planner.user_message(QUESTION, list(shortlist)),
        text=PlanOut(
            sub_questions=[SubQuestionOut(english=s, devanagari="") for s in SUBS],
            topics=list(chosen),
        ).model_dump_json(),
        schema=PlanOut,
    )
    # Mantra 1 is found by both parts, so it ranks first: its record is read first.
    read = [LIBRARY[0], LIBRARY[1], LIBRARY[2]]
    titles = document_titles(read, WORKS)
    register_reply(
        env.recordings,
        role=deep_writer.ROLE,
        prompt=writer_prompt,
        user=deep_writer.user_message(QUESTION, SUBS, "en", "Latn"),
        documents=documents_for(read, titles),
        segments=segments,
    )
    register_reply(
        env.recordings,
        role=deep_check.ROLE,
        prompt=deep_check.PROMPT,
        user=deep_check.user_message(sentences, titles),
        text=CheckOut(verdicts=verdicts).model_dump_json(),
        schema=CheckOut,
    )


async def run(svc: Services) -> list[Event]:
    return [e async for e in answer_question(QUESTION, request_id="d1", services=svc)]


SEGMENTS: list[CannedSegment] = [
    ("[[PART 1]]\n", []),
    ("The commentary says the lamp always burns", [("rig/1/1/1#1", 0, 1)]),
    (".\n[[PART 2]]\n", []),
    ("It calls the lamp a sign of care", [("rig/1/1/2#1", 0, 1)]),
    (".\nIt says the lamp is made of gold", [("rig/1/1/2#1", 0, 1)]),
    (".", []),
]
WRITTEN = [
    checked("The commentary says the lamp always burns.", LIBRARY[0], "The lamp always burns."),
    checked("It calls the lamp a sign of care.", LIBRARY[2], "The lamp is a sign of care."),
    checked("It says the lamp is made of gold.", LIBRARY[2], "The lamp is a sign of care."),
]


async def test_a_theme_question_is_answered_part_by_part_after_its_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verdicts = [
        VerdictOut(n=1, verdict="supported"),
        VerdictOut(n=2, verdict="supported"),
        VerdictOut(n=3, verdict="not_supported"),
    ]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN)
    events = await run(services())
    stages = [e.stage.stage for e in events if e.stage is not None and e.stage.status == "start"]
    assert stages == ["understand", "plan", "search", "read", "write", "check"]
    counts = {e.stage.stage: e.stage.count for e in events if e.stage and e.stage.status == "done"}
    assert counts == {"understand": None, "plan": 2, "search": 3, "read": 3, "write": 3, "check": 2}
    shown = [
        (e.kind, e.part.number if e.part else e.sentence.text if e.sentence else None)
        for e in events
        if e.kind in ("part", "sentence")
    ]
    assert shown == [
        ("part", 1),
        ("sentence", "The commentary says the lamp always burns."),
        ("part", 2),
        ("sentence", "It calls the lamp a sign of care."),
    ]
    parts = [e.part.question for e in events if e.part is not None]
    assert parts == SUBS
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    record = done.record
    assert record is not None
    assert record.route is Route.THEME
    assert record.deep_parts == 2 and record.deep_check == "opus"
    assert record.deep_mantras == ("rig/1/1/1", "rig/1/1/2")
    assert record.deep_topics == ()  # no shortlist, no topic
    assert record.dropped == {"support": 1}
    assert (record.sentences_written, record.sentences_shown) == (3, 2)
    assert len(record.call_ids) == 4  # understand, plan, write, check


async def test_the_record_keeps_the_topic_ids_the_planner_chose_from_the_shortlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#361: only IDs the shortlist offered, each once; the answer is the same as without."""
    shortlist = [
        Topic(topic_id="t.lamp", name="Invented lamps"),
        Topic(topic_id="t.care", name="Invented care"),
    ]
    verdicts = [
        VerdictOut(n=1, verdict="supported"),
        VerdictOut(n=2, verdict="supported"),
        VerdictOut(n=3, verdict="not_supported"),
    ]
    record_calls(
        tmp_path,
        monkeypatch,
        SEGMENTS,
        verdicts,
        WRITTEN,
        shortlist=shortlist,
        chosen=["t.care", "t.made.up", "t.care"],
    )
    events = await run(dataclasses.replace(services(), topics=lambda u: shortlist))
    record = events[-1].record
    assert record is not None and record.deep_topics == ("t.care",)
    assert record.deep_mantras == ("rig/1/1/1", "rig/1/1/2")  # no finder here: nothing added
    assert events[-1].decision is Decision.ANSWERED


async def test_when_nothing_survives_the_check_the_mantras_read_are_offered_as_related(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verdicts = [VerdictOut(n=n, verdict="not_supported") for n in (1, 2, 3)]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN)
    # No gap round: the parts' searches have no further mantra to read.
    events = await run(services())
    assert [e.kind for e in events if e.kind in ("part", "sentence")] == []
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.answer is not None
    assert done.answer.related_mantra_ids == ["rig/1/1/1", "rig/1/1/2"]


# C4.2: the attribution setting on the deep path, checked in reading order, part by part.

POINTING: list[CannedSegment] = [
    ("[[PART 1]]\n", []),
    ("The commentary says the lamp always burns.", [("rig/1/1/1#1", 0, 1)]),
    ("\n[[PART 2]]\n", []),
    ("There it calls the lamp a sign of care.", [("rig/1/1/2#1", 0, 1)]),  # another mantra
    ("\nIt says the lamp is made of gold.", [("rig/1/1/2#1", 0, 1)]),
]
POINTING_WRITTEN = [
    checked("The commentary says the lamp always burns.", LIBRARY[0], "The lamp always burns."),
    checked("There it calls the lamp a sign of care.", LIBRARY[2], "The lamp is a sign of care."),
    checked("It says the lamp is made of gold.", LIBRARY[2], "The lamp is a sign of care."),
]
ALL_SUPPORTED = [VerdictOut(n=n, verdict="supported") for n in (1, 2, 3)]


async def test_by_default_the_deep_path_drops_a_sentence_pointing_to_another_mantra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The check is the default (D-65).
    record_calls(tmp_path, monkeypatch, POINTING, ALL_SUPPORTED, POINTING_WRITTEN)
    events = await run(services())
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == [
        "The commentary says the lamp always burns.",
        "It says the lamp is made of gold.",  # goes on with its own source: kept
    ]
    record = events[-1].record
    assert record is not None and record.dropped == {"attribution": 1}


def test_on_the_deep_path_a_pointing_sentence_after_only_dropped_ones_is_dropped() -> None:
    from vedic.answer.checks import SentenceRules
    from vedic.answer.deep import PartSentence
    from vedic.answer.pipeline import _shown_by_part
    from vedic.answer.understand import References

    rules = SentenceRules(
        script="Latn", passages={p.passage_id: p for p in LIBRARY}, find=lambda t: References()
    )
    uncited = Sentence(text="An opening remark with no source.")  # dropped: no source
    pointing = checked("There it calls the lamp a sign of care.", LIBRARY[2], "The lamp is a")
    items = [PartSentence(part=1, sentence=uncited), PartSentence(part=1, sentence=pointing)]
    shown, reasons = _shown_by_part(items, rules, 1, attributing=True)
    assert shown == [] and reasons == {"source": 1, "attribution": 1}
    shown, reasons = _shown_by_part(items, rules, 1, attributing=False)
    assert [s.text for _, part in shown for s in part] == [pointing.text]
    assert reasons == {"source": 1}


async def test_with_attribution_off_the_deep_path_shows_the_pointing_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_calls(tmp_path, monkeypatch, POINTING, ALL_SUPPORTED, POINTING_WRITTEN)
    events = await run(dataclasses.replace(services(), attribution="off"))
    assert len([e for e in events if e.sentence is not None]) == 3


async def test_name_and_check_writes_the_deep_answer_with_the_naming_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_calls(
        tmp_path,
        monkeypatch,
        POINTING,
        ALL_SUPPORTED,
        POINTING_WRITTEN,
        writer_prompt=deep_writer.PROMPT_NAMING,
    )
    events = await run(dataclasses.replace(services(), attribution="name_and_check"))
    record = events[-1].record
    assert record is not None and record.error is None
    assert record.dropped == {"attribution": 1}


@pytest.mark.parametrize(
    ("gap_rule", "writer_prompt"),
    [
        ("any", deep_writer.PROMPT),
        ("missing_only", ("write_deep", 3)),
        # C4.2 after #180: the strict gap rule on the normal path only leaves the deep writer as
        # in any, since the strict deep prompt's answers covered less.
        ("missing_only_normal", deep_writer.PROMPT),
    ],
)
async def test_the_gap_rule_picks_the_deep_writers_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    gap_rule: GapRule,
    writer_prompt: tuple[str, int],
) -> None:
    # Recorded only for the expected prompt: any other version would fail the call.
    verdicts = [VerdictOut(n=n, verdict="supported") for n in (1, 2, 3)]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN, writer_prompt=writer_prompt)
    events = await run(dataclasses.replace(services(), gap_rule=gap_rule))
    record = events[-1].record
    assert record is not None and record.error is None
    assert record.sentences_written == 3


# X1.3: the page's "detailed answer" button sends a specific question down the deep path.


async def test_detailed_sends_a_specific_question_down_the_deep_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verdicts = [VerdictOut(n=n, verdict="supported") for n in (1, 2, 3)]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN, route="specific")
    events = [
        e
        async for e in answer_question(
            QUESTION, request_id="d1", services=services(), detailed=True
        )
    ]
    stages = [e.stage.stage for e in events if e.stage is not None and e.stage.status == "start"]
    assert "plan" in stages and "select" not in stages
    record = events[-1].record
    assert record is not None and record.detailed is True and record.route is Route.THEME


async def test_a_press_of_the_detailed_button_never_looks_for_an_approved_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The page offers the button only under an answered or partial plain answer, so the plain
    # run already looked. A second look would pay for a match, and a match would serve a flat
    # approved answer in place of the deep one (C on #211).
    from vedic.answer.approved import ApprovedAnswer

    stored = ApprovedAnswer(
        approved_answer_id="aa1", question=QUESTION, language="en", sentences=(WRITTEN[0],)
    )
    asked: list[str] = []

    class Store:
        async def nearest(
            self, vector: Sequence[float], k: int
        ) -> list[tuple[ApprovedAnswer, float]]:
            asked.append("nearest")
            return [(stored, 0.99)]

        async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
            asked.append("exact")
            return stored

    verdicts = [VerdictOut(n=n, verdict="supported") for n in (1, 2, 3)]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN, route="specific")
    svc = dataclasses.replace(services(), approved=Store())
    events = [
        e async for e in answer_question(QUESTION, request_id="d1", services=svc, detailed=True)
    ]
    assert asked == []
    stages = [e.stage.stage for e in events if e.stage is not None and e.stage.status == "start"]
    assert "approved" not in stages and "approved_exact" not in stages and "plan" in stages
    record = events[-1].record
    assert record is not None and record.approved_by is None and record.route is Route.THEME
    assert events[-1].decision is Decision.ANSWERED


async def test_without_detailed_a_specific_question_takes_the_normal_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verdicts = [VerdictOut(n=n, verdict="supported") for n in (1, 2, 3)]
    record_calls(tmp_path, monkeypatch, SEGMENTS, verdicts, WRITTEN, route="specific")
    # The normal path asks the selector, which this service refuses: so it must not be reached
    # with detailed, and is reached without it.
    events = await run(services())
    assert events[-1].kind == "error"
    assert events[-1].record is not None and events[-1].record.route is Route.SPECIFIC


# The deep path's second round (D7), on fakes for the writer and the check: the first round
# answers part 1 only, and one mantra read leaves part 2's mantra for the second round.

PART_1 = checked("The commentary says the lamp always burns.", LIBRARY[0], "The lamp always burns.")
PART_2 = checked("It calls the lamp a sign of care.", LIBRARY[2], "The lamp is a sign of care.")


async def run_with_a_gap_round(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    second: Written,
    second_check_ended: tuple[CallEnded, ...] = (),
    *,
    time_limit_s: float = 40,
    gap_round: bool = True,
    first: Written | None = None,
    max_mantras: int = 1,
) -> list[Event]:
    from vedic.answer import pipeline

    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=planner.ROLE,
        prompt=planner.PROMPT,
        user=planner.user_message(QUESTION, []),
        text=PlanOut(
            sub_questions=[SubQuestionOut(english=s, devanagari="") for s in SUBS], topics=[]
        ).model_dump_json(),
        schema=PlanOut,
    )
    part_1_only = Written(sentences=(PartSentence(part=1, sentence=PART_1),))
    writes = [first or part_1_only, second]
    checks = iter([(), second_check_ended])

    async def write(*args: object, **kwargs: object) -> Written:
        return writes.pop(0)

    async def check(
        written: Sequence[PartSentence], titles: object, rules: object
    ) -> tuple[list[PartSentence], tuple[()], tuple[CallEnded, ...]]:
        out = [
            w.model_copy(update={"sentence": w.sentence.model_copy(update={"checks": SUPPORTED})})
            for w in written
        ]
        return out, (), next(checks)

    monkeypatch.setattr(pipeline, "write_parts", write)
    monkeypatch.setattr(pipeline, "check_parts", check)
    deep = DeepSettings(max_mantras=max_mantras, max_read_tokens=10_000, time_limit_s=time_limit_s)
    events = await run(dataclasses.replace(services(), deep=deep))
    assert len(writes) == (0 if gap_round else 1)  # the second round wrote only when it ran
    return events


SUPPORTED = SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED)


async def test_the_gap_rounds_cut_off_calls_are_named_write_and_check_like_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Named by their kind, as the first round's are, so session D's misses sees a cut-off
    # writer in either round (C on #203).
    second = Written(ended=(Truncated("x", call_id="c-w2", cost_usd=0.02),), gap_reported=True)
    refused = Refused("x", call_id="c-c2", cost_usd=0.01)
    events = await run_with_a_gap_round(tmp_path, monkeypatch, second, (refused,))
    record = events[-1].record
    assert record is not None and "gap" in record.stage_ms  # the round ran
    assert record.calls_ended == {"write.Truncated": 1, "check.Refused": 1}
    assert {"c-w2", "c-c2"} <= set(record.call_ids)


async def test_a_gap_round_writer_cut_off_after_the_missing_part_makes_the_answer_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As in the first round (C on #205): every part has a sentence to show now, but the writer
    # was cut off, so what it wrote last was thrown away. It was "answered" before.
    cut = Truncated("x", call_id="c-w2", cost_usd=0.02)
    second = Written(
        sentences=(PartSentence(part=1, sentence=PART_2),), ended=(cut,), gap_reported=True
    )
    events = await run_with_a_gap_round(tmp_path, monkeypatch, second)
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == [PART_1.text, PART_2.text]  # part 2 came from the second round
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None and done.record.gap_reported is True
    assert done.record.calls_ended == {"write.Truncated": 1}


async def test_an_empty_part_makes_the_answer_partial_with_no_time_for_the_gap_round(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # C on #210: an empty part counted as a gap only inside the gap round. With the round's
    # time gone (the product's 40 s, after a first round of over 20 s), the answer showed part
    # 1 of 2 and read "answered", since the writer had not reported the gap itself.
    events = await run_with_a_gap_round(
        tmp_path, monkeypatch, Written(), time_limit_s=1e-9, gap_round=False
    )
    assert [e.part.number for e in events if e.part is not None] == [1]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None and "gap" not in done.record.stage_ms  # no round ran
    assert done.record.gap_reported is True


async def test_a_part_emptied_by_the_attribution_check_alone_makes_the_answer_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # X on #210: part 2's only sentence points at a place ("there") but cites another mantra
    # than the sentence before it, so the attribution check (on by default, D-65) drops it.
    # Both mantras are read, so no gap round can run, and one sentence of two dropped is not
    # over half: before 37bc0b9 the answer showed part 1 of 2 and read "answered".
    there = checked("There it says the lamp is a sign of care.", LIBRARY[2], LIBRARY[2].text)
    first = Written(
        sentences=(PartSentence(part=1, sentence=PART_1), PartSentence(part=2, sentence=there))
    )
    events = await run_with_a_gap_round(
        tmp_path, monkeypatch, Written(), first=first, max_mantras=2, gap_round=False
    )
    assert [e.part.number for e in events if e.part is not None] == [1]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None and done.record.dropped == {"attribution": 1}
    assert done.record.gap_reported is True


def test_a_part_emptied_by_the_attribution_check_alone_is_missing_for_the_gap_round() -> None:
    # C on #211: the gap round counted its missing parts before the attribution check, so a
    # part that check alone emptied got no second round, though the page drew it as missing.
    from vedic.answer.checks import SentenceRules
    from vedic.answer.pipeline import _missing_parts
    from vedic.answer.understand import no_references

    there = checked("There it says the lamp is a sign of care.", LIBRARY[2], LIBRARY[2].text)
    written = [PartSentence(part=1, sentence=PART_1), PartSentence(part=2, sentence=there)]
    rules = SentenceRules(
        script="Latn", passages={p.passage_id: p for p in LIBRARY}, find=no_references
    )
    assert _missing_parts(written, rules, 2, attributing=True) == [2]
    assert _missing_parts(written, rules, 2, attributing=False) == []


async def test_a_deep_answer_with_nothing_to_show_still_declines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every part is empty, so the empty-part count makes no answer partial: nothing is shown,
    # and the decision table declines first.
    events = await run_with_a_gap_round(
        tmp_path, monkeypatch, Written(), first=Written(), time_limit_s=1e-9, gap_round=False
    )
    assert not [e for e in events if e.kind in ("part", "sentence")]
    assert events[-1].decision is Decision.DECLINED


async def test_a_cut_off_plan_searches_the_question_itself_and_still_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #219: a plan call cut off while thinking failed the whole answer. Now the question
    # itself is searched as one part, and the ended call is counted by stage.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=planner.ROLE,
        prompt=planner.PROMPT,
        user=planner.user_message(QUESTION, []),
        text='{"sub_questions": [',
        schema=PlanOut,
        stop_reason="max_tokens",
        output_tokens=700,
    )
    # The question finds mantra 2 and then mantra 1 (the fake retriever's second branch).
    read = [LIBRARY[2], LIBRARY[0], LIBRARY[1]]
    titles = document_titles(read, WORKS)
    register_reply(
        env.recordings,
        role=deep_writer.ROLE,
        prompt=deep_writer.PROMPT,
        user=deep_writer.user_message(QUESTION, [QUESTION], "en", "Latn"),
        documents=documents_for(read, titles),
        segments=[
            ("[[PART 1]]\n", []),
            ("It calls the lamp a sign of care", [("rig/1/1/2#1", 0, 1)]),
            (".", []),
        ],
    )
    sentence = checked(
        "It calls the lamp a sign of care.", LIBRARY[2], "The lamp is a sign of care."
    )
    register_reply(
        env.recordings,
        role=deep_check.ROLE,
        prompt=deep_check.PROMPT,
        user=deep_check.user_message([sentence], titles),
        text=CheckOut(verdicts=[VerdictOut(n=1, verdict="supported")]).model_dump_json(),
        schema=CheckOut,
    )
    events = await run(services())
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert [e.part.question for e in events if e.part is not None] == [QUESTION]
    record = done.record
    assert record is not None
    assert record.deep_parts == 1
    assert record.calls_ended == {"plan.Truncated": 1}
    assert len(record.call_ids) == 4  # understand, the ended plan, write, check


def test_a_part_that_is_the_question_itself_is_headed_with_the_words_the_user_typed() -> None:
    # X on f5543f7: when the plan falls back to the question itself, a Devanagari reply would
    # head its part with understand's rendering for search. It keeps the typed words instead.
    typed = "कल्पित दीपक के बारे में भाष्य क्या सिखाते हैं?"
    asked = Understanding(
        route=Route.THEME,
        user_language="hi",
        user_script="Deva",
        standalone_question=typed,
        forms=QuestionForms(original=typed, devanagari="भाष्यों में कल्पित दीपक की शिक्षा क्या है?"),
    )
    planned = asked.model_copy(
        update={
            "route": Route.SPECIFIC,
            "standalone_question": "Why is the invented lamp kept burning?",
            "forms": QuestionForms(
                original="Why is the invented lamp kept burning?",
                devanagari="कल्पित दीपक क्यों जलता रहता है?",
            ),
        }
    )
    assert _headings((asked,), asked) == [typed]
    assert _headings((planned, asked), asked) == ["कल्पित दीपक क्यों जलता रहता है?", typed]
