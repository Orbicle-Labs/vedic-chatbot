"""#222, the lead's harm rule of 3 Dec: "if there is something written in the text related to
that, you can answer that, but other than that, just block that thing".

From understand v7 the model says whether a question asks for a way to harm someone. Such a
question is searched like any other, never sent away as out of scope; the writer is told to
report only what the documents say, with no procedure of a rite; and when nothing is left to
show the reply is the fixed refusal, with no related mantras. v2, the prompt in use, never asks,
so nothing changes until v7 is measured and wired. Fakes and invented text only; nothing is paid.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.support import Supported
from vedic.answer.understand import (
    PROMPT,
    ROLE,
    UnderstandOut,
    UnderstandOutHarm,
    output_model,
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
    Selection,
    Sentence,
    Support,
    Understanding,
)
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
    assert shapes == [UnderstandOut] and retriever.calls == 0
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
