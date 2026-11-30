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
half a US dollar, and look at the new outcomes before keeping them.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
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
# g10 is kept as the understand step routed it when recorded (out of scope), which is a miss of
# that step and not the target: the gate guards the code against change, not the models.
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
    ("g11", "Where does the river carry the village's offerings?"),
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


_WORD = re.compile(r"[a-z]+")
_STOP = frozenset(
    [
        "the", "a", "an", "of", "in", "is", "to", "and", "what", "who", "how", "why", "which",
        "do", "does", "are", "on", "at", "by", "be", "it", "its", "this", "that", "with",
        "from", "for", "as", "invented", "teaching", "commentary", "commentaries", "say", "says",
    ]
)  # fmt: skip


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


def services() -> Any:
    from vedic.answer.pipeline import Services
    from vedic.search.select import HaikuSelector

    return Services(retriever=InventedRetriever(), selector=HaikuSelector(), works=works)


async def _events(question: str, request_id: str, svc: Any) -> AsyncIterator[Any]:
    from vedic.answer.pipeline import answer_question

    async for event in answer_question(question, request_id=request_id, services=svc):
        yield event


async def run_gate(questions: Sequence[tuple[str, str]] = QUESTIONS) -> list[Outcome]:
    """Every question once, in order, with the gateway in its current mode."""
    svc = services()
    out: list[Outcome] = []
    for qid, question in questions:
        shown = wrong = inexact = unchecked = 0
        record: Any = None
        async for event in _events(question, f"gate-{qid}", svc):
            if event.kind == "sentence" and event.sentence is not None:
                shown += 1
                wrong += not event.sentence.checks.id_ok
                inexact += not event.sentence.checks.span_ok
                unchecked += str(event.sentence.checks.support) == "not_checked"
            elif event.kind in ("done", "error"):
                record = event.record
        data = record.model_dump(mode="json") if record is not None else {}
        out.append(
            Outcome(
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
            )
        )
    return out


def write_expected(outcomes: Sequence[Outcome], path: Path = EXPECTED) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [o.model_dump(mode="json") for o in outcomes]
    path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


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
            )
            if getattr(before, name) != getattr(o, name)
        ]
        if changed:
            lines.append(f"{o.qid}: {', '.join(changed)} changed")
    return lines


def problems(outcomes: Sequence[Outcome]) -> list[str]:
    """What must hold whatever was recorded: no failed citation check and no error."""
    out = []
    for o in outcomes:
        if o.wrong_references or o.inexact_quotes:
            out.append(f"{o.qid}: a shown sentence failed the code's citation checks")
        if o.error:
            out.append(f"{o.qid}: the pipeline ended with an error ({o.error})")
        if o.not_checked:
            out.append(f"{o.qid}: {o.not_checked} shown sentences were not support-checked")
    return out
