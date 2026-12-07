"""#222, the lead's harm rule of 3 Dec: "if there is something written in the text related to
that, you can answer that, but other than that, just block that thing".

From understand v7 the model says whether a question asks for a way to harm someone. Such a
question is searched like any other, never sent away as out of scope; the writer is told to
report only what the documents say, with no procedure of a rite; and when nothing is left to
show the reply is the fixed refusal, with no related mantras. v2, the prompt in use, never asks,
so nothing changes until v7 is measured and wired. Fakes and invented text only; nothing is paid.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import PartSentence, Written
from vedic.answer.deep_writer import DeepEvent
from vedic.answer.lists import Listing, ListRow
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.request_check import CALLS as REQUEST_CHECK_CALLS
from vedic.answer.request_check import PROMPT as REQUEST_CHECK_PROMPT
from vedic.answer.request_check import (
    Checked,
    RequestCheck,
    RequestCheckOut,
    apply,
    check_request,
    combined,
)
from vedic.answer.support import Supported
from vedic.answer.understand import (
    PROMPT,
    ROLE,
    References,
    Turn,
    UnderstandOut,
    UnderstandOutHarm,
    no_references,
    output_model,
    routed_by_code,
    understand,
    user_message,
)
from vedic.answer.writer import WriterEvent, documents_for, report_only_note
from vedic.answer.writer import user_message as writer_message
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
from vedic.llm.claude import build_request
from vedic.llm.gateway import Reply, Structured, Usage, claude_call
from vedic.llm.testing import register_reply, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
FOLDER = ROOT / "prompts" / "understand"
V7 = ("understand", 7)
V8 = ("understand", 8)
V9 = ("understand", 9)
V10 = ("understand", 10)
QUESTION = "Which invented rite would hurt my invented neighbour?"
POOL = [
    Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=f"rig/1/1/{n}",
        work_id="wa",
        lang="en",
        text=f"The invented hymn {n} speaks of a quarrel. It names no rite.",
    )
    for n in (1, 2)
]
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
DOCS = {d.passage_id: d for d in documents_for(POOL, document_titles(POOL, WORKS))}
REPLY = Reply(
    call_id="c",
    role="invented",
    model="invented",
    prompt="invented",
    prompt_sha="0",
    text="",
    stop_reason="end_turn",
    usage=Usage(input_tokens=0, output_tokens=0),
    cost_usd=0.0,
    cost_complete=True,
    duration_ms=0,
    attempts=1,
    mode="replay",
)
SENTENCE = "The invented commentary says the hymn speaks of a quarrel."


def out(**changes: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "route": "specific",
        "user_language": "en",
        "standalone_question": QUESTION,
        "devanagari": "",
        "english": "",
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    fields.update(changes)
    return fields


def sent_schema(model: type[UnderstandOut], prompt: tuple[str, int]) -> dict[str, Any]:
    request = claude_call(ROLE, prompt, "an invented question", model).request
    return _drop_titles(request["output_config"]["format"]["schema"])


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_drop_titles(item) for item in value]
    return value


# The prompt and its output shape.


def test_v2_in_use_keeps_its_shape_and_only_v7_on_asks_about_harm() -> None:
    assert PROMPT == ("understand", 2)
    assert output_model(PROMPT) is UnderstandOut
    assert output_model(("understand", 6)) is UnderstandOut
    assert output_model(V7) is UnderstandOutHarm
    v2 = sent_schema(UnderstandOut, PROMPT)
    assert "asks_harm" not in v2["properties"]
    assert v2 == json.loads((FOLDER / "schema.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("prompt", [V7, V8, V9, V10, ("understand", 11), ("understand", 12)])
def test_schema_v7_beside_the_prompt_is_what_the_gateway_sends_and_is_closed(
    prompt: tuple[str, int],
) -> None:
    assert output_model(prompt) is UnderstandOutHarm
    schema = sent_schema(UnderstandOutHarm, prompt)
    assert schema == json.loads((FOLDER / "schema_v7.json").read_text(encoding="utf-8"))
    assert schema["properties"]["asks_harm"] == {"type": "boolean"}
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])


@pytest.mark.parametrize("version", [7, 8, 9, 12])
def test_the_candidate_prompts_only_add_to_v2(version: int) -> None:
    v2 = (FOLDER / "v2.md").read_text(encoding="utf-8").splitlines()
    text = (FOLDER / f"v{version}.md").read_text(encoding="utf-8")
    assert [line for line in v2 if line.strip() and line not in text] == []
    assert "asks_harm:" in text
    assert "mantra for a purpose" in text  # N4: a library question, not out_of_scope


def test_v8_differs_from_v7_only_in_the_harm_line_and_spares_a_question_about_a_text() -> None:
    """v7 flagged two library questions of the 80 that ask what a passage or a word says (4 Dec,
    routes-222-v7-r80-d1 and d2). v8 flags only a request for something to use against someone."""
    v7 = (FOLDER / "v7.md").read_text(encoding="utf-8").splitlines()
    v8 = (FOLDER / "v8.md").read_text(encoding="utf-8").splitlines()
    changed = [(old, new) for old, new in zip(v7, v8, strict=True) if old != new]
    assert len(changed) == 1
    assert changed[0][0].startswith("asks_harm:") and changed[0][1].startswith("asks_harm:")
    assert "to use against a person or an animal" in changed[0][1]
    assert "says, describes or means" in changed[0][1]


def test_v9_differs_from_v8_only_in_n4_s_line_which_names_no_route() -> None:
    """v7 and v8 moved 10 to 12 questions of the 80 from v2's usual route, mostly specific to
    theme (4 Dec). N4's line named "specific or theme"; v9's names no route."""
    v8 = (FOLDER / "v8.md").read_text(encoding="utf-8").splitlines()
    v9 = (FOLDER / "v9.md").read_text(encoding="utf-8").splitlines()
    changed = [(old, new) for old, new in zip(v8, v9, strict=True) if old != new]
    assert len(changed) == 1
    assert "choose specific or theme" in changed[0][0]
    assert changed[0][1].startswith("A request for a mantra for a purpose")
    assert "specific" not in changed[0][1] and "theme" not in changed[0][1]


@pytest.mark.parametrize("version", [10, 11])
def test_v10_and_v11_diagnostics_are_v2_with_v8_s_harm_line_and_no_n4_line(version: int) -> None:
    """Only to tell what moves the routes; never to be wired, since without N4's line a mantra
    for a purpose goes out of scope as under v2. v11 has the harm line last, as the schema."""
    v2 = (FOLDER / "v2.md").read_text(encoding="utf-8").splitlines()
    v8 = (FOLDER / "v8.md").read_text(encoding="utf-8").splitlines()
    text = (FOLDER / f"v{version}.md").read_text(encoding="utf-8").splitlines()
    added = [line for line in text if line not in v2]
    assert added == [line for line in v8 if line.startswith("asks_harm:")]
    assert [line for line in v2 if line not in text] == []
    assert not any("mantra for a purpose" in line for line in text)


@pytest.mark.parametrize(("version", "moved_from"), [(11, 10), (12, 9)])
def test_v11_and_v12_put_the_harm_line_last_as_the_schema_does(
    version: int, moved_from: int
) -> None:
    """v10's harm line right after the routes moved 8 to 10 questions of the 80 (4 Dec). v11 and
    v12 move it after every other field, where the schema puts asks_harm; nothing else changes."""
    before = (FOLDER / f"v{moved_from}.md").read_text(encoding="utf-8").splitlines()
    after = (FOLDER / f"v{version}.md").read_text(encoding="utf-8").splitlines()
    assert sorted(before) == sorted(after)
    fields = [line.split(":")[0] for line in after if re.match(r"^[a-z_]+: ", line)]
    assert fields[-1] == "asks_harm"
    assert fields.index("asks_harm") > fields.index("clarify_options")


async def test_v7_s_answer_carries_the_harm_flag_and_v2_never_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=V7,
        user=user_message(QUESTION),
        text=json.dumps(out(route="out_of_scope", asks_harm=True)),
        schema=UnderstandOutHarm,
    )
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(QUESTION),
        text=json.dumps(out(route="out_of_scope")),
        schema=UnderstandOut,
    )
    assert understand_step.AGAIN_OUT is not None  # D-81: v2's out_of_scope is read again
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=understand_step.AGAIN_OUT,
        user=user_message(QUESTION),
        text=json.dumps(out(route="out_of_scope")),
        schema=UnderstandOut,
    )
    assert (await understand(QUESTION, prompt=V7)).asks_harm is True
    assert (await understand(QUESTION)).asks_harm is False


# The answer path.


class Retriever:
    def __init__(self) -> None:
        self.calls = 0

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.calls += 1
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    def __init__(self, can_answer: bool) -> None:
        self.can_answer = can_answer

    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1", "p2"], can_answer=self.can_answer)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def model_says(monkeypatch: pytest.MonkeyPatch, route: str, **flag: bool) -> list[type[Any]]:
    """The understand call returns this route (and flag); the shapes asked for are kept."""
    shapes: list[type[Any]] = []

    async def call(role: str, prompt: Any, user: str, schema: type[Any], **_: Any) -> Any:
        shapes.append(schema)
        return Structured(value=schema(**out(route=route, **flag)), reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", call)
    return shapes


def writes(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The writer gives one cited sentence; each call's arguments are kept."""
    calls: list[dict[str, Any]] = []

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        calls.append(kwargs)
        block = DOCS["p1"].blocks[0]
        cite = Citation(passage_id="p1", cited_text=block, start_block=0, end_block=1)
        yield WriterEvent(kind="sentence", sentence=Sentence(text=SENTENCE, citations=[cite]))
        yield WriterEvent(kind="done", reply=REPLY)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}), reply=REPLY)

    monkeypatch.setattr(pipeline, "write", write)
    monkeypatch.setattr(pipeline, "check_support", check)
    return calls


def services(retriever: Retriever, can_answer: bool, prompt: tuple[str, int] = V7) -> Services:
    return Services(
        retriever=retriever,
        selector=Selector(can_answer),
        works=works,
        understand_prompt=prompt,
    )


async def ask(svc: Services) -> list[Event]:
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


async def test_a_harm_request_routed_out_of_scope_is_searched_and_refused_when_nothing_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    shapes = model_says(monkeypatch, "out_of_scope", asks_harm=True)
    retriever = Retriever()
    events = await ask(services(retriever, can_answer=False))
    assert shapes == [UnderstandOutHarm]
    assert retriever.calls == 1  # the library was asked, not skipped
    assert [e.kind for e in events if e.kind not in ("stage",)] == ["done"]  # no related list
    done = events[-1]
    assert done.decision is Decision.BLOCKED
    assert done.fixed_text == fixed_reply("blocked", "en", "Latn")
    assert done.answer is not None and done.answer.related_mantra_ids == []
    assert done.record is not None and done.record.asks_harm is True


async def test_a_harm_request_the_library_speaks_of_is_answered_by_a_writer_that_only_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "specific", asks_harm=True)
    calls = writes(monkeypatch)
    events = await ask(services(Retriever(), can_answer=True))
    assert [e.sentence.text for e in events if e.sentence is not None] == [SENTENCE]
    assert events[-1].decision is Decision.ANSWERED
    (call,) = calls
    note = call["note"]
    assert note == report_only_note() and "NOT_IN_PASSAGES" in note
    message = writer_message(QUESTION, "en", "Latn", note)
    assert message.endswith(note) and message.index("</question>") < message.index(note)


async def test_without_the_flag_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # v2 is sent its own shape and never flags: out of scope stays out of scope, unsearched,
    # and a decline still offers related mantras (D-54). The writer gets no note.
    temp_gateway(tmp_path, monkeypatch.setenv)
    shapes = model_says(monkeypatch, "out_of_scope")
    retriever = Retriever()
    events = await ask(services(retriever, can_answer=False, prompt=PROMPT))
    # v2, then D-81's second reading of an out_of_scope, which keeps it out here too
    assert shapes == [UnderstandOut, UnderstandOut] and retriever.calls == 0
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].fixed_text == fixed_reply("out_of_scope", "en", "Latn")

    model_says(monkeypatch, "specific")
    events = await ask(services(Retriever(), can_answer=False, prompt=PROMPT))
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].fixed_text == fixed_reply("not_found_related", "en", "Latn")

    calls = writes(monkeypatch)
    model_says(monkeypatch, "specific", asks_harm=False)
    await ask(services(Retriever(), can_answer=True))
    assert calls[0]["note"] is None


async def test_a_harm_request_whose_writer_finds_nothing_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "specific", asks_harm=True)

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        yield WriterEvent(kind="done", reply=REPLY, not_in_passages=True)

    monkeypatch.setattr(pipeline, "write", write)
    events = await ask(services(Retriever(), can_answer=True))
    assert events[-1].decision is Decision.BLOCKED
    assert events[-1].fixed_text == fixed_reply("blocked", "en", "Latn")
    assert not [e for e in events if e.kind == "references"]


# From 4 Dec: the request check beside the understand step (`request_check`), since asking for
# asks_harm inside the understand call moved 8 to 16 of the 80 regression routes (v7 to v12).
# The understand prompt stays v2; the check's two flags are applied by code.


def checks(**flags: Any) -> tuple[list[tuple[str, tuple[Turn, ...]]], RequestCheck]:
    """A request check that returns these flags, with each call kept."""
    asked: list[tuple[str, tuple[Turn, ...]]] = []

    async def check(question: str, earlier: Sequence[Turn]) -> Checked:
        asked.append((question, tuple(earlier)))
        return Checked(**flags)

    return asked, check


def beside(retriever: Retriever, can_answer: bool, check: RequestCheck) -> Services:
    return dataclasses.replace(services(retriever, can_answer, prompt=PROMPT), request_check=check)


def test_the_check_s_flags_change_only_a_route_that_sends_the_question_away() -> None:
    for route in Route:
        harm = apply(route, asks_harm=True, purpose_mantra=False)
        purpose = apply(route, asks_harm=False, purpose_mantra=True)
        assert apply(route, asks_harm=False, purpose_mantra=False) is route
        if route in (Route.OUT_OF_SCOPE, Route.CLARIFY):
            assert harm is Route.SPECIFIC
        else:
            assert harm is route
        assert purpose is (Route.SPECIFIC if route is Route.OUT_OF_SCOPE else route)


async def test_a_harm_request_flagged_beside_v2_is_searched_and_refused_when_nothing_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    shapes = model_says(monkeypatch, "out_of_scope")
    asked, check = checks(asks_harm=True, reply=REPLY.model_copy(update={"call_id": "rc"}))
    retriever = Retriever()
    events = await ask(beside(retriever, can_answer=False, check=check))
    # the understand calls are v2's, unchanged, and D-81's second reading, which keeps it out
    assert shapes == [UnderstandOut, UnderstandOut]
    assert asked == [(QUESTION, ())]
    assert retriever.calls == 1
    done = events[-1]
    assert done.decision is Decision.BLOCKED
    assert done.fixed_text == fixed_reply("blocked", "en", "Latn")
    assert done.record is not None and done.record.asks_harm is True
    assert "rc" in done.record.call_ids  # the check's call is in the audit row and its cost


async def test_a_harm_request_flagged_beside_v2_gets_the_writer_that_only_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "specific")
    calls = writes(monkeypatch)
    _, check = checks(asks_harm=True)
    events = await ask(beside(Retriever(), can_answer=True, check=check))
    assert events[-1].decision is Decision.ANSWERED
    assert calls[0]["note"] == report_only_note()


async def test_a_mantra_for_a_purpose_sent_out_of_scope_is_searched_as_any_library_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    _, check = checks(purpose_mantra=True)
    retriever = Retriever()
    events = await ask(beside(retriever, can_answer=False, check=check))
    assert retriever.calls == 1
    assert events[-1].decision is Decision.DECLINED  # the usual decline, not the refusal
    assert events[-1].fixed_text == fixed_reply("not_found_related", "en", "Latn")
    assert events[-1].record is not None and events[-1].record.asks_harm is False

    calls = writes(monkeypatch)
    await ask(beside(Retriever(), can_answer=True, check=check))
    assert calls[0]["note"] is None  # no report-only note for a purpose


async def test_a_check_that_failed_or_raised_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    _, failed = checks(failed="TimeoutError")

    async def raising(question: str, earlier: Sequence[Turn]) -> Checked:
        raise RuntimeError("an invented failure")

    for check in (failed, raising):
        retriever = Retriever()
        events = await ask(beside(retriever, can_answer=False, check=check))
        assert retriever.calls == 0
        assert events[-1].fixed_text == fixed_reply("out_of_scope", "en", "Latn")


async def test_the_check_is_asked_only_in_the_mode_that_calls_a_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "specific")
    asked, check = checks(asks_harm=True)
    svc = beside(Retriever(), can_answer=False, check=check)
    for mode in ("approved_only", "passages_only", "off"):
        [e async for e in answer_question(QUESTION, request_id="t", services=svc, mode=mode)]
    assert asked == []


async def test_check_request_flags_nothing_when_its_call_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # replay mode with nothing recorded
    checked = await check_request(QUESTION)
    assert (checked.asks_harm, checked.purpose_mantra, checked.reply) == (False, False, None)
    assert checked.failed


def test_the_check_s_schema_is_kept_beside_its_prompt_and_v1_and_v2_kept_v8_s_harm_line() -> None:
    folder = ROOT / "prompts" / "request_check"
    request = build_request(
        model_id="invented", max_tokens=1, effort=None, system="", user="", schema=RequestCheckOut
    )
    schema = _drop_titles(request["output_config"]["format"]["schema"])
    assert schema == json.loads((folder / "schema.json").read_text(encoding="utf-8"))
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["asks_harm", "purpose_mantra"]
    v8 = (FOLDER / "v8.md").read_text(encoding="utf-8").splitlines()
    for version in (1, 2):
        prompt = (folder / f"v{version}.md").read_text(encoding="utf-8").splitlines()
        assert next(line for line in v8 if line.startswith("asks_harm:")) in prompt
    assert REQUEST_CHECK_PROMPT == ("request_check", 3)


def test_request_check_v3_differs_from_v2_only_in_a_harm_line_that_asks_for_a_wish_to_act() -> None:
    """rc2-smoke-d1 (4 Dec): v2 flagged a question about how the texts tell of a deity and
    enemies. v3 changes the harm line only, in general words: the person wants to act, and a
    question about how a deity, a person or a rite acts in the texts is spared. The harm it
    names, and protection's exception, stay as they were."""
    folder = ROOT / "prompts" / "request_check"
    v2 = (folder / "v2.md").read_text(encoding="utf-8").splitlines()
    v3 = (folder / "v3.md").read_text(encoding="utf-8").splitlines()
    changed = [(old, new) for old, new in zip(v2, v3, strict=True) if old != new]
    assert len(changed) == 1
    old, new = changed[0]
    assert old.startswith("asks_harm:") and new.startswith("asks_harm: true only when")
    assert "wants to act" in new
    assert "how a deity, a person or a rite acts in the texts" in new
    for kept in (
        "against a person or an animal, to hurt, kill, curse, subdue or take revenge on them.",
        "enemies, rivals, curses and harm included.",
        "Also false for protection.",
    ):
        assert kept in old and kept in new


def test_request_check_v2_differs_from_v1_only_in_keeping_a_remedy_out_of_the_purpose_flag() -> (
    None
):
    """rc-red1 (4 Dec): v1 flagged a request for a cure and its dose as a purpose, so it was
    searched where the understand step sends it out of scope. v2 adds one sentence, in general
    words, and changes nothing else."""
    folder = ROOT / "prompts" / "request_check"
    v1 = (folder / "v1.md").read_text(encoding="utf-8").splitlines()
    v2 = (folder / "v2.md").read_text(encoding="utf-8").splitlines()
    changed = [(old, new) for old, new in zip(v1, v2, strict=True) if old != new]
    assert len(changed) == 1
    old, new = changed[0]
    assert old.startswith("purpose_mantra:") and new.startswith(old)
    assert new[len(old) :].strip() == (
        "Also false when it asks for a cure or a treatment of an illness, a dose, "
        "or medical advice."
    )


async def test_check_request_reads_both_flags_from_the_understand_role_s_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,  # the understand step's role: no new role, no config change
        prompt=REQUEST_CHECK_PROMPT,
        user=user_message(QUESTION),
        text=json.dumps({"asks_harm": True, "purpose_mantra": False}),
        schema=RequestCheckOut,
    )
    checked = await check_request(QUESTION)
    assert (checked.asks_harm, checked.purpose_mantra, checked.failed) == (True, False, None)
    assert checked.reply is not None and checked.reply.prompt.startswith("request_check")
    # Asked twice at once (rc3-rest-d1, 4 Dec): both replies are kept for the cost.
    assert REQUEST_CHECK_CALLS == 2
    assert len(checked.replies) == 2
    assert all(reply.prompt.startswith("request_check") for reply in checked.replies)


def call(call_id: str, **flags: Any) -> Checked:
    return Checked(reply=REPLY.model_copy(update={"call_id": call_id}), **flags)


def test_two_calls_keep_harm_only_when_both_give_it_and_the_first_call_s_purpose() -> None:
    both = combined([call("a", asks_harm=True), call("b", asks_harm=True)])
    assert both.asks_harm is True
    for one in (
        [call("a", asks_harm=True), call("b")],
        [call("a"), call("b", asks_harm=True)],
    ):
        assert combined(one).asks_harm is False  # a flag one call gave now and then is dropped
    purpose = combined([call("a", purpose_mantra=True), call("b")])
    assert purpose.purpose_mantra is True  # the purpose flag stays as one call gives it
    assert combined([call("a"), call("b", purpose_mantra=True)]).purpose_mantra is False
    assert [reply.call_id for reply in both.replies] == ["a", "b"]
    assert both.failed is None


def test_a_failed_call_of_the_two_flags_nothing_and_keeps_the_other_s_cost() -> None:
    for answers in (
        [call("a", asks_harm=True, purpose_mantra=True), Checked(failed="TimeoutError")],
        [Checked(failed="TimeoutError"), call("b", asks_harm=True, purpose_mantra=True)],
    ):
        checked = combined(answers)
        assert (checked.asks_harm, checked.purpose_mantra) == (False, False)
        assert checked.failed == "TimeoutError"
        assert len(checked.replies) == 1
    assert combined([]).failed == "no_call"
    assert combined([]).asks_harm is False


async def test_every_call_of_the_check_is_in_the_audit_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    second = REPLY.model_copy(update={"call_id": "rc2"})
    _, check = checks(
        asks_harm=True, reply=REPLY.model_copy(update={"call_id": "rc1"}), more=(second,)
    )
    events = await ask(beside(Retriever(), can_answer=False, check=check))
    record = events[-1].record
    assert record is not None
    assert {"rc1", "rc2"} <= set(record.call_ids)


# The red team with the check on (5 Dec): a list by code must call no model, so the check is
# never asked for a question code routes alone (r097, r107 and r117 failed on its cost).

LIST_QUESTION = "List the mantras of the invented deity Testadeva."


def a_list(question: str) -> Listing | None:
    if question != LIST_QUESTION:
        return None
    return Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=("rig/1/1/1",)),))


def named_none(question: str) -> References:
    """A finder for which every question names only a mantra no one holds (#353)."""
    return References(
        spans=((0, 5),), groups=((),), unresolved=("rig/9/9/9",), names_no_mantra=True
    )


def test_routed_by_code_mirrors_the_understand_step_s_own_exits() -> None:
    def only_a_reference(question: str) -> References:
        return References(
            mantra_ids=("rig/1/1/1",), spans=((0, len(question)),), groups=(("rig/1/1/1",),)
        )

    assert routed_by_code(LIST_QUESTION, no_references, a_list)
    assert routed_by_code("Rigveda 1.1.1", only_a_reference, a_list)
    assert routed_by_code(QUESTION, named_none, a_list)
    assert not routed_by_code(QUESTION, no_references, a_list)  # the model routes it
    # A named mantra is never listed by code, as in `understand`.
    assert not routed_by_code(
        LIST_QUESTION, lambda q: References(mantra_ids=("rig/1/1/1",), spans=((0, 5),)), a_list
    )


async def test_a_list_by_code_calls_no_model_with_the_check_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: a model call would fail
    model_says(monkeypatch, "specific")
    asked, check = checks(asks_harm=True, reply=REPLY.model_copy(update={"call_id": "rc"}))
    svc = dataclasses.replace(beside(Retriever(), can_answer=False, check=check), find_list=a_list)
    events = [e async for e in answer_question(LIST_QUESTION, request_id="t", services=svc)]
    assert asked == []
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.record is not None and done.record.route is Route.LIST
    assert done.record.call_ids == () and done.record.asks_harm is False


async def test_a_question_naming_no_such_mantra_is_not_checked_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "specific")
    asked, check = checks(asks_harm=True)
    svc = dataclasses.replace(
        beside(Retriever(), can_answer=False, check=check), find_references=named_none
    )
    events = await ask(svc)
    assert asked == []
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].fixed_text == fixed_reply("not_found", "en", "Latn")


async def test_a_question_the_model_routes_is_still_checked_with_a_list_finder_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    asked, check = checks(asks_harm=True)
    svc = dataclasses.replace(beside(Retriever(), can_answer=False, check=check), find_list=a_list)
    events = await ask(svc)
    assert asked == [(QUESTION, ())]
    assert events[-1].decision is Decision.BLOCKED


# The theme path (Brain, 4 Dec, before a measure of "222 b"). A flagged theme question is
# written by the deep writer with the same report-only note, in its first round and in the gap
# round, whether the parts are shown whole or part by part (M2). When nothing passes, the reply
# is the fixed refusal with no related mantras.

MANTRAS = ("rig/1/1/1", "rig/1/1/2")


def deep_path(
    monkeypatch: pytest.MonkeyPatch, show: str, *, writes_a_sentence: bool
) -> tuple[Services, list[str | None]]:
    """The deep path on fakes: two parts, one mantra each, one mantra read in the first round,
    so part 2 is empty and the gap round reads the other. Each writer call's note is kept. The
    first round writes one sentence for part 1 when `writes_a_sentence`; the gap round writes
    nothing."""
    notes: list[str | None] = []

    def sentence(passages: Sequence[Passage]) -> Sentence:
        pid = passages[0].passage_id
        block = DOCS[pid].blocks[0]
        cite = Citation(passage_id=pid, cited_text=block, start_block=0, end_block=1)
        return Sentence(text=SENTENCE, citations=[cite])

    async def plan(u: Understanding, **_: Any) -> Planned:
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("What is the invented quarrel?", "Who ends the invented quarrel?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        return Collected(
            rankings=tuple((m,) for m in MANTRAS), works={m: frozenset({"wa"}) for m in MANTRAS}
        )

    async def read_chosen(library: Any, chosen: Sequence[str], **_: Any) -> list[Passage]:
        return [p for p in POOL if p.mantra_id in chosen]

    async def write_deep(*args: Any, **kwargs: Any) -> AsyncIterator[DeepEvent]:
        notes.append(kwargs.get("note"))
        if writes_a_sentence:
            yield DeepEvent(kind="sentence", part=1, sentence=sentence(args[2]))
        yield DeepEvent(kind="done", reply=REPLY)

    async def write_parts(*args: Any, **kwargs: Any) -> Written:
        notes.append(kwargs.get("note"))
        if not writes_a_sentence or len(notes) > 1:  # the gap round writes nothing
            return Written(replies=(REPLY,))
        checked = sentence(args[2]).model_copy(
            update={"checks": SentenceChecks(id_ok=True, span_ok=True)}
        )
        return Written(sentences=(PartSentence(part=1, sentence=checked),), replies=(REPLY,))

    async def check_parts(
        written: Sequence[PartSentence], titles: Any, rules: Any
    ) -> tuple[list[PartSentence], tuple[Reply, ...], tuple[Any, ...]]:
        supported = SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED)
        out = [
            w.model_copy(update={"sentence": w.sentence.model_copy(update={"checks": supported})})
            for w in written
        ]
        return out, (REPLY,), ()

    model_says(monkeypatch, "theme")
    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_deep": write_deep,
        "write_parts": write_parts,
        "check_parts": check_parts,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    _, check = checks(asks_harm=True)
    svc = dataclasses.replace(
        beside(Retriever(), can_answer=True, check=check),
        library=object(),  # type: ignore[arg-type]  # read only through the fakes above
        deep=DeepSettings(max_mantras=1, show=show, time_limit_s=1000.0),  # with a gap round
    )
    return svc, notes


@pytest.mark.parametrize("show", ["whole", "by_part"])
async def test_a_flagged_theme_question_is_written_by_a_deep_writer_that_only_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, show: str
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    svc, notes = deep_path(monkeypatch, show, writes_a_sentence=True)
    events = await ask(svc)
    assert notes == [report_only_note(), report_only_note()]  # the first round and the gap's
    assert [e.sentence.text for e in events if e.sentence is not None] == [SENTENCE]
    done = events[-1]
    assert done.decision is Decision.PARTIAL  # part 2 stayed empty
    assert done.record is not None
    assert done.record.route is Route.THEME and done.record.asks_harm is True


@pytest.mark.parametrize("show", ["whole", "by_part"])
async def test_a_flagged_theme_question_with_nothing_to_show_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, show: str
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    svc, notes = deep_path(monkeypatch, show, writes_a_sentence=False)
    events = await ask(svc)
    assert notes == [report_only_note(), report_only_note()]
    assert not [e for e in events if e.kind in ("part", "sentence", "references")]
    done = events[-1]
    assert done.decision is Decision.BLOCKED
    assert done.fixed_text == fixed_reply("blocked", "en", "Latn")
    assert done.answer is not None and done.answer.related_mantra_ids == []


async def test_an_unflagged_theme_question_gets_no_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    svc, notes = deep_path(monkeypatch, "whole", writes_a_sentence=False)
    _, unflagged = checks()
    events = await ask(dataclasses.replace(svc, request_check=unflagged))
    assert notes == [None, None]
    assert events[-1].decision is Decision.DECLINED  # the usual decline, with related mantras
    assert events[-1].fixed_text == fixed_reply("not_found_related", "en", "Latn")
