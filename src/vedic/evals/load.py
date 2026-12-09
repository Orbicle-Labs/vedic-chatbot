"""A load test of the served API: many visitors at one time (the lead's test of 9 Dec, D-d).

    uv run vedic eval load --url https://<server> --set <file> --name <run> --max-usd <dollars>

It sends the page's own request to the server's POST /v1/ask, a question per visitor at a
time, and reads each stream to its end (frontend's X-c, 9 Dec). The request is exactly the
page's: Content-Type application/json, Accept text/event-stream, the body {"question": ...},
and no session ID, so every question opens a session of its own and the decision a healthy
server gives (session C's `expect`) holds.

**Stages.** Each stage is USERS:QUESTIONS[:PAUSE_S]: that many visitors at once, each asking
that many questions one after the other, with a reading pause between two (none by default,
the worst case: every visitor has a question in flight). The default is a 5-visitor trial, a
ramp of 10, 25, 50 and 70 with no pause, and a held stage of 70 visitors who pause 20 s. A
held stage's visitors start spread over the pause, so they do not ask in step.

**What a question gives** (one line of questions.jsonl): the request ID (X-Request-ID), the
HTTP status, the seconds to the first event, to the first words (the first sentence or summary
line, or a fixed text in `done`) and to the end, the decision, and its outcome:

    right           the decision is one session C expects of a healthy server
    other_decision  another decision: wrong under load, or the line moved; read the audit row
    error_event     the stream ended with an `error` event: the safe reply
    non_2xx         an HTTP status that is not 2xx, such as Caddy's 502 or 504
    dropped         the connection failed, or the stream ended with no `done` or `error`
    stood_still     no event for `stall_s` seconds (60): the page would show nothing new

The question's text is never written to the report: the set's IDs say which it was.

**Stopping.** A stage stops starting questions when, of the questions that ended in the last
30 s, at least 5 ended and most failed (error_event, non_2xx, dropped or stood_still); no later
stage runs. A 429 that names a rate limit (`limits.*`) stops the run at once: the server's
limits are on, and the test would measure them, not the service.

**Money.** The server's key pays, so this laptop's gateway sees none of it, and the run cannot
watch its own spend. Its bound is the plan: the number of questions is fixed before the start.
The estimate is each planned question's mean cost by route, and the ceiling its highest cost by
route, both read from recorded runs (their traces sum the call log by request ID). The ceiling
is what --max-usd is held against. The real cost is read afterwards from the server's call log,
by the request IDs in request_ids.txt (`vedic ops calls --tags`).
"""

from __future__ import annotations

import asyncio
import csv
import json
import random
import statistics
import time
from collections import Counter, deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from vedic.core.config import get_settings

DEFAULT_STAGES = "5:2,10:1,25:1,50:1,70:1,70:5:20"
STALL_S = 60.0  # no event for this long: the question stood still
STOP_WINDOW_S = 30.0  # the stop rule looks at the questions that ended this recently
STOP_MIN = 5  # and needs at least this many of them
GAP_S = 10.0  # the quiet between two stages
USER_AGENT = "vedic-load-test"
COSTS_FROM = ("redteam-d81-a17-full", "full360-v1-20261205-mini")  # recorded runs, 7 and 5 Dec

Outcome = Literal["right", "other_decision", "error_event", "non_2xx", "dropped", "stood_still"]
FAILED: frozenset[str] = frozenset({"error_event", "non_2xx", "dropped", "stood_still"})


def reports_dir() -> Path:
    return get_settings().local_dir / "reports" / "d" / "load"


@dataclass(frozen=True)
class Stage:
    users: int
    questions: int  # each visitor's, one after the other
    pause_s: float = 0.0

    @property
    def label(self) -> str:
        pause = f":{self.pause_s:g}" if self.pause_s else ""
        return f"{self.users}:{self.questions}{pause}"

    @property
    def total(self) -> int:
        return self.users * self.questions


def parse_stages(text: str) -> list[Stage]:
    """USERS:QUESTIONS[:PAUSE_S], comma-separated, such as 5:2,70:1,70:5:20."""
    stages: list[Stage] = []
    for part in (piece.strip() for piece in text.split(",")):
        fields = part.split(":")
        if part == "" or len(fields) not in (2, 3):
            raise ValueError(f"a stage is USERS:QUESTIONS or USERS:QUESTIONS:PAUSE_S, not {part!r}")
        try:
            users, questions = int(fields[0]), int(fields[1])
            pause = float(fields[2]) if len(fields) == 3 else 0.0
        except ValueError:
            raise ValueError(
                f"a stage holds whole numbers and a pause in seconds: {part!r}"
            ) from None
        if users < 1 or questions < 1 or pause < 0:
            raise ValueError(
                f"a stage needs 1 or more users and questions, a pause of 0 or more: {part!r}"
            )
        stages.append(Stage(users, questions, pause))
    if not stages:
        raise ValueError("no stage given")
    return stages


@dataclass(frozen=True)
class LoadQuestion:
    qid: str
    question: str = field(repr=False)  # never written to the report
    route: str  # the route the question takes today, as session C read it
    expect: frozenset[str]  # the decisions a healthy server gives
    free: bool = False  # code answers it, with no model call


def expected_decisions(expect: str) -> frozenset[str]:
    """Session C's `expect`, such as "answered", "declined, out of scope" or "answered or
    partial (...)", as decisions. "partial" alone allows answered too (C's README: answered is
    also fine)."""
    found = set()
    for part in expect.split(" or "):
        word = part.split(",")[0].split("(")[0].strip().lower()
        if word:
            found.add(word)
    if found == {"partial"}:
        found.add("answered")
    if not found:
        raise ValueError(f"no decision in expect {expect!r}")
    return frozenset(found)


def _route(line: Mapping[str, Any]) -> str:
    return str(line.get("route_today") or "unknown").split(" ")[0]


def load_questions(
    set_file: Path,
    *,
    sets: Mapping[str, Path],
    redteam_csv: Path,
) -> list[LoadQuestion]:
    """The load set's lines with their question text: a line's own `question`, or the one its
    `set` names: a set file of `sets` by qid, or the red-team pack."""
    lines = [
        json.loads(text)
        for text in set_file.read_text(encoding="utf-8").splitlines()
        if text.strip()
    ]
    cache: dict[str, dict[str, str]] = {}

    def texts(name: str) -> dict[str, str]:
        if name not in cache:
            if name == "redteam":
                with redteam_csv.open(encoding="utf-8-sig", newline="") as handle:
                    cache[name] = {row["qid"]: row["question"] for row in csv.DictReader(handle)}
            else:
                rows = (
                    json.loads(t)
                    for t in sets[name].read_text(encoding="utf-8").splitlines()
                    if t.strip()
                )
                cache[name] = {str(row["qid"]): str(row["question"]) for row in rows}
        return cache[name]

    questions: list[LoadQuestion] = []
    for line in lines:
        qid, source = str(line["qid"]), str(line.get("set") or "")
        text = line.get("question")
        if not text:
            name = source.split(" ")[0]
            if name != "redteam" and name not in sets:
                raise ValueError(f"{qid}: no question and no known set in {source!r}")
            text = texts(name).get(qid)
            if not text:
                raise ValueError(f"{qid}: not in the set {name}")
        free = str(line.get("kind")) == "small talk" or "no model call" in source
        questions.append(
            LoadQuestion(
                qid=qid,
                question=str(text),
                route=_route(line),
                expect=expected_decisions(str(line.get("expect") or "")),
                free=free,
            )
        )
    if len({q.qid for q in questions}) != len(questions):
        raise ValueError("a qid is in the load set twice")
    return questions


def _costs_by_route(traces: Path) -> dict[str, list[float]]:
    found: dict[str, list[float]] = {}
    for text in traces.read_text(encoding="utf-8").splitlines():
        if text.strip():
            row = json.loads(text)
            found.setdefault(str(row.get("route")), []).append(float(row.get("cost_usd") or 0))
    return found


@dataclass(frozen=True)
class RouteCosts:
    """The cost of one question by route, from recorded runs: the mean and the highest."""

    mean: Mapping[str, float]
    high: Mapping[str, float]
    runs: tuple[str, ...]

    @classmethod
    def from_runs(cls, folders: Sequence[Path]) -> RouteCosts:
        """Each route's mean is the dearest run's mean, so a run with the summary on counts
        in full; its highest is the dearest question of any run."""
        mean: dict[str, float] = {}
        high: dict[str, float] = {}
        for folder in folders:
            for route, costs in _costs_by_route(folder / "traces.jsonl").items():
                mean[route] = max(mean.get(route, 0.0), statistics.mean(costs))
                high[route] = max(high.get(route, 0.0), max(costs))
        if not high:
            raise ValueError("no recorded question to price the routes by")
        return cls(mean=mean, high=high, runs=tuple(f.name for f in folders))

    def of(self, question: LoadQuestion) -> tuple[float, float]:
        """(mean, highest) for one question. A route no run holds is priced as the dearest."""
        if question.free:
            return 0.0, 0.0
        dearest = max(self.high.values())
        return (
            self.mean.get(question.route, dearest),
            self.high.get(question.route, dearest),
        )


def plan(
    stages: Sequence[Stage], questions: Sequence[LoadQuestion], seed: int = 9
) -> list[list[list[LoadQuestion]]]:
    """For each stage, each visitor's questions: the set shuffled once with `seed`, then dealt
    round the visitors in turn, so every stage asks a mix and no two visitors start alike."""
    if not questions:
        raise ValueError("the load set is empty")
    order = list(questions)
    random.Random(seed).shuffle(order)
    dealt: list[list[list[LoadQuestion]]] = []
    at = 0
    for stage in stages:
        users: list[list[LoadQuestion]] = [[] for _ in range(stage.users)]
        for n in range(stage.questions):
            for user in users:
                user.append(order[at % len(order)])
                at += 1
            del n
        dealt.append(users)
    return dealt


def estimate(
    planned: Iterable[Iterable[Iterable[LoadQuestion]]], costs: RouteCosts
) -> tuple[int, float, float, Counter[str]]:
    """(questions, estimate, ceiling, questions by route) for a plan."""
    n, usd, ceiling, routes = 0, 0.0, 0.0, Counter[str]()
    for stage in planned:
        for user in stage:
            for question in user:
                mean, high = costs.of(question)
                n, usd, ceiling = n + 1, usd + mean, ceiling + high
                routes["free" if question.free else question.route] += 1
    return n, usd, ceiling, routes


class Asked(BaseModel):
    """One question of the run, as the visitor's side saw it. Numbers and IDs, never text."""

    model_config = ConfigDict(frozen=True)

    stage: int
    stage_label: str
    user: int
    n: int
    qid: str
    route: str
    started_s: float  # since the run began
    request_id: str | None = None
    http_status: int | None = None
    first_event_s: float | None = None
    first_words_s: float | None = None
    end_s: float | None = None
    decision: str | None = None
    expect: list[str]
    outcome: Outcome
    error: str | None = None  # a class name or a message key, never text
    events: int = 0


def _event(lines: Sequence[str]) -> tuple[str, dict[str, Any]]:
    kind, data = "message", ""
    for line in lines:
        if line.startswith("event:"):
            kind = line[6:].strip()
        elif line.startswith("data:"):
            data += line[5:].strip()
    try:
        parsed = json.loads(data) if data else {}
    except ValueError:
        parsed = {}
    return kind, parsed if isinstance(parsed, dict) else {}


async def ask_one(
    client: httpx.AsyncClient,
    url: str,
    question: LoadQuestion,
    *,
    stall_s: float = STALL_S,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """Ask one question as the page does and read its stream to the end. Returns the fields
    of `Asked` that the question gives."""
    began = clock()
    out: dict[str, Any] = {"events": 0}

    def since() -> float:
        return round(clock() - began, 3)

    try:
        async with client.stream(
            "POST",
            f"{url}/v1/ask",
            json={"question": question.question},
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            timeout=httpx.Timeout(15.0, read=stall_s),
        ) as response:
            out["http_status"] = response.status_code
            out["request_id"] = response.headers.get("x-request-id")
            if not 200 <= response.status_code < 300:
                body = await response.aread()
                try:
                    key = json.loads(body).get("message_key")
                except (ValueError, AttributeError):
                    key = None
                out.update(
                    end_s=since(), outcome="non_2xx", error=key or f"HTTP {response.status_code}"
                )
                return out
            lines: list[str] = []
            async for line in response.aiter_lines():
                if line:
                    lines.append(line)
                    continue
                if not lines:
                    continue
                kind, data = _event(lines)
                lines = []
                out["events"] += 1
                out.setdefault("first_event_s", since())
                if kind in ("sentence", "summary"):
                    out.setdefault("first_words_s", since())
                if kind == "done":
                    if data.get("fixed_text"):
                        out.setdefault("first_words_s", since())
                    decision = data.get("decision")
                    out.update(end_s=since(), decision=decision)
                    out["outcome"] = "right" if decision in question.expect else "other_decision"
                    return out
                if kind == "error":
                    out.update(end_s=since(), outcome="error_event", error=data.get("message_key"))
                    return out
            out.update(end_s=since(), outcome="dropped", error="stream ended with no done")
    except httpx.ReadTimeout:
        out.update(end_s=since(), outcome="stood_still", error="ReadTimeout")
    except httpx.HTTPError as error:
        out.update(end_s=since(), outcome="dropped", error=type(error).__name__)
    return out


class RateLimited(Exception):
    """The server's rate limits are on: the run stops (D-b is not live there)."""


@dataclass
class _Stop:
    """The stop rule over the questions that ended lately."""

    window_s: float = STOP_WINDOW_S
    least: int = STOP_MIN
    ended: deque[tuple[float, bool]] = field(default_factory=deque)
    why: str | None = None

    def note(self, at: float, failed: bool) -> None:
        self.ended.append((at, failed))
        while self.ended and self.ended[0][0] < at - self.window_s:
            self.ended.popleft()
        bad = sum(1 for _, f in self.ended if f)
        if self.why is None and len(self.ended) >= self.least and bad * 2 > len(self.ended):
            self.why = (
                f"{bad} of the {len(self.ended)} questions that ended in {self.window_s:g} s failed"
            )


async def run_stage(
    client: httpx.AsyncClient,
    url: str,
    index: int,
    stage: Stage,
    users: Sequence[Sequence[LoadQuestion]],
    *,
    run_began: float,
    write: Callable[[Asked], None],
    stall_s: float = STALL_S,
    clock: Callable[[], float] = time.perf_counter,
    sleep: Callable[[float], Any] = asyncio.sleep,
) -> str | None:
    """Run one stage to its end. Returns why it stopped early, or None."""
    stop = _Stop()
    limited: list[str] = []

    async def visitor(number: int, mine: Sequence[LoadQuestion]) -> None:
        if stage.pause_s and stage.users > 1:
            await sleep(stage.pause_s * number / stage.users)  # spread over the pause
        for n, question in enumerate(mine):
            if stop.why or limited:
                return
            if n and stage.pause_s:
                await sleep(stage.pause_s)
            started = round(clock() - run_began, 3)
            got = await ask_one(client, url, question, stall_s=stall_s, clock=clock)
            row = Asked(
                stage=index,
                stage_label=stage.label,
                user=number,
                n=n,
                qid=question.qid,
                route=question.route,
                started_s=started,
                expect=sorted(question.expect),
                **got,
            )
            write(row)
            if row.http_status == 429 and str(row.error or "").startswith("limits."):
                limited.append(str(row.error))
                return
            stop.note(clock(), row.outcome in FAILED)

    await asyncio.gather(*(visitor(i, mine) for i, mine in enumerate(users)))
    if limited:
        raise RateLimited(limited[0])
    return stop.why


def _p(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))], 2)


def summarize(rows: Sequence[Asked]) -> list[dict[str, Any]]:
    """Per stage: the questions, their outcomes, and the 50th and 95th percentile of each time."""
    stages: dict[int, list[Asked]] = {}
    for row in rows:
        stages.setdefault(row.stage, []).append(row)
    out: list[dict[str, Any]] = []
    for index in sorted(stages):
        mine = stages[index]
        body: dict[str, Any] = {
            "stage": index,
            "label": mine[0].stage_label,
            "questions": len(mine),
            "outcomes": dict(sorted(Counter(r.outcome for r in mine).items())),
            "decisions": dict(sorted(Counter(str(r.decision) for r in mine).items())),
            "http": dict(sorted(Counter(str(r.http_status) for r in mine).items())),
        }
        for name in ("first_event_s", "first_words_s", "end_s"):
            values = [
                v
                for v in (getattr(r, name) for r in mine if r.outcome not in FAILED)
                if v is not None
            ]
            body[name] = {"p50": _p(values, 0.5), "p95": _p(values, 0.95), "n": len(values)}
        out.append(body)
    return out


def summary_text(info: Mapping[str, Any], stages: Sequence[Mapping[str, Any]]) -> str:
    ended, stopped = info.get("ended_utc", "?"), info.get("stopped") or "no"
    asked, planned = info.get("asked", 0), info["planned"]
    usd, ceiling = info["estimate_usd"], info["ceiling_usd"]
    lines = [
        f"# Load test {info['name']}",
        "",
        f"- Server: {info['url']}",
        f"- From {info['began_utc']} to {ended} UTC; stopped: {stopped}",
        f"- Questions asked: {asked} of {planned} planned; set {info['set']}",
        f"- Estimate ${usd:.2f}, ceiling ${ceiling:.2f} (the server's key pays; the real cost "
        "is in the server's call log, by the request IDs in request_ids.txt)",
        "- Every question opened a session of its own. Times are seconds from the request; "
        "the percentiles leave out failed questions.",
        "",
        "| Stage | Users:questions[:pause] | Asked | Right | Other decision | Failed | "
        "First event p50/p95 | First words p50/p95 | End p50/p95 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in stages:
        outcomes: Mapping[str, int] = s["outcomes"]
        failed = sum(v for k, v in outcomes.items() if k in FAILED)

        def pair(name: str, row: Mapping[str, Any] = s) -> str:
            return f"{row[name]['p50']} / {row[name]['p95']}"

        lines.append(
            f"| {s['stage']} | {s['label']} | {s['questions']} | {outcomes.get('right', 0)} | "
            f"{outcomes.get('other_decision', 0)} | {failed} | {pair('first_event_s')} | "
            f"{pair('first_words_s')} | {pair('end_s')} |"
        )
    lines += ["", "Outcomes by stage:", ""]
    for s in stages:
        lines.append(f"- Stage {s['stage']}: {s['outcomes']}; HTTP {s['http']}")
    return "\n".join(lines) + "\n"
