"""`check-v0` (task D2.10, decision D-55): does session C's support check pass true answer points
and catch broken ones?

A point is one shown sentence of a real answer with the passages it cites. Code breaks a copy
of each true point in one of three ways, so the set holds as many broken points as true ones:

    as_written      the sentence and its citations as the run showed them: expect supported
    same_answer     the sentence with the citations of another sentence of the same answer,
                    which cite other text: the hard case, a near miss
    other_passage   the sentence with the citations of a sentence from another question
    other_sentence  the citations with the sentence of another question

A donor from another question is taken in the same reply language when there is one, so the
check cannot catch a broken point by its language alone. Every broken form claims something
the cited text may not say: expect `partly` or `not_supported`. People confirm the points on
a sheet before the numbers are trusted (#61): a run whose support check was off gives them
every sentence that passed the code checks, and the sheet decides which are true.

    uv run vedic eval check-build --run <run> --max-usd 0     points from a live run's answers
    uv run vedic eval check --max-usd <dollars>               the support check on every point

The mark is 90% on both sides. Points quote the library, so they live in
../vedic-local/evalsets/check-v0, never in Git. The report holds IDs and counts only.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vedic.contracts.models import Sentence, SentenceChecks, Support
from vedic.core.config import get_settings

SET_NAME = "check-v0"
POINTS_FILE = "points.jsonl"
SHEET_FILE = "sheet.csv"
MARK = 0.90
HOWS = ("as_written", "same_answer", "other_passage", "other_sentence")
BROKEN = ("same_answer", "other_passage", "other_sentence")
CAUGHT = (Support.PARTLY, Support.NOT_SUPPORTED)
SHEET_COLUMNS = ("pid", "how", "expected", "sentence", "cited_text", "confirmed", "note")
CONFIRMED = {"yes": True, "no": False}
# A support check is one Haiku call of about 1,000 tokens. The ceiling per point is set well
# above the call log's figures for C's checks (about $0.00005 each) until a run measures it.
USD_PER_POINT = 0.0005
TOKENS_PER_POINT = 1_500
CHECK_TIME_S = 30.0  # the eval measures the verdict, not the product's 4-second limit

How = Literal["as_written", "same_answer", "other_passage", "other_sentence"]
# (sentence, passage titles) -> the verdict of session C's support check
Checker = Callable[[Sentence, Mapping[str, str]], Awaitable[Support]]


class Point(BaseModel):
    """One sentence with its citations, and what the support check should say about it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pid: str
    run_id: str
    qid: str
    how: How
    expected: Literal["supported", "not_supported"]
    sentence: Sentence
    titles: dict[str, str]
    language: str = ""  # the reply language of the answer it came from
    source_pid: str = ""  # for a broken point, the true point it was made from


class Checked(BaseModel):
    model_config = ConfigDict(frozen=True)

    pid: str
    how: str
    expected: str
    verdict: str


def set_dir() -> Path:
    return get_settings().local_dir / "evalsets" / SET_NAME


def _order(value: str) -> str:
    return hashlib.sha256(f"{SET_NAME}|{value}".encode()).hexdigest()


def _fresh(sentence: Sentence) -> Sentence:
    """The sentence without the run's checks, so nothing of the old verdict travels."""
    return sentence.model_copy(update={"checks": SentenceChecks()})


def true_points(
    run_id: str,
    answers: Sequence[Any],
    titles: Mapping[str, str],
    languages: Mapping[str, str] | None = None,
) -> list[Point]:
    """Every shown sentence that passed the source and exact-quote checks and cites a passage.
    `answers` are the run's `runner.Answered` rows; `languages` gives each question's reply
    language, from the run's traces."""
    points: list[Point] = []
    for answer in answers:
        for number, sentence in enumerate(answer.sentences, 1):
            if not sentence.citations or not (sentence.checks.id_ok and sentence.checks.span_ok):
                continue
            cited = {c.passage_id for c in sentence.citations}
            points.append(
                Point(
                    pid=f"{answer.qid}.{number}",
                    run_id=run_id,
                    qid=answer.qid,
                    how="as_written",
                    expected="supported",
                    sentence=_fresh(sentence),
                    titles={p: titles.get(p, "") for p in sorted(cited)},
                    language=(languages or {}).get(answer.qid, ""),
                )
            )
    return points


def _cites(point: Point) -> tuple[tuple[str, int, int], ...]:
    return tuple((c.passage_id, c.start_block, c.end_block) for c in point.sentence.citations)


def _donor(point: Point, ordered: Sequence[Point], how: How) -> Point | None:
    """The point to take citations or a sentence from. For `same_answer`, another sentence of
    the same answer that cites other text. Otherwise a point of another question, in the same
    reply language when there is one. The first in the fixed order after `point`."""
    at = ordered.index(point)
    rest = [*ordered[at + 1 :], *ordered[:at]]
    if how == "same_answer":
        return next((d for d in rest if d.qid == point.qid and _cites(d) != _cites(point)), None)
    others = [d for d in rest if d.qid != point.qid]
    pool = [d for d in others if d.language == point.language] or others
    return pool[0] if pool else None


def broken_points(truths: Sequence[Point]) -> list[Point]:
    """One broken copy of each true point, its kind chosen by a hash. A point whose answer has
    no other sentence citing other text is broken with another question's citations instead."""
    ordered = sorted(truths, key=lambda p: _order(p.pid))
    broken: list[Point] = []
    for point in ordered:
        how: How = BROKEN[int(_order(f"how|{point.pid}")[:8], 16) % len(BROKEN)]  # type: ignore[assignment]
        donor = _donor(point, ordered, how)
        if donor is None and how == "same_answer":
            how = "other_passage"
            donor = _donor(point, ordered, how)
        if donor is None:
            continue
        if how == "other_sentence":
            sentence = point.sentence.model_copy(update={"text": donor.sentence.text})
            titles = point.titles
        else:
            sentence = point.sentence.model_copy(update={"citations": donor.sentence.citations})
            titles = donor.titles
        broken.append(
            Point(
                pid=f"{point.pid}.x",
                run_id=point.run_id,
                qid=point.qid,
                how=how,
                expected="not_supported",
                sentence=sentence,
                titles=dict(titles),
                language=point.language,
                source_pid=point.pid,
            )
        )
    return broken


def build(
    run_id: str,
    answers: Sequence[Any],
    titles: Mapping[str, str],
    languages: Mapping[str, str] | None = None,
) -> list[Point]:
    truths = true_points(run_id, answers, titles, languages)
    return sorted([*truths, *broken_points(truths)], key=lambda p: _order(p.pid))


def write_points(points: Sequence[Point], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(p.model_dump_json() + "\n" for p in points), encoding="utf-8")


def load_points(path: Path) -> list[Point]:
    with path.open(encoding="utf-8") as handle:
        return [Point.model_validate_json(line) for line in handle if line.strip()]


def write_sheet(points: Sequence[Point], path: Path) -> None:
    """The points for people to confirm: `confirmed` yes when the expected verdict is right."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(SHEET_COLUMNS)
        for p in points:
            cited = "\n---\n".join(c.cited_text for c in p.sentence.citations)
            writer.writerow([p.pid, p.how, p.expected, p.sentence.text, cited, "", ""])


def read_confirmed(path: Path) -> dict[str, bool]:
    """The points people marked, pid -> whether the expected verdict is right."""
    marked: dict[str, bool] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            value = (row.get("confirmed") or "").strip().lower()
            if value in CONFIRMED:
                marked[row["pid"]] = CONFIRMED[value]
    return marked


def apply_marks(points: Sequence[Point], marks: Mapping[str, bool]) -> list[Point]:
    """The points people marked, with what they said. `yes` keeps the expected verdict. `no`
    turns it round: a true point marked no is a real error of the writer, expected to fail,
    and a broken copy marked no in fact holds, expected to pass. Unmarked points are left out."""
    flipped: dict[str, Literal["supported", "not_supported"]] = {
        "supported": "not_supported",
        "not_supported": "supported",
    }
    return [
        p if marks[p.pid] else p.model_copy(update={"expected": flipped[p.expected]})
        for p in points
        if p.pid in marks
    ]


async def check_points(
    points: Sequence[Point], checker: Checker, *, at_once: int = 4
) -> list[Checked]:
    """The support check on every point, a few at a time, in the points' order."""
    gate = asyncio.Semaphore(at_once)

    async def one(point: Point) -> Checked:
        async with gate:
            verdict = await checker(point.sentence, point.titles)
        return Checked(pid=point.pid, how=point.how, expected=point.expected, verdict=verdict)

    return list(await asyncio.gather(*(one(p) for p in points)))


def _share(hits: Sequence[bool]) -> float | None:
    return round(sum(hits) / len(hits), 4) if hits else None


def report(results: Sequence[Checked]) -> dict[str, Any]:
    """How often the points expected to pass do pass, and the points expected to fail are
    caught. A true point that a person marked as wrong is a real error of the writer: it is
    expected to fail and counts with the broken ones (`writer_errors`). A point the check did
    not finish counts in neither share and is listed."""
    finished = [r for r in results if r.verdict != Support.NOT_CHECKED]

    def right(r: Checked) -> bool:
        return r.verdict == Support.SUPPORTED if r.expected == "supported" else r.verdict in CAUGHT

    passed = _share([right(r) for r in finished if r.expected == "supported"])
    caught = _share([right(r) for r in finished if r.expected == "not_supported"])
    by_how: dict[str, Any] = {}
    for how in HOWS:
        part = [r for r in finished if r.how == how]
        by_how[how] = {
            "n": len(part),
            "share": _share([right(r) for r in part]),  # verdicts as expected
            "verdicts": {
                v: sum(r.verdict == v for r in part) for v in sorted({r.verdict for r in part})
            },
        }
    return {
        "n": len(results),
        "not_checked": [r.pid for r in results if r.verdict == Support.NOT_CHECKED],
        "true_passed": passed,
        "broken_caught": caught,
        "writer_errors": sum(
            r.how == "as_written" and r.expected == "not_supported" for r in results
        ),
        "mark": MARK,
        "met": None if passed is None or caught is None else passed >= MARK and caught >= MARK,
        "by_how": by_how,
        "wrong": [r.pid for r in finished if not right(r)],
    }
