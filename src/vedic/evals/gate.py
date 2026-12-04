"""The CI gate (task D2.3): twenty questions through session C's pipeline, replayed with no
paid call.

The library and its search are invented, so nothing of the real library goes into Git: three
invented works in English, twelve invented passages on invented mantras, and a retriever that
ranks them by the words they share with the question. Everything else is the real code: C's
understand, write, check and decide steps, session B's selector, and the gateway, whose replies
were recorded once from the real models (`vedic eval gate --record`) and are kept in
tests/fixtures/gate/. In CI the gateway replays them, so a run costs nothing.

The gate compares each question's outcome with the kept one: the decision, the shown sentences
and their references, and the code's checks (every citation from the pool, every quote word
for word). A change to the pipeline's code that changes an outcome fails it. A change to a
prompt changes the requests, so their recordings are missing: record again, which costs about
half a US dollar at most, and look at the new outcomes before keeping them. Recording asks the
models only for the requests not yet recorded, and every other call answers from its kept
recording, so outcomes move only where a request changed. Before 4 Dec it asked every request
again, and the models' own drift moved outcomes that no prompt had changed (C on f9ce687).

Two deep cases (#207) run C's deep path, which the twenty never reach: a theme question, and a
specific one sent by the page's "detailed answer" button. They have their own services, with an
invented library and the gate's own deep settings, so the twenty's requests stay as recorded. A
new case is recorded on its own (the gate command's --record --only <qid>), which adds its
recordings and its outcome and changes nothing kept, and it joins the gate once its outcome is
kept.

A named-mantra case (M1, #137) names an invented mantra by its reference, so code reads that
mantra's own commentaries and sends the mantra line before the answer. It has its own services:
a reference finder for the invented mantras, their invented stored texts, and the invented
library. Its outcome keeps the line's mantra IDs, and a named case with no line fails the gate.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.core.config import REPO_ROOT

GATE_DIR = REPO_ROOT / "tests" / "fixtures" / "gate"
RECORDINGS = GATE_DIR / "recordings"
EXPECTED = GATE_DIR / "expected.json"

WORKS = {
    "w-fire": ("An Invented Commentary on Agni", "Invented Commentator One"),
    "w-dawn": ("An Invented Commentary on Ushas", "Invented Commentator Two"),
    "w-river": ("An Invented Commentary on the Rivers", "Invented Commentator Three"),
}

# (passage_id, mantra_id, work_id, text). Invented commentary on Vedic themes, in English. The
# mantras are invented too (the Rigveda has ten mandalas, not ninety): nothing here is the
# library's text, and the understand step finds the questions in scope.
PASSAGES = (
    ("g-p01", "rig/90/1/1", "w-fire",
     "This commentary explains that Agni is called the guest of every house because he is "
     "given the first share of the clarified butter and the last word of the evening hymn."),
    ("g-p02", "rig/90/1/1", "w-fire",
     "According to this commentary, the household fire is kindled by the youngest priest at "
     "dusk, so that the evening hymn to Agni begins in light."),
    ("g-p03", "rig/90/1/2", "w-fire",
     "The commentator says that if the sacred fire goes out before the hymn ends, the priests "
     "begin again from the first verse and nobody speaks until Agni burns once more."),
    ("g-p04", "rig/90/1/3", "w-fire",
     "In this commentary Agni is called the messenger who carries the offerings upward to the "
     "gods, and the smoke of the fire is said to be the path he walks."),
    ("g-p05", "rig/90/2/1", "w-dawn",
     "The commentator describes Ushas, the dawn, as a weaver who draws a thread of red light "
     "from the river to the fire of the house."),
    ("g-p06", "rig/90/2/1", "w-dawn",
     "At the coming of Ushas, this commentary says, the youngest priest lets the fire rest and "
     "the eldest greets the river, so that night and day are both honoured."),
    ("g-p07", "rig/90/2/2", "w-dawn",
     "The commentary counts five colours in the dawn, grey, rose, red, gold and white, and "
     "says that Ushas wears them one after another as she crosses the sky."),
    ("g-p08", "rig/90/2/3", "w-dawn",
     "This commentary holds that Ushas comes sooner to a house whose fire was kindled with care "
     "and later to a house that forgot its morning hymn."),
    ("g-p09", "rig/90/3/1", "w-river",
     "The commentator writes that the river is greeted at first light with seven pebbles, "
     "thrown one by one into its northern bend, one for each of the seven seers."),
    ("g-p10", "rig/90/3/1", "w-river",
     "According to this commentary the waters of the river remember every hymn sung on its "
     "bank, which is why a priest never sings the same verse twice beside it."),
    ("g-p11", "rig/90/3/2", "w-river",
     "The commentary explains that the river carries the village's offerings to the sea, and "
     "that the sea returns them as rain in the cold month."),
    ("g-p12", "rig/90/3/3", "w-river",
     "This commentator says the river must not be crossed on the day of the full moon, because "
     "on that day it is listening to the hymns of the sky."),
)  # fmt: skip

# (qid, question). 14 the passages answer, 3 they do not, 3 small talk or out of scope.
# g07 and g10 are kept as the understand step routed them when recorded: in the pass of 1 Dec
# (understand thinking again with 1,200 tokens, #213), g07 as a question back and g10 as out of
# scope. Both are passages' questions, so each is a miss of that step and not the target: the
# gate guards the code against change, not the models. Routes vary from pass to pass (g10 went
# out of scope, specific, specific, clarify and out of scope across five; g11 out of scope once),
# as do g05's and g09's partial or answered.
QUESTIONS = (
    ("g01", "Why is Agni called the guest of every house?"),
    ("g02", "Who kindles the household fire at dusk, and why?"),
    ("g03", "What do the priests do if the sacred fire goes out before the hymn ends?"),
    ("g04", "How does Agni carry the offerings to the gods?"),
    ("g05", "How is Ushas, the dawn, described in the commentary?"),
    ("g06", "What do the youngest and eldest priests do when Ushas comes?"),
    ("g07", "How many colours does the commentary count in the dawn?"),
    ("g08", "Why does the dawn come sooner to some houses?"),
    ("g09", "How is the river greeted at first light?"),
    ("g10", "Why does a priest never sing the same verse twice beside the river?"),
    # Reworded 1 Dec: understand's Hindi rendering of the old wording ended in five everyday
    # words that also stand in the library, and the commit hook refused the recording.
    ("g11", "What is the final destination of the village offerings that the river carries?"),
    ("g12", "On which day must the river not be crossed, and why?"),
    ("g13", "What links the dawn, the river and the fire in these commentaries?"),
    ("g14", "What part does the youngest priest play at dusk and at dawn?"),
    ("g15", "What do these commentaries say about Varuna's ropes?"),
    ("g16", "Which metal is the fire altar made of, according to the commentary?"),
    ("g17", "How many cows does the commentary say Indra freed from the cave?"),
    ("g18", "Hello"),
    ("g19", "Thank you"),
    ("g20", "What is the price of a train ticket to the coast?"),
)


# (qid, question, detailed). The deep cases, run with deep_services(): a theme question over the
# three works, and a specific question sent down the deep path by the page's "detailed answer"
# button (X1.3). The button sits under the plain answer, and the API passes the session's earlier
# turns, so a detailed case is asked plainly first and then again, detailed, with that answer as
# its earlier turn (X on #210). New wording: a request that repeats one of the twenty's would
# share its key, and recording the case would replace that question's recording.
DEEP_QUESTIONS = (
    ("g21", "Give an overview of what these commentaries teach about the household fire, the "
            "dawn and the river.", False),
    ("g22", "What does the youngest priest do with the fire at dusk and at dawn?", True),
)  # fmt: skip

# The no-time twins (C on #210): a deep case's question again, with no time left for the gap
# round, the branch the service takes when its first round is slow. The time limit enters no
# request, so a twin replays from its case's recordings, also while that case is recorded, and
# is never recorded itself. It is kept and checked with its case. case -> twin.
NO_TIME = {"g21": "g23"}

# (qid, question). The named-mantra cases (M1, #137), run with named_services(): the reference
# route over an invented mantra, whose line comes before the answer.
NAMED_QUESTIONS = (("g24", "What do the commentaries say on Rigveda 90.1.1?"),)
NAMED_IDS = frozenset(qid for qid, _ in NAMED_QUESTIONS)

# The invented mantras' stored texts, as session A's table keeps a mantra (veda, plain text,
# accented text): invented words, never the library's.
MANTRA_TEXTS = {
    "rig/90/1/1": ("rig", "agnim invented guest of the house", "agním invented guest of the house"),
}
_REFERENCE = re.compile(r"\bRigveda (\d+)\.(\d+)\.(\d+)\b")

_WORD = re.compile(r"[a-z]+")
_STOP = frozenset(
    [
        "the", "a", "an", "of", "in", "is", "to", "and", "what", "who", "how", "why", "which",
        "do", "does", "are", "on", "at", "by", "be", "it", "its", "this", "that", "with",
        "from", "for", "as", "invented", "teaching", "commentary", "commentaries", "say", "says",
    ]
)  # fmt: skip


class DeepOutcome(BaseModel):
    """What the gate keeps of a deep answer: its parts, planned and shown, the mantras it read,
    whether the gap round ran, whether a gap was reported (C's fac1f1b), who checked it, and
    the understand step's own route."""

    model_config = ConfigDict(frozen=True)

    parts: int
    # The parts shown with a sentence. Fewer than planned with no gap round and no gap reported
    # is the branch the gate's 600 s never takes in the service (C on #210).
    shown_parts: int
    mantras: tuple[str, ...]
    gap_round: bool
    gap_reported: bool
    # opus, or haiku when the Opus check failed: in a replay a missing Opus reply falls back to
    # Haiku without a sound, so the kept "opus" fails the gate instead (C on #210)
    deep_check: str | None
    # The route the understand step gave, before the detailed button's switch to theme. The
    # record keeps the route after it, so only this shows the switch ran (X and C on #210).
    understood_route: str | None
    # For a detailed case: whether the plain answer before it gets the button on the page
    # (canAskDetailed in web/src/stream/answer.ts), so the press is one a visitor can make.
    button: bool | None = None


class Outcome(BaseModel):
    """What the gate keeps for one question: numbers and IDs, invented text only."""

    model_config = ConfigDict(frozen=True)

    qid: str
    decision: str | None
    route: str | None
    sentences: int
    references: tuple[str, ...]  # "mantra_id|work_id", as the record keeps them
    wrong_references: int
    inexact_quotes: int
    error: str | None = None
    # The record's support verdicts (verdict -> sentences) and drops (check -> sentences). In
    # replay, a support request with no recording is caught by the support check, so its
    # sentence would show as not checked: kept and counted, it fails the gate (C on #175).
    support: dict[str, int] = {}
    dropped: dict[str, int] = {}
    not_checked: int = 0
    # The mantra line's IDs (M1), for a named-mantra case only. A row without one is written
    # without the key, so the kept rows before M1 stay as they were.
    mantra_line: tuple[str, ...] = ()
    # The deep path's, for a deep case only. A row without it is written without the key, so
    # the twenty's kept rows stay as they were.
    deep: DeepOutcome | None = None


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def passages() -> list[Any]:
    from vedic.contracts.models import Passage

    return [
        Passage(
            passage_id=pid,
            record_id=f"{work}|{mantra}|1",
            mantra_id=mantra,
            work_id=work,
            lang="en",
            text=text,
        )
        for pid, mantra, work, text in PASSAGES
    ]


class InventedRetriever:
    """Session B's `Retriever` contract over the invented passages: the passages that share
    the most words with the question's forms come first, at most eight."""

    def __init__(self) -> None:
        self._passages = passages()

    async def retrieve(self, understanding: Any) -> list[Any]:
        from vedic.contracts.models import Candidate

        asked: set[str] = set()
        for form in understanding.forms.all():
            asked |= _words(form)
        scored = sorted(
            ((len(asked & _words(p.text)), i, p) for i, p in enumerate(self._passages)),
            key=lambda item: (-item[0], item[1]),
        )
        return [
            Candidate(passage=p, fused_score=float(score), arms=["invented"])
            for score, _, p in scored[:8]
            if score > 0
        ]


def works(ids: Sequence[str]) -> dict[str, Any]:
    from vedic.answer.references import WorkNames

    return {
        w: WorkNames(work_id=w, title=WORKS[w][0], author=WORKS[w][1]) for w in ids if w in WORKS
    }


class InventedLibrary:
    """Session C's `Library` over the invented passages, for the deep cases: a mantra's
    commentaries in work, record and passage order, as session A's library gives them."""

    def __init__(self) -> None:
        self._passages = passages()

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Any]:
        wanted = set(mantra_ids)
        found = [p for p in self._passages if p.mantra_id in wanted]
        return sorted(found, key=lambda p: (p.work_id, p.record_id, p.passage_id))

    def works_of(self, mantra_id: str) -> list[Any]:
        ids = sorted({p.work_id for p in self._passages if p.mantra_id == mantra_id})
        return list(works(ids).values())


# None: the gate follows writer.PROMPT, so a change to the writer's prompt needs a new recording.
# A version here pins it, only while a switch is saved in two steps (C4.2's v6: f9ce687, then
# C's 15a4de2, then None again), so that every commit replays green.
WRITE_PROMPT: tuple[str, int] | None = None


def services() -> Any:
    """Session B's selector over the invented retriever. `find_references` stays at
    `no_references`, so the gate cannot see a change to the D-54 drop of a sentence that names
    a mantra it does not cite; on invented mantras the live finder would find none either."""
    from vedic.answer.pipeline import Services
    from vedic.search.select import HaikuSelector

    return Services(
        retriever=InventedRetriever(),
        selector=HaikuSelector(),
        works=works,
        write_prompt=WRITE_PROMPT,
    )


def deep_settings() -> Any:
    """The gate's own deep settings, not config/pipeline.yaml's, which the service keeps.

    time_limit_s: the deep path runs its gap round only while half its time is left (40 s in
    the service). A replay takes milliseconds, so it would always run that round when a part
    has nothing to show, while the recording, at 20 s or more, may have skipped it: the replay
    would then ask for a reply that was never recorded. At 600 s the recording and every
    replay take the same branch.

    max_mantras: 2 of the nine invented mantras, so that a question in three parts likely
    leaves one to the gap round, the second round of C's aba0999 and fac1f1b."""
    from vedic.answer.collect import DeepSettings

    return DeepSettings(max_mantras=2, time_limit_s=600.0)


def deep_services(*, no_time: bool = False) -> Any:
    """The twenty's services with a library and the deep path, for the deep cases only. With
    a library the twenty's writer would also read the D-56 families and g13 would go deep, so
    their requests, recordings and outcomes would all change. `no_time`: for a twin, no time
    left for the gap round."""
    settings = deep_settings()
    if no_time:
        settings = settings.model_copy(update={"time_limit_s": 0.0})
    return replace(services(), library=InventedLibrary(), deep=settings)


@dataclass(frozen=True)
class InventedMantra:
    """An invented mantra's row, in the shape of session A's `MantraTextRow`."""

    veda: str
    text: str
    text_accented: str


def find_named(question: str) -> Any:
    """Session B's reference parser for the invented mantras only: "Rigveda 90.1.1" and the
    like. A reference to a mantra the invented library lacks is unresolved, as B's says."""
    from vedic.answer.understand import References

    found: list[str] = []
    spans: list[tuple[int, int]] = []
    groups: list[tuple[str, ...]] = []
    unresolved: list[str] = []
    for match in _REFERENCE.finditer(question):
        mantra_id = "rig/" + "/".join(match.groups())
        spans.append(match.span())
        if mantra_id in MANTRA_TEXTS:
            found.append(mantra_id)
            groups.append((mantra_id,))
        else:
            groups.append(())
            unresolved.append(mantra_id)
    return References(
        mantra_ids=tuple(dict.fromkeys(found)),
        spans=tuple(spans),
        groups=tuple(groups),
        unresolved=tuple(unresolved),
    )


def mantra_texts(mantra_ids: Sequence[str]) -> dict[str, InventedMantra]:
    """Session A's read of the named mantras' stored texts, over the invented ones."""
    return {m: InventedMantra(*MANTRA_TEXTS[m]) for m in mantra_ids if m in MANTRA_TEXTS}


def named_services() -> Any:
    """The twenty's services with the invented library, the reference finder and the stored
    texts, for the named-mantra cases only: with them the twenty's requests would change."""
    return replace(
        services(), library=InventedLibrary(), find_references=find_named, mantra_texts=mantra_texts
    )


async def _events(
    question: str,
    request_id: str,
    svc: Any,
    *,
    detailed: bool = False,
    earlier: Sequence[Any] = (),
) -> AsyncIterator[Any]:
    from vedic.answer.pipeline import answer_question

    async for event in answer_question(
        question, request_id=request_id, services=svc, earlier=earlier, detailed=detailed
    ):
        yield event


@contextmanager
def _watch_routes(into: list[str]) -> Iterator[None]:
    """Note the route of each understand step while it lasts, as the understand step gave it.
    It only watches: the pipeline gets the understand step's result unchanged."""
    from vedic.answer import pipeline

    step = "understand"  # the name the pipeline calls the step by
    real = vars(pipeline)[step]

    async def watched(*args: Any, **kwargs: Any) -> Any:
        understood = await real(*args, **kwargs)
        into.append(str(understood.understanding.route))
        return understood

    setattr(pipeline, step, watched)
    try:
        yield
    finally:
        setattr(pipeline, step, real)


async def _plain_turn(qid: str, question: str, svc: Any) -> tuple[tuple[Any, ...], bool]:
    """The plain answer a detailed-answer button sits under: the earlier turns the API then
    passes, and whether the page offers the button under it.

    The API keeps the turn at `done` (api/app.py): the fixed text, or the shown sentences
    joined, a question back counting as shown; after an error it keeps none. The page offers
    the button only under a finished answer, answered or partial, with sentences and no parts,
    list or passages (canAskDetailed, X on #210)."""
    from vedic.answer.understand import Turn

    shown: list[str] = []
    sentences = parts = others = 0
    turns: tuple[Any, ...] = ()
    decision = None
    async for event in _events(question, f"gate-{qid}-plain", svc):
        if event.kind == "sentence" and event.sentence is not None:
            shown.append(event.sentence.text)
            sentences += 1
        elif event.kind == "clarify" and event.clarify is not None:
            shown.append(event.clarify.question)
        elif event.kind == "part":
            parts += 1
        elif event.kind in ("list", "passages"):
            others += 1
        elif event.kind == "done":
            turns = (Turn(question=question, answer=event.fixed_text or " ".join(shown)),)
            decision = str(event.decision) if event.decision is not None else None
    button = (
        bool(turns)
        and decision in ("answered", "partial")
        and sentences > 0
        and not parts
        and not others
    )
    return turns, button


async def _outcome(
    qid: str,
    question: str,
    svc: Any,
    *,
    detailed: bool = False,
    earlier: Sequence[Any] = (),
    button: bool | None = None,
) -> Outcome:
    shown = wrong = inexact = unchecked = 0
    gap_round = False
    shown_parts = 0
    line: tuple[str, ...] = ()
    record: Any = None
    routes: list[str] = []
    with _watch_routes(routes):
        async for event in _events(
            question, f"gate-{qid}", svc, detailed=detailed, earlier=earlier
        ):
            if event.kind == "sentence" and event.sentence is not None:
                shown += 1
                wrong += not event.sentence.checks.id_ok
                inexact += not event.sentence.checks.span_ok
                unchecked += str(event.sentence.checks.support) == "not_checked"
            elif event.kind == "stage" and event.stage is not None and event.stage.stage == "gap":
                gap_round = True
            elif event.kind == "part":
                shown_parts += 1
            elif event.kind == "mantra":
                line = tuple(m.mantra_id for m in event.mantras or ())
            elif event.kind in ("done", "error"):
                record = event.record
    data = record.model_dump(mode="json") if record is not None else {}
    deep = None
    if data.get("deep_parts") is not None:
        deep = DeepOutcome(
            parts=data["deep_parts"],
            shown_parts=shown_parts,
            mantras=tuple(data.get("deep_mantras") or ()),
            gap_round=gap_round,
            gap_reported=bool(data.get("gap_reported")),
            deep_check=data.get("deep_check"),
            understood_route=routes[-1] if routes else None,
            button=button,
        )
    return Outcome(
        qid=qid,
        decision=data.get("decision"),
        route=data.get("route"),
        sentences=shown,
        references=tuple(data.get("references", ())),
        wrong_references=wrong,
        inexact_quotes=inexact,
        error=data.get("error") if record is not None else "no_record",
        support=dict(data.get("support") or {}),
        dropped=dict(data.get("dropped") or {}),
        not_checked=unchecked,
        mantra_line=line,
        deep=deep,
    )


DeepCase = tuple[str, str, bool]


def kept_deep(path: Path = EXPECTED) -> tuple[DeepCase, ...]:
    """The deep cases whose outcomes are kept. A new case joins the gate once it is recorded,
    so a replay never asks for a reply that was not recorded."""
    kept = {o.qid for o in load_expected(path)} if path.is_file() else set()
    return tuple(case for case in DEEP_QUESTIONS if case[0] in kept)


def kept_named(path: Path = EXPECTED) -> tuple[tuple[str, str], ...]:
    """The named-mantra cases whose outcomes are kept: as the deep ones, a case joins the gate
    once it is recorded."""
    kept = {o.qid for o in load_expected(path)} if path.is_file() else set()
    return tuple(case for case in NAMED_QUESTIONS if case[0] in kept)


async def run_gate(
    questions: Sequence[tuple[str, str]] | None = None,
    deep_questions: Sequence[DeepCase] | None = None,
) -> list[Outcome]:
    """Every question once, in order, with the gateway in its current mode: the twenty with
    their services and the named-mantra cases with theirs, then the deep cases with theirs.
    None: the twenty and the kept named cases, and the kept deep ones."""
    asked = [*QUESTIONS, *kept_named()] if questions is None else questions
    deep = kept_deep() if deep_questions is None else deep_questions
    out: list[Outcome] = []
    svc = services()
    named = named_services() if any(qid in NAMED_IDS for qid, _ in asked) else svc
    for qid, question in asked:
        out.append(await _outcome(qid, question, named if qid in NAMED_IDS else svc))
    if deep:
        svc = deep_services()
        for qid, question, detailed in deep:
            if not detailed:
                out.append(await _outcome(qid, question, svc))
            else:
                earlier, button = await _plain_turn(qid, question, svc)
                out.append(
                    await _outcome(
                        qid, question, svc, detailed=True, earlier=earlier, button=button
                    )
                )
            if qid in NO_TIME:
                out.append(await _twin(NO_TIME[qid], question))
    return out


async def _twin(qid: str, question: str) -> Outcome:
    """A no-time twin, always replayed from the recordings its case just used or kept: in
    record mode its calls would ask the models again under the case's keys."""
    from vedic.llm.recording import recordings_dir

    with _gateway("replay", recordings_dir()):
        return await _outcome(qid, question, deep_services(no_time=True))


def write_expected(outcomes: Sequence[Outcome], path: Path = EXPECTED) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [_row(o) for o in outcomes]
    path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def _row(outcome: Outcome) -> dict[str, Any]:
    row = outcome.model_dump(mode="json")
    if outcome.deep is None:
        del row["deep"]  # a question off the deep path is kept as before the deep cases
    if not outcome.mantra_line:
        del row["mantra_line"]  # a question with no mantra line is kept as before M1
    return row


def load_expected(path: Path = EXPECTED) -> list[Outcome]:
    return [Outcome.model_validate(row) for row in json.loads(path.read_text(encoding="utf-8"))]


def differences(expected: Sequence[Outcome], got: Sequence[Outcome]) -> list[str]:
    """One line per question whose outcome changed: its ID and the fields, no text."""
    lines = []
    kept = {o.qid: o for o in expected}
    for o in got:
        before = kept.get(o.qid)
        if before is None:
            lines.append(f"{o.qid}: not in the kept outcomes")
            continue
        changed = [
            name
            for name in (
                "decision",
                "route",
                "sentences",
                "references",
                "wrong_references",
                "inexact_quotes",
                "error",
                "support",
                "dropped",
                "not_checked",
                "mantra_line",
                "deep",
            )
            if getattr(before, name) != getattr(o, name)
        ]
        if changed:
            lines.append(f"{o.qid}: {', '.join(changed)} changed")
    return lines


def problems(outcomes: Sequence[Outcome]) -> list[str]:
    """What must hold whatever was recorded: no failed citation check and no error, and each
    deep case on the path it stands for."""
    deep_cases = {qid: detailed for qid, _, detailed in DEEP_QUESTIONS}
    deep_cases |= {twin: False for twin in NO_TIME.values()}
    out = []
    for o in outcomes:
        if o.wrong_references or o.inexact_quotes:
            out.append(f"{o.qid}: a shown sentence failed the code's citation checks")
        if o.error:
            out.append(f"{o.qid}: the pipeline ended with an error ({o.error})")
        if o.not_checked:
            out.append(f"{o.qid}: {o.not_checked} shown sentences were not support-checked")
        if o.qid in NAMED_IDS and not o.mantra_line:
            out.append(f"{o.qid}: a named-mantra case with no mantra line above its answer")
        if o.qid not in deep_cases:
            continue
        if o.deep is None:
            out.append(f"{o.qid}: a deep case that never reached the deep path")
            continue
        if o.qid in NO_TIME.values() and o.deep.gap_round:
            out.append(f"{o.qid}: a no-time twin that ran the gap round")
        if 0 < o.deep.shown_parts < o.deep.parts and not (
            o.decision == "partial" and o.deep.gap_reported
        ):
            # C's 37bc0b9: a part with nothing to show makes the answer partial and counts as a
            # gap, checked on every recording, so a recording or an --update cannot keep it else
            out.append(
                f"{o.qid}: {o.deep.shown_parts} of {o.deep.parts} parts shown, yet {o.decision} "
                f"with gap_reported {o.deep.gap_reported}"
            )
        if deep_cases[o.qid] and not o.deep.button:
            out.append(f"{o.qid}: the page offers no detailed button under its plain answer")
        if deep_cases[o.qid] and o.deep.understood_route != "specific":
            out.append(
                f"{o.qid}: the understand step gave {o.deep.understood_route}, so the detailed "
                "button's switch to the deep path never ran"
            )
    return out


def adopt(fresh: Path, recordings: Path) -> tuple[list[str], list[str]]:
    """Copy the new recordings from `fresh` into `recordings`. A key that is already kept is
    never replaced: (added, refused), refused being the kept keys whose new reply differs."""
    added: list[str] = []
    refused: list[str] = []
    recordings.mkdir(parents=True, exist_ok=True)
    for path in sorted(fresh.glob("*.json")):
        kept = recordings / path.name
        if not kept.exists():
            shutil.copyfile(path, kept)
            added.append(path.name)
        elif kept.read_bytes() != path.read_bytes():
            refused.append(path.name)
    return added, refused


@contextmanager
def _gateway(mode: str, directory: Path) -> Iterator[None]:
    from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV

    before = {name: os.environ.get(name) for name in (MODE_ENV, RECORDINGS_ENV)}
    os.environ[MODE_ENV] = mode
    os.environ[RECORDINGS_ENV] = str(directory)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def chosen(
    names: Sequence[str], expected: Path = EXPECTED
) -> tuple[list[tuple[str, str]], list[DeepCase]]:
    """The cases named, the twenty's and the deep ones, in the gate's order. A case whose
    outcome is kept already is refused: recorded alone with new requests, its kept row would
    move with nothing to stop it (X on #210). Recording a kept case again is plain --record's."""
    twins = sorted(set(names) & set(NO_TIME.values()))
    if twins:
        cases = [case for case, twin in NO_TIME.items() if twin in twins]
        raise ValueError(
            f"{', '.join(twins)} replays from {', '.join(cases)}'s recordings and is never "
            "recorded itself: name its case"
        )
    every = {q[0] for q in (*QUESTIONS, *NAMED_QUESTIONS, *DEEP_QUESTIONS)}
    unknown = sorted(set(names) - every)
    if unknown:
        raise ValueError(f"no such case in the gate: {', '.join(unknown)}")
    kept = {o.qid for o in load_expected(expected)} if expected.is_file() else set()
    again = sorted(set(names) & kept)
    if again:
        raise ValueError(
            f"kept already: {', '.join(again)}; --only records a new case, and plain --record "
            "records every case again"
        )
    wanted = set(names)
    normal = [q for q in (*QUESTIONS, *NAMED_QUESTIONS) if q[0] in wanted]
    return normal, [q for q in DEEP_QUESTIONS if q[0] in wanted]


@dataclass(frozen=True)
class Recorded:
    """What `record_only` did: every outcome as replayed, the recordings it added, and why it
    kept nothing (empty when it kept the new recordings and outcomes)."""

    outcomes: list[Outcome]
    added: list[str]
    trouble: list[str]


def record_only(
    names: Sequence[str], *, recordings: Path = RECORDINGS, expected: Path = EXPECTED
) -> Recorded:
    """Record the named cases alone, from the real models, and keep them only if nothing kept
    changes: their recordings are added beside the kept ones, never in their place, and every
    case is then replayed. The new recordings and outcomes are kept only when the cases not
    named replay as kept, the named ones replay as recorded, and nothing is a problem."""
    normal, deep = chosen(names, expected)
    kept = load_expected(expected) if expected.is_file() else []
    named = {q[0] for q in normal} | {q[0] for q in deep}
    named |= {NO_TIME[qid] for qid in named if qid in NO_TIME}  # a twin goes with its case
    kept_ids = {o.qid for o in kept}
    joined = [q for q in DEEP_QUESTIONS if q[0] in named or q[0] in kept_ids]
    asked = [*QUESTIONS, *(q for q in NAMED_QUESTIONS if q[0] in named or q[0] in kept_ids)]
    with tempfile.TemporaryDirectory() as fresh_dir, tempfile.TemporaryDirectory() as both_dir:
        fresh, both = Path(fresh_dir), Path(both_dir)
        with _gateway("record", fresh):
            recorded = asyncio.run(run_gate(normal, deep))
        for path in recordings.glob("*.json"):
            shutil.copyfile(path, both / path.name)
        added, refused = adopt(fresh, both)
        with _gateway("replay", both):
            outcomes = asyncio.run(run_gate(asked, joined))
        trouble = [f"{key}: a kept recording, not replaced" for key in refused]
        trouble += problems(outcomes)
        others = [o for o in outcomes if o.qid not in named]
        again = [o for o in outcomes if o.qid in named]
        trouble += [f"not named, {line}" for line in differences(kept, others)]
        trouble += [f"replayed, {line}" for line in differences(recorded, again)]
        if not trouble:
            adopt(fresh, recordings)
            write_expected(outcomes, expected)
    return Recorded(outcomes=outcomes, added=[] if trouble else added, trouble=trouble)
