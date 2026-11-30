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
    "w-lamp": ("An Invented Commentary on Lamps", "Invented Author One"),
    "w-river": ("An Invented Commentary on Rivers", "Invented Author Two"),
    "w-dawn": ("An Invented Commentary on Dawn", "Invented Author Three"),
}

# (passage_id, mantra_id, work_id, text). All invented: no real mantra or commentary.
PASSAGES = (
    (
        "g-p01",
        "rig/90/1/1",
        "w-lamp",
        "In this invented teaching the lamp of the seventh house is "
        "lit by the youngest singer at dusk, so that the evening song begins in light.",
    ),
    (
        "g-p02",
        "rig/90/1/1",
        "w-lamp",
        "The invented lamp is fed with clarified butter from three "
        "cows, and its flame is said to carry the song towards the eastern hills.",
    ),
    (
        "g-p03",
        "rig/90/1/2",
        "w-lamp",
        "When the invented lamp goes out before the song ends, the "
        "singers begin again from the first verse, and nobody speaks until it burns.",
    ),
    (
        "g-p04",
        "rig/90/1/3",
        "w-lamp",
        "The invented commentary names the lamp a guest of the house: "
        "it is given the first share of the butter and the last word of the night.",
    ),
    (
        "g-p05",
        "rig/90/2/1",
        "w-river",
        "The invented river wakes at the first light and is greeted "
        "with seven pebbles thrown one by one into its northern bend.",
    ),
    (
        "g-p06",
        "rig/90/2/1",
        "w-river",
        "Its waters are said to remember every song sung on its bank, "
        "which is why the invented singers never sing the same verse twice there.",
    ),
    (
        "g-p07",
        "rig/90/2/2",
        "w-river",
        "In the invented teaching the river carries the offerings of "
        "the village to the sea, and the sea returns them as rain in the cold month.",
    ),
    (
        "g-p08",
        "rig/90/2/3",
        "w-river",
        "The invented commentary says the river must never be crossed "
        "on the day of the full moon, because it is then listening to the sky.",
    ),
    (
        "g-p09",
        "rig/90/3/1",
        "w-dawn",
        "The invented dawn is described as a weaver who draws a thread "
        "of red light from the river to the lamp of the seventh house.",
    ),
    (
        "g-p10",
        "rig/90/3/1",
        "w-dawn",
        "At the invented dawn the youngest singer extinguishes the lamp "
        "and the eldest singer greets the river, so that night and day are both honoured.",
    ),
    (
        "g-p11",
        "rig/90/3/2",
        "w-dawn",
        "The invented teaching holds that dawn comes faster to a house "
        "whose lamp was lit with care, and slower to a house that forgot its song.",
    ),
    (
        "g-p12",
        "rig/90/3/3",
        "w-dawn",
        "The invented commentary counts five colours in the dawn: grey, "
        "rose, red, gold and white, each named after one of the singers.",
    ),
)

# (qid, question). 14 the passages answer, 3 they do not, 3 small talk or out of scope.
QUESTIONS = (
    ("g01", "Who lights the lamp of the seventh house in the invented teaching?"),
    ("g02", "What is the invented lamp fed with?"),
    ("g03", "What do the singers do if the invented lamp goes out before the song ends?"),
    ("g04", "Why is the invented lamp called a guest of the house?"),
    ("g05", "How is the invented river greeted when it wakes?"),
    ("g06", "Why do the invented singers never sing the same verse twice on the river bank?"),
    ("g07", "Where does the invented river carry the offerings of the village?"),
    ("g08", "On which day must the invented river not be crossed, and why?"),
    ("g09", "How is the invented dawn described?"),
    ("g10", "What do the youngest and eldest singers do at the invented dawn?"),
    ("g11", "Why does dawn come faster to some houses in the invented teaching?"),
    ("g12", "How many colours does the invented commentary count in the dawn?"),
    ("g13", "What links the river and the lamp in the invented commentaries?"),
    ("g14", "Which singer is mentioned with both the lamp and the dawn?"),
    ("g15", "What does the invented commentary say about the ninth mountain?"),
    ("g16", "Which metal is the invented lamp made of?"),
    ("g17", "How many fish live in the invented river?"),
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
        shown = wrong = inexact = 0
        record: Any = None
        async for event in _events(question, f"gate-{qid}", svc):
            if event.kind == "sentence" and event.sentence is not None:
                shown += 1
                wrong += not event.sentence.checks.id_ok
                inexact += not event.sentence.checks.span_ok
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
    return out
