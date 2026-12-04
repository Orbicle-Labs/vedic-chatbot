"""The CI gate (D2.3): twenty invented questions through session C's pipeline, replayed from
tests/fixtures/gate with no paid call. A changed outcome fails it; see vedic.evals.gate."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.evals import gate
from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV


async def test_the_gate_replays_twenty_questions_as_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MODE_ENV, "replay")  # a missing recording is an error, never a paid call
    monkeypatch.setenv(RECORDINGS_ENV, str(gate.RECORDINGS))
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(tmp_path / "llm_calls.jsonl"))
    outcomes = await gate.run_gate()
    assert len(gate.QUESTIONS) == 20
    kept = gate.kept_deep()
    twins = [q for q in kept if q[0] in gate.NO_TIME]  # each replays once more, with no time
    named = gate.kept_named()  # M1's named-mantra cases, once recorded
    assert len(outcomes) == 20 + len(named) + len(kept) + len(twins)
    assert {o.qid for o in outcomes} >= {gate.NO_TIME[q[0]] for q in twins}
    assert {o.qid for o in outcomes} >= {qid for qid, _ in named}
    assert all(o.mantra_line for o in outcomes if o.qid in gate.NAMED_IDS)
    assert gate.problems(outcomes) == []
    changed = gate.differences(gate.load_expected(), outcomes)
    assert changed == [], (
        "An outcome changed. If a prompt changed, record again: "
        "uv run vedic eval gate --record --max-usd 1.1"
    )


def test_the_kept_outcomes_cover_answers_declines_and_small_talk() -> None:
    kept = {o.qid: o for o in gate.load_expected()}
    decisions = {o.decision for o in kept.values()}
    assert {"answered", "declined"} <= decisions
    answered = [o for o in kept.values() if o.decision in ("answered", "partial")]
    assert len(answered) >= 10 and all(o.sentences > 0 for o in answered)
    assert all(not o.wrong_references and not o.inexact_quotes for o in kept.values())
    # the gate's library is invented: three works, twelve passages, all in English
    assert len(gate.PASSAGES) == 12 and len(gate.WORKS) == 3


def test_a_sentence_shown_without_its_support_check_fails_the_gate() -> None:
    # In replay a missing support recording is caught by the support check, so the sentence
    # would be shown unchecked; the gate counts it (C on #175).
    unchecked = gate.Outcome(
        qid="g99",
        decision="answered",
        route="specific",
        sentences=1,
        references=(),
        wrong_references=0,
        inexact_quotes=0,
        not_checked=1,
    )
    assert gate.problems([unchecked]) == ["g99: 1 shown sentences were not support-checked"]
    kept = unchecked.model_copy(update={"not_checked": 0, "support": {"supported": 1}})
    assert gate.differences([kept], [unchecked]) == ["g99: support, not_checked changed"]


# The deep cases (#207): C's deep path, which the twenty never reach.


def test_the_twentys_kept_rows_are_written_back_byte_for_byte(tmp_path: Path) -> None:
    # The deep field is left out of a row off the deep path, so the kept rows never change.
    path = gate.write_expected(gate.load_expected(), tmp_path / "expected.json")
    assert path.read_bytes() == gate.EXPECTED.read_bytes()


def test_only_the_deep_cases_get_a_library_and_the_gates_own_deep_settings() -> None:
    from vedic.answer.collect import DeepSettings

    twenty = gate.services()
    assert twenty.deep is None and twenty.library is None  # their requests stay as recorded
    deep = gate.deep_services()
    assert isinstance(deep.library, gate.InventedLibrary)
    assert deep.deep is not None
    assert (deep.deep.max_mantras, deep.deep.time_limit_s) == (2, 600.0)
    # the service's own deep settings come from config/pipeline.yaml, untouched by the gate
    assert DeepSettings.from_pipeline().time_limit_s == 40.0


def test_the_deep_cases_use_new_wording_and_one_is_sent_by_the_detailed_button() -> None:
    twenty = {question for _, question in gate.QUESTIONS}
    qids = [qid for qid, _ in gate.QUESTIONS] + [qid for qid, _, _ in gate.DEEP_QUESTIONS]
    assert len(qids) == len(set(qids))
    assert all(question not in twenty for _, question, _ in gate.DEEP_QUESTIONS)
    assert [detailed for _, _, detailed in gate.DEEP_QUESTIONS] == [False, True]


def test_the_invented_library_gives_a_mantras_commentaries_in_work_and_record_order() -> None:
    library = gate.InventedLibrary()
    read = library.passages_of(["rig/90/2/1", "rig/90/1/1"])
    assert [p.passage_id for p in read] == ["g-p05", "g-p06", "g-p01", "g-p02"]
    assert [w.work_id for w in library.works_of("rig/90/3/1")] == ["w-river"]
    assert library.passages_of(["rig/1/1/1"]) == []


async def test_the_twenty_and_the_deep_cases_run_with_their_own_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.answer.pipeline import AskRecord, Event, Part
    from vedic.answer.understand import Turn
    from vedic.contracts.models import Sentence, StageEvent

    seen: list[tuple[str, bool, bool, tuple[Any, ...]]] = []
    gateway: dict[str, tuple[str, str, float | None]] = {}
    monkeypatch.setenv(MODE_ENV, "record")  # as while the deep cases are recorded
    monkeypatch.setenv(RECORDINGS_ENV, str(tmp_path / "fresh"))

    async def events(
        question: str,
        request_id: str,
        svc: Any,
        *,
        detailed: bool = False,
        earlier: Sequence[Any] = (),
    ) -> AsyncIterator[Event]:
        seen.append((request_id, detailed, svc.deep is not None, tuple(earlier)))
        limit = svc.deep.time_limit_s if svc.deep is not None else None
        gateway[request_id] = (os.environ[MODE_ENV], os.environ[RECORDINGS_ENV], limit)
        record = AskRecord(request_id=request_id, question=question)
        if request_id.endswith("-plain"):
            for text in ("An invented first sentence.", "An invented second one."):
                yield Event(kind="sentence", sentence=Sentence(text=text))
        if detailed:
            stage = StageEvent(request_id=request_id, stage="gap", status="start")
            yield Event(kind="stage", stage=stage)
            for number in (1, 3):  # part 2 has nothing to show
                yield Event(kind="part", part=Part(number=number, question="An invented part"))
            record = record.model_copy(
                update={
                    "deep_parts": 3,
                    "deep_mantras": ("rig/90/1/1", "rig/90/3/1"),
                    "gap_reported": True,
                    "deep_check": "opus",
                }
            )
        yield Event(kind="done", record=record)

    monkeypatch.setattr(gate, "_events", events)
    out = await gate.run_gate(gate.QUESTIONS[:1], gate.DEEP_QUESTIONS)
    question = gate.DEEP_QUESTIONS[1][1]
    # the press follows the plain answer, which comes back as its earlier turn, as the API keeps it
    plain = Turn(question=question, answer="An invented first sentence. An invented second one.")
    assert seen == [
        ("gate-g01", False, False, ()),
        ("gate-g21", False, True, ()),
        ("gate-g23", False, True, ()),
        ("gate-g22-plain", False, True, ()),
        ("gate-g22", True, True, (plain,)),
    ]
    fresh = str(tmp_path / "fresh")
    assert gateway["gate-g21"] == ("record", fresh, 600.0)
    # the no-time twin replays the recordings g21 just made, with no time for the gap round
    assert gateway["gate-g23"] == ("replay", fresh, 0.0)
    assert gateway["gate-g22"] == ("record", fresh, 600.0)
    assert os.environ[MODE_ENV] == "record"  # put back after the twin
    assert [o.qid for o in out] == ["g01", "g21", "g23", "g22"]
    assert all(o.deep is None for o in out[:3])  # g21 and g23 here never reached the deep path
    assert out[3].deep == gate.DeepOutcome(
        parts=3,
        shown_parts=2,
        mantras=("rig/90/1/1", "rig/90/3/1"),
        gap_round=True,
        gap_reported=True,
        deep_check="opus",
        understood_route=None,  # the fake events call no understand step
        button=False,  # the fake plain answer ends with no decision, so the page offers none
    )


async def test_the_gate_notes_the_understand_steps_own_route_and_passes_its_result_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from vedic.answer import pipeline

    understood = SimpleNamespace(understanding=SimpleNamespace(route="specific"))

    async def understand(*args: Any, **kwargs: Any) -> Any:
        return understood

    monkeypatch.setattr(pipeline, "understand", understand)
    routes: list[str] = []
    with gate._watch_routes(routes):
        assert await vars(pipeline)["understand"]("an invented question") is understood
    assert routes == ["specific"]
    assert vars(pipeline)["understand"] is understand  # put back as it was


def test_a_deep_case_off_its_path_is_a_problem() -> None:
    def deep(route: str | None) -> gate.DeepOutcome:
        return gate.DeepOutcome(
            parts=2,
            shown_parts=2,
            mantras=("rig/90/1/1",),
            gap_round=False,
            gap_reported=False,
            deep_check="opus",
            understood_route=route,
        )

    pressed = deep("specific").model_copy(update={"button": True})
    assert gate.problems([_outcome("g21", deep=deep("theme"))]) == []
    assert gate.problems([_outcome("g22", deep=pressed)]) == []
    assert gate.problems([_outcome("g21", route="specific")]) == [
        "g21: a deep case that never reached the deep path"
    ]
    assert gate.problems(
        [_outcome("g22", deep=pressed.model_copy(update={"understood_route": "theme"}))]
    ) == [
        "g22: the understand step gave theme, so the detailed button's switch to the deep path "
        "never ran"
    ]
    # a press after a plain answer the page draws no button under: an error, a decline, a
    # question back or a deep answer (X on #210)
    assert gate.problems([_outcome("g22", deep=deep("specific"))]) == [
        "g22: the page offers no detailed button under its plain answer"
    ]


def test_a_deep_answer_showing_some_of_its_parts_must_be_partial_with_a_gap() -> None:
    # C on #211: 37bc0b9's rule, checked on every recording and every --update.
    def shown(parts: int, gap: bool) -> gate.DeepOutcome:
        return gate.DeepOutcome(
            parts=3,
            shown_parts=parts,
            mantras=("rig/90/1/1",),
            gap_round=False,
            gap_reported=gap,
            deep_check="opus",
            understood_route="theme",
        )

    assert gate.problems([_outcome("g21", decision="partial", deep=shown(2, True))]) == []
    assert gate.problems([_outcome("g21", decision="answered", deep=shown(3, False))]) == []
    # a decline shows no part: 0 of 3 is no gap to check here
    assert gate.problems([_outcome("g21", decision="declined", deep=shown(0, True))]) == []
    assert gate.problems([_outcome("g21", decision="answered", deep=shown(2, False))]) == [
        "g21: 2 of 3 parts shown, yet answered with gap_reported False"
    ]
    assert gate.problems([_outcome("g21", decision="partial", deep=shown(1, False))]) == [
        "g21: 1 of 3 parts shown, yet partial with gap_reported False"
    ]


def _outcome(qid: str, **fields: Any) -> gate.Outcome:
    base: dict[str, Any] = {
        "qid": qid,
        "decision": "answered",
        "route": "theme",
        "sentences": 2,
        "references": ("rig/90/1/1|w-fire",),
        "wrong_references": 0,
        "inexact_quotes": 0,
    }
    return gate.Outcome.model_validate(base | fields)


def test_a_deep_row_keeps_its_deep_fields_and_a_change_in_them_fails_the_gate(
    tmp_path: Path,
) -> None:
    deep = gate.DeepOutcome(
        parts=3,
        shown_parts=2,
        mantras=("rig/90/1/1",),
        gap_round=True,
        gap_reported=False,
        deep_check="opus",
        understood_route="theme",
    )
    rows = [_outcome("g01", route="specific"), _outcome("g21", deep=deep)]
    path = gate.write_expected(rows, tmp_path / "expected.json")
    assert path.read_text(encoding="utf-8").count('"deep"') == 1
    assert gate.load_expected(path) == rows
    partial = rows[1].model_copy(update={"deep": deep.model_copy(update={"gap_reported": True})})
    assert gate.differences(rows, [rows[0], partial]) == ["g21: deep changed"]


def test_a_deep_case_joins_the_gate_once_its_outcome_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "expected.json"
    assert gate.kept_deep(path) == ()
    gate.write_expected([_outcome("g01"), _outcome("g22")], path)
    assert gate.kept_deep(path) == (gate.DEEP_QUESTIONS[1],)


def test_naming_a_case_the_gate_lacks_or_keeps_already_is_an_error(tmp_path: Path) -> None:
    expected = tmp_path / "expected.json"
    gate.write_expected([_outcome("g05", route="specific")], expected)
    named = gate.chosen(["g22", "g02"], expected)
    assert named == ([gate.QUESTIONS[1]], [gate.DEEP_QUESTIONS[1]])
    with pytest.raises(ValueError, match="g99"):
        gate.chosen(["g99"], expected)
    # a kept row must never move as a side effect of recording a case alone (X on #210)
    with pytest.raises(ValueError, match="kept already: g05"):
        gate.chosen(["g22", "g05"], expected)
    with pytest.raises(ValueError, match="kept already: g01"):
        gate.chosen(["g01"])  # the twenty, as kept in tests/fixtures/gate
    # a no-time twin is never recorded itself: it replays from its case's recordings
    with pytest.raises(ValueError, match="g23 replays from g21's recordings"):
        gate.chosen(["g23"], expected)


def test_a_no_time_twin_that_ran_the_gap_round_is_a_problem() -> None:
    deep = gate.DeepOutcome(
        parts=3,
        shown_parts=3,
        mantras=("rig/90/1/1",),
        gap_round=False,
        gap_reported=False,
        deep_check="opus",
        understood_route="theme",
    )
    assert gate.problems([_outcome("g23", deep=deep)]) == []
    ran = deep.model_copy(update={"gap_round": True})
    assert gate.problems([_outcome("g23", deep=ran)]) == [
        "g23: a no-time twin that ran the gap round"
    ]
    assert gate.problems([_outcome("g23")]) == ["g23: a deep case that never reached the deep path"]


def test_new_recordings_are_added_and_a_kept_one_is_never_replaced(tmp_path: Path) -> None:
    fresh, kept = tmp_path / "fresh", tmp_path / "kept"
    fresh.mkdir()
    kept.mkdir()
    (kept / "same.json").write_text("{}\n", encoding="utf-8")
    (kept / "other.json").write_text('{"text": "kept"}\n', encoding="utf-8")
    (fresh / "same.json").write_text("{}\n", encoding="utf-8")
    (fresh / "other.json").write_text('{"text": "new"}\n', encoding="utf-8")
    (fresh / "new.json").write_text('{"text": "new"}\n', encoding="utf-8")
    added, refused = gate.adopt(fresh, kept)
    assert (added, refused) == (["new.json"], ["other.json"])
    assert (kept / "other.json").read_text(encoding="utf-8") == '{"text": "kept"}\n'


def _case(qid: str, **fields: Any) -> gate.Outcome:
    """A case's outcome: a deep case's on the path it stands for."""
    deep = gate.DeepOutcome(
        parts=2,
        shown_parts=2,
        mantras=("rig/90/1/1",),
        gap_round=False,
        gap_reported=False,
        deep_check="opus",
        understood_route="specific",
        button=qid == "g22",
    )
    deep_qids = {q[0] for q in gate.DEEP_QUESTIONS} | set(gate.NO_TIME.values())
    on_path = {"deep": deep} if qid in deep_qids else {}
    return _outcome(qid, **(on_path | fields))


def _fake_gate(
    monkeypatch: pytest.MonkeyPatch, *, recorded: str, replayed: dict[str, gate.Outcome]
) -> None:
    """run_gate as the gateway's mode makes it: in record mode, one recording named `recorded`
    in the mode's folder and the named cases' outcomes; in replay, `replayed` by qid."""

    async def run_gate(
        questions: Sequence[tuple[str, str]],
        deep_questions: Sequence[gate.DeepCase] | None = None,
    ) -> list[gate.Outcome]:
        qids = [q[0] for q in questions] + [q[0] for q in deep_questions or ()]
        qids += [gate.NO_TIME[qid] for qid in qids if qid in gate.NO_TIME]  # as run_gate
        if os.environ[MODE_ENV] == "record":
            folder = Path(os.environ[RECORDINGS_ENV])
            (folder / recorded).write_text('{"text": "new"}\n', encoding="utf-8")
            return [_case(qid) for qid in qids]
        return [replayed[qid] for qid in qids]

    monkeypatch.setattr(gate, "run_gate", run_gate)


def _kept_gate(tmp_path: Path) -> tuple[Path, Path, dict[str, gate.Outcome]]:
    recordings, expected = tmp_path / "recordings", tmp_path / "expected.json"
    recordings.mkdir()
    (recordings / "kept.json").write_text('{"text": "kept"}\n', encoding="utf-8")
    twenty = {qid: _outcome(qid, route="specific") for qid, _ in gate.QUESTIONS}
    gate.write_expected(list(twenty.values()), expected)
    return recordings, expected, twenty


def test_recording_a_new_case_alone_adds_it_and_keeps_every_kept_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recordings, expected, twenty = _kept_gate(tmp_path)
    before = expected.read_text(encoding="utf-8")
    _fake_gate(
        monkeypatch,
        recorded="new.json",
        replayed=twenty | {"g21": _case("g21"), "g23": _case("g23")},
    )
    done = gate.record_only(["g21"], recordings=recordings, expected=expected)
    assert done.trouble == [] and done.added == ["new.json"]
    assert sorted(p.name for p in recordings.iterdir()) == ["kept.json", "new.json"]
    after = expected.read_text(encoding="utf-8")
    assert after.startswith(before.rstrip("\n").removesuffix("]").rstrip())  # the twenty as kept
    assert gate.kept_deep(expected) == (gate.DEEP_QUESTIONS[0],)


@pytest.mark.parametrize(
    ("recorded", "replayed", "trouble"),
    [
        ("kept.json", {}, "kept.json: a kept recording, not replaced"),
        ("new.json", {"g05": _outcome("g05", decision="declined")}, "not named, g05: "),
        ("new.json", {"g21": _case("g21", sentences=1)}, "replayed, g21: sentences changed"),
    ],
)
def test_recording_a_case_alone_keeps_nothing_when_anything_kept_would_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: str,
    replayed: dict[str, gate.Outcome],
    trouble: str,
) -> None:
    recordings, expected, twenty = _kept_gate(tmp_path)
    before = expected.read_bytes()
    _fake_gate(
        monkeypatch,
        recorded=recorded,
        replayed=twenty | {"g21": _case("g21"), "g23": _case("g23")} | replayed,
    )
    done = gate.record_only(["g21"], recordings=recordings, expected=expected)
    assert any(line.startswith(trouble) for line in done.trouble), done.trouble
    assert done.added == []
    assert expected.read_bytes() == before
    assert sorted(p.name for p in recordings.iterdir()) == ["kept.json"]
    assert (recordings / "kept.json").read_text(encoding="utf-8") == '{"text": "kept"}\n'


@pytest.mark.parametrize(
    ("ending", "offered", "kept"),
    [
        ("answered", True, True),
        ("partial", True, True),
        ("declined", False, True),  # a fixed reply: a turn, but no button
        ("error", False, False),  # the API keeps no turn after an error
        ("parts", False, True),  # a deep answer: never a button under it
    ],
)
async def test_a_press_follows_a_plain_answer_as_the_api_keeps_it_and_the_page_offers_it(
    monkeypatch: pytest.MonkeyPatch, ending: str, offered: bool, kept: bool
) -> None:
    from vedic.answer.pipeline import AskRecord, Event, Part
    from vedic.contracts.models import Decision, Sentence

    async def events(question: str, request_id: str, svc: Any, **_: Any) -> AsyncIterator[Event]:
        record = AskRecord(request_id=request_id, question=question)
        if ending == "parts":
            yield Event(kind="part", part=Part(number=1, question="An invented part"))
        if ending != "declined":
            yield Event(kind="sentence", sentence=Sentence(text="An invented sentence."))
        if ending == "error":
            yield Event(kind="error", record=record)
            return
        decision = {"declined": Decision.DECLINED, "partial": Decision.PARTIAL}.get(
            ending, Decision.ANSWERED
        )
        fixed = "An invented fixed reply." if ending == "declined" else None
        yield Event(kind="done", decision=decision, fixed_text=fixed, record=record)

    monkeypatch.setattr(gate, "_events", events)
    turns, button = await gate._plain_turn("g22", "An invented question?", None)
    assert button is offered
    assert len(turns) == (1 if kept else 0)
    if ending == "declined":
        assert turns[0].answer == "An invented fixed reply."
    elif kept:
        assert turns[0].answer == "An invented sentence."


# ---------------------------------------------------------------- the named-mantra case (M1)


def test_the_invented_finder_resolves_a_named_invented_mantra_only() -> None:
    found = gate.find_named("What do the commentaries say on Rigveda 90.1.1?")
    assert found.mantra_ids == ("rig/90/1/1",) and found.groups == (("rig/90/1/1",),)
    start, end = found.spans[0]
    assert "What do the commentaries say on Rigveda 90.1.1?"[start:end] == "Rigveda 90.1.1"
    lacking = gate.find_named("And Rigveda 90.9.9?")
    assert lacking.mantra_ids == () and lacking.unresolved == ("rig/90/9/9",)
    assert gate.find_named("Why is Agni called the guest of every house?").mantra_ids == ()


def test_the_named_mantra_s_line_is_drawn_from_its_invented_stored_text() -> None:
    from vedic.answer.mantra_line import mantra_lines

    rows = gate.mantra_texts(["rig/90/1/1", "rig/90/9/9"])
    assert list(rows) == ["rig/90/1/1"]
    [line] = mantra_lines(["rig/90/1/1"], rows, script="Latn")
    assert line.mantra_id == "rig/90/1/1" and line.text == gate.MANTRA_TEXTS["rig/90/1/1"][2]


def test_only_the_named_cases_get_the_finder_the_texts_and_the_library() -> None:
    plain, named = gate.services(), gate.named_services()
    assert plain.mantra_texts is None and plain.library is None  # the twenty as recorded
    assert named.mantra_texts is gate.mantra_texts and named.find_references is gate.find_named
    assert isinstance(named.library, gate.InventedLibrary) and named.deep is None


def test_a_named_case_joins_once_kept_and_fails_without_its_mantra_line(tmp_path: Path) -> None:
    path = tmp_path / "expected.json"
    assert gate.kept_named(path) == ()
    assert gate.chosen(["g24"], path) == ([gate.NAMED_QUESTIONS[0]], [])
    with_line = _outcome("g24", route="reference", mantra_line=("rig/90/1/1",))
    gate.write_expected([_outcome("g01"), with_line], path)
    assert gate.kept_named(path) == gate.NAMED_QUESTIONS
    rows = path.read_text(encoding="utf-8")
    assert rows.count('"mantra_line"') == 1  # a row with no line is kept as before M1
    assert gate.problems([with_line]) == []
    assert gate.problems([_outcome("g24", route="reference")]) == [
        "g24: a named-mantra case with no mantra line above its answer"
    ]
    assert gate.differences([with_line], [_outcome("g24", route="reference")]) == [
        "g24: mantra_line changed"
    ]


async def test_the_gate_runs_a_kept_named_case_with_its_own_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vedic.answer.mantra_line import MantraLine
    from vedic.answer.pipeline import AskRecord, Event

    seen: dict[str, Any] = {}

    async def events(question: str, request_id: str, svc: Any, **_: Any) -> AsyncIterator[Event]:
        seen[request_id] = svc
        if svc.mantra_texts is not None:
            line = MantraLine(mantra_id="rig/90/1/1", display="Rigveda 90.1.1", text="invented")
            yield Event(kind="mantra", mantras=(line,))
        yield Event(kind="done", record=AskRecord(request_id=request_id, question=question))

    monkeypatch.setattr(gate, "_events", events)
    out = await gate.run_gate([gate.QUESTIONS[0], *gate.NAMED_QUESTIONS], [])
    assert [o.qid for o in out] == ["g01", "g24"]
    assert seen["gate-g01"].mantra_texts is None and seen["gate-g24"].mantra_texts is not None
    assert out[0].mantra_line == () and out[1].mantra_line == ("rig/90/1/1",)
