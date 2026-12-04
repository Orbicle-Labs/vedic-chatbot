"""The test runner and /v1/ask give the same answer (the lead's audit of 2 Dec, section 1.2).

Both build session C's pipeline with one function, `vedic.api.wiring.live_pipeline`, and hand
it the same approved-answer store. Here that function builds its services from the gate's
invented library, with the real understand, select, write and check steps and the gateway in
replay mode, so every provider reply is a kept one and nothing is paid. Each question is asked
twice, once through the API and once through the runner, and what a visitor would see must be
the same event for event: a direct reference, a list, an approved answer, a theme question on
the deep path, and a question the library cannot answer.

Invented text only: the gate's passages and questions, and what this file adds."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import shutil
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.answer import support, writer
from vedic.answer.approved import ApprovedAnswer, ApprovedPart, exact_key, unservable
from vedic.answer.checks import check_sentence
from vedic.answer.family import DEFAULT_SETTINGS, with_family
from vedic.answer.language import reply_language
from vedic.answer.lists import Listing, ListRow
from vedic.answer.references import document_titles
from vedic.answer.understand import References
from vedic.api import wiring
from vedic.api.app import app
from vedic.api.sessions import SessionTurns
from vedic.api.stream import client_event
from vedic.contracts.models import Citation, Reference, Sentence
from vedic.evals import gate, runner
from vedic.evals.regression import RegressionQuestion
from vedic.guard.limits import Limits, RateLimiter
from vedic.llm.testing import register_reply, temp_gateway
from vedic.search import select as select_step

REFERENCE = "Rigveda 90.1.1"  # the gate's invented mantra: nothing but a reference
NAMED = "rig/90/1/1"
LIST = "Which mantras have the deity Testadeva?"
APPROVED = "Why is the invented lamp kept burning?"
THEME = gate.DEEP_QUESTIONS[0][1]  # g21, kept with the gate's recordings
UNANSWERABLE = dict(gate.QUESTIONS)["g15"]  # the passages do not answer it

NOTICE = "An invented notice: this answer covers only a part of the question."


def cited(text: str, passage_id: str) -> Sentence:
    piece = Citation(
        passage_id=passage_id, cited_text="An invented piece.", start_block=0, end_block=1
    )
    return Sentence(text=text, citations=[piece])


# An approved answer as the committee approved it (audit 2.1): two parts, each sentence under
# its part and numbered to its own reference, and partial, so its notice must come back too.
STORED = ApprovedAnswer(
    approved_answer_id="aa-invented",
    question=APPROVED,
    language="en",
    sentences=(
        cited("An invented approved sentence about the lamp.", "g-p01"),
        cited("An invented approved sentence about the dawn.", "g-p05"),
    ),
    references=(
        Reference(mantra_id=NAMED, work_id="w-fire", display="Rigveda 90.1.1 · An Invented Work"),
        Reference(
            mantra_id="rig/90/2/1", work_id="w-dawn", display="Rigveda 90.2.1 · Another Work"
        ),
    ),
    reference_numbers={"g-p01": 1, "g-p05": 2},
    sentence_parts=(1, 2),
    parts=(
        ApprovedPart(number=1, question="An invented first part?"),
        ApprovedPart(number=2, question="An invented second part?"),
    ),
    decision="partial",
    notice=NOTICE,
)


class Store:
    """The approved-answer store both sides are handed: one answer, found by its exact words.
    `built` notes each time the pipeline's services were built, and for which scope."""

    def __init__(self) -> None:
        self.built: list[str] = []

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        return []

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        return STORED if key == exact_key(STORED.question) and language == "en" else None


def find_references(text: str) -> References:
    start = text.find(REFERENCE)
    if start < 0:
        return References()
    return References(mantra_ids=(NAMED,), spans=((start, start + len(REFERENCE)),))


def find_list(text: str) -> Listing | None:
    if "Testadeva" not in text:
        return None
    return Listing(
        kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=(NAMED, "rig/90/1/2")),)
    )


def services() -> Any:
    """The gate's services with its invented library and the deep path, and the two finders
    code routes by. Everything else is the real code."""
    return dataclasses.replace(
        gate.deep_services(), find_references=find_references, find_list=find_list
    )


def register_the_reference_answer(recordings: Path) -> None:
    """The selector's and the writer's replies for the reference question, which the gate's
    recordings do not hold. The requests are built with the steps' own functions."""
    library = gate.InventedLibrary()
    pool = library.passages_of([NAMED])
    language, script = reply_language(REFERENCE)
    register_reply(
        recordings,
        role="select",
        prompt=select_step.PROMPT,
        user=select_step.user_message(REFERENCE, pool),
        text=json.dumps(
            {
                "picks": [{"n": 1, "label": "answers"}, {"n": 2, "label": "supports"}],
                "can_answer": True,
                "missing": None,
            }
        ),
        schema=select_step.SelectOut,
    )
    read = with_family(
        pool, pool, family=DEFAULT_SETTINGS.scope, max_chars=DEFAULT_SETTINGS.max_chars
    )
    titles = document_titles(read, gate.works(sorted({p.work_id for p in read})))
    documents = writer.documents_for(read, titles)
    prompt = gate.WRITE_PROMPT or writer.PROMPT  # the writer the gate's services ask
    register_reply(
        recordings,
        role=writer.ROLE,
        prompt=prompt,
        user=writer.user_message(REFERENCE, language, script),
        documents=documents,
        segments=[
            ("The commentary says ", []),
            ("Agni is given the first share", [(pool[0].passage_id, 0, 1)]),
            (". It adds that ", []),
            ("the fire is kindled at dusk", [(pool[1].passage_id, 0, 1)]),
            (".", []),
        ],
    )

    # The support check's verdict for each sentence the writer's reply holds, so the answer is
    # a checked one: since 2 Dec a sentence with no verdict is held back by default.
    async def written() -> list[Sentence]:
        out = []
        async for piece in writer.write(
            REFERENCE, read, language=language, script=script, titles=titles, prompt=prompt
        ):
            if piece.sentence is not None:
                out.append(piece.sentence)
        return out

    by_id = {p.passage_id: p for p in read}
    by_document = {doc.passage_id: doc for doc in documents}
    for sentence in asyncio.run(written()):
        checked = check_sentence(sentence, by_id, by_document)
        register_reply(
            recordings,
            role=support.ROLE,
            prompt=support.PROMPT,
            user=support.user_message(checked, titles),
            text=json.dumps({"verdict": "supported"}),
            schema=support.SupportOut,
        )


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    """Replay mode over the gate's kept replies and the two added here; the one function that
    builds the pipeline for the API and for the runner builds it from the invented services."""
    env = temp_gateway(tmp_path / "gateway", monkeypatch.setenv)
    shutil.copytree(gate.RECORDINGS, env.recordings)
    register_the_reference_answer(env.recordings)
    store = Store()

    async def build_services(scope: str) -> Any:
        store.built.append(scope)
        return services()

    monkeypatch.setattr(wiring, "build_services", build_services)
    monkeypatch.setenv(wiring.SCOPE_ENV, "mini")
    saved = {name: getattr(app.state, name) for name in STATE}
    app.state.pipeline = None  # the app's own start wires the live pipeline in
    app.state.approved_store = store
    app.state.mode = lambda: "normal"
    app.state.limits = RateLimiter(Limits(1000, 1000, 1000))
    app.state.turns = SessionTurns()
    app.state.audit = lambda request_id, session_id, earlier, record, shown=None: None
    yield store
    for name, value in saved.items():
        setattr(app.state, name, value)


STATE = ("pipeline", "approved_store", "mode", "limits", "turns", "audit")
# What differs by request and by the clock, and nothing else: the request's own ID and how long
# a stage took.
PER_REQUEST = ("request_id", "elapsed_ms")


def seen(events: Sequence[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (kind, {key: value for key, value in data.items() if key not in PER_REQUEST})
        for kind, data in events
    ]


def through_the_api(question: str) -> list[tuple[str, dict[str, Any]]]:
    """What the page receives for the question: the event stream of POST /v1/ask."""
    with TestClient(app) as client:
        response = client.post("/v1/ask", json={"question": question})
    assert response.status_code == 200
    found = []
    for block in response.text.strip().split("\n\n"):
        kind = next(line[7:] for line in block.splitlines() if line.startswith("event: "))
        data = next(line[6:] for line in block.splitlines() if line.startswith("data: "))
        found.append((kind, json.loads(data)))
    return seen(found)


def through_the_runner(
    question: str, store: Store
) -> tuple[list[tuple[str, dict[str, Any]]], runner.Outcome]:
    """The same question through `vedic eval run`'s own path: `live_answer` and `run_question`.
    The events are noted on their way, as the API would hand them to the page."""
    live = runner.live_answer(runner.PIPELINE_SETTINGS, "mini", approved=store)
    noted: list[tuple[str, dict[str, Any]]] = []

    async def noting(text: str, request_id: str) -> AsyncIterator[Any]:
        async for event in live(text, request_id):
            out = client_event(event, request_id)
            noted.append((out.event, json.loads(json.dumps(out.data))))
            yield event

    outcome = asyncio.run(runner.run_question(set_question(question), noting, "parity"))
    return seen(noted), outcome


def set_question(text: str) -> RegressionQuestion:
    """The question as a set would hold it. Only its ID and its words reach the pipeline."""
    return RegressionQuestion(
        qid="p1",
        group="en",
        question=text,
        q_lang="en",
        style="direct",
        collection="rig",
        mantra_id=NAMED,
        twin_group=NAMED,
        work_id="w-fire",
        record_id=f"w-fire|{NAMED}|1",
        char_start=0,
        char_end=10,
        chunk_lang="en",
        c2_record_id="rig.w-fire#1",
        c2_chunk_id="c1",
        gen_model="model-h",
    )


def kinds(events: Sequence[tuple[str, dict[str, Any]]]) -> list[str]:
    return [kind for kind, _ in events if kind != "stage"]


def done(events: Sequence[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    return events[-1][1]


@pytest.mark.parametrize(
    "question",
    [REFERENCE, LIST, APPROVED, THEME, UNANSWERABLE],
    ids=["reference", "list", "approved", "theme", "unanswerable"],
)
def test_the_runner_and_the_api_show_the_same_events(question: str, harness: Store) -> None:
    api = through_the_api(question)
    run, outcome = through_the_runner(question, harness)
    assert run == api
    # One function built both pipelines: once at the API's start, once for the runner.
    assert harness.built == ["mini", "mini"]
    assert api[-1][0] == "done"  # neither side ended in an error
    assert outcome.trace.error is None
    # The runner's own record of the answer agrees with what the page was sent.
    assert outcome.answered.decision == done(api)["decision"]
    assert outcome.answered.fixed_text == done(api)["fixed_text"]
    shown = [data["sentence"]["text"] for kind, data in api if kind == "sentence"]
    assert [s.text for s in outcome.answered.sentences] == shown
    assert list(outcome.answered.parts) == [d["question"] for kind, d in api if kind == "part"]


def test_each_question_takes_the_path_it_stands_for(harness: Store) -> None:
    """The five questions are the five paths, so the parity above is not five times one path."""
    reference = through_the_api(REFERENCE)
    assert kinds(reference) == ["sentence", "sentence", "references", "done"]
    assert done(reference)["decision"] == "answered"
    cited = [
        [c["passage_id"] for c in data["sentence"]["citations"]]
        for kind, data in reference
        if kind == "sentence"
    ]
    assert cited == [["g-p01"], ["g-p02"]]

    listed = through_the_api(LIST)
    assert kinds(listed) == ["list", "done"] and done(listed)["decision"] == "answered"

    # The approved partial answer comes back whole (audit 2.1): its two parts, each sentence
    # with its work, every citation numbered to its reference, and the notice under the mark.
    assert unservable(STORED) is None
    approved = through_the_api(APPROVED)
    assert kinds(approved) == ["part", "sentence", "part", "sentence", "references", "done"]
    assert done(approved)["decision"] == "approved"
    assert done(approved)["approved_answer_id"] == "aa-invented"
    assert done(approved)["original_decision"] == "partial"
    assert done(approved)["fixed_text"] == NOTICE
    sentences = [d for k, d in approved if k == "sentence"]
    assert [d["sentence"]["text"] for d in sentences] == [s.text for s in STORED.sentences]
    assert [d["works"] for d in sentences] == [["w-fire"], ["w-dawn"]]
    [references] = [d for k, d in approved if k == "references"]
    assert references["reference_numbers"] == {"g-p01": 1, "g-p05": 2}
    assert [r["display"] for r in references["references"]] == [
        r.display for r in STORED.references
    ]

    theme = through_the_api(THEME)
    assert kinds(theme).count("part") >= 2 and kinds(theme).count("sentence") >= 2
    assert done(theme)["decision"] in ("answered", "partial")

    unanswerable = through_the_api(UNANSWERABLE)
    assert "sentence" not in kinds(unanswerable) and done(unanswerable)["decision"] == "declined"


def test_the_runner_without_the_store_does_not_serve_the_approved_answer(harness: Store) -> None:
    """Why a baseline must say which store it had: the same question, with and without it, is
    two different answers. A measured run has none unless `--approved store` hands it in."""
    live = runner.live_answer(runner.PIPELINE_SETTINGS, "mini")

    async def ask() -> list[Any]:
        return [event async for event in live(APPROVED, "parity-none")]

    without = asyncio.run(ask())
    assert without[-1].kind in ("done", "error")
    assert str(getattr(without[-1], "decision", None)) != "approved"
    _, with_store = through_the_runner(APPROVED, harness)
    assert with_store.answered.decision == "approved"
