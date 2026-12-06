"""Theme drafts (task A3.1): the deep path's answer to each theme question, kept for the
committee as a draft in session D's `qa.approved_answers`. The run is paid, and lives under
`vedic gen themes` (rule 4). The command, the rules and the day are agreed with C and D on #402.

The questions come from a JSONL file under ../vedic-local, one line per question: `id`,
`question` and `language`, the reply's language tag as the theme sets write it (`en`, `hi`,
`hi-Latn` for Hindi in Roman letters). No question file is in Git.

Each question has a key (rule 10): a hash of the question, its language tag and the answer's
basis, which is what decides its answer: the scope, the pipeline's settings, the models, the
answer path's prompts, and the parts of `app.yaml` that touch an answer. The request ID is
`gen-themes-<key>`, so one ID names the call-log tag, the audit row (rule 11) and the draft.
A question asked once on a basis is never asked again on it, whatever came of it: it was paid
for, and the audit log keeps one row per ID (D on #402).

Only a finished deep answer becomes a draft (C on #402): the deep path ran (only a `theme`
route reaches it, and `specific` with `detailed`), nothing was cut (no deadline stage, no call
ended early), the decision is `answered` or `partial`, and the reply is in the question's
language. Every other outcome is counted and named by question ID and route, never stored.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

import yaml
from pydantic import Field

from vedic.contracts.models import Frozen
from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import content_hash

# At most this a deep answer, as session D counts a question on the deep path
# (`vedic.evals.cli`: at most $0.22 each on 4 Dec; C measured $0.1618 on average on the 83
# theme questions, on mini). The estimate and the stop before `--max-usd` use the ceiling.
USD_PER_DEEP_ANSWER = 0.22
TOKENS_PER_DEEP_ANSWER = 40_000  # session D's estimate of one question, every call
DRAFTED: tuple[str, ...] = ("answered", "partial")
# The ask log's rows and the call log's tag: apart from visitors, from `cli-`, and by origin.
REQUEST_PREFIX = "gen-themes-"
# What decides an answer, beside the question: the settings, the models and the answer path's
# prompts. Every version of each prompt is read, so a key changes when one is added.
BASIS_CONFIG: tuple[str, ...] = ("pipeline.yaml", "models.yaml")
# Of app.yaml only what touches an answer: the cap, the limits and the logs do not (D on #402).
BASIS_APP_PARTS: tuple[str, ...] = ("scope", "privacy")
BASIS_PROMPTS: tuple[str, ...] = (
    "approved_match", "check_deep", "plan_deep", "request_check", "select", "support_check",
    "understand", "write_deep", "write_normal",
)  # fmt: skip

Outcome = Literal[
    "stored", "skipped", "stopped", "failed", "approved", "not_deep", "cut", "declined",
    "language",
]  # fmt: skip
NOT_STORED: tuple[Outcome, ...] = (
    "failed", "approved", "not_deep", "cut", "declined", "language", "stopped",
)  # fmt: skip


class ThemeQuestion(Frozen):
    id: str
    question: str
    language: str


@dataclass(frozen=True)
class Answered:
    """What the answer path gave for one question: the answer as the page draws it, and the
    facts from its ask record that the run decides by. Numbers and IDs only in `facts`."""

    body: Mapping[str, Any]
    decision: str | None
    route: str | None = None
    deep: bool = False  # the deep path ran (the ask record's `deep_parts` is set)
    approved: bool = False  # an approved answer was served
    failed: bool = False  # no record, or the stream ended with an error
    cut: bool = False  # a deadline stage, or a call that ended early (`calls_ended`)
    reply_language: str | None = None  # the reply's tag: language, and its script if unusual
    usd: float = 0.0  # what its calls cost, from the call log
    facts: Mapping[str, Any] = field(default_factory=dict)


class Drafted(Frozen):
    id: str
    key: str
    outcome: Outcome
    decision: str | None = None
    route: str | None = None
    draft_id: str | None = None
    facts: dict[str, Any] = Field(default_factory=dict)


class DraftStore(Protocol):
    """Where the run keeps what it asked and the drafts it stored. Session D's (#402, option
    a: by the request ID) or a fake of it."""

    def has(self, key: str) -> bool:
        """Whether the question with this key was asked before, whatever came of it."""
        ...

    def add(self, question: ThemeQuestion, body: Mapping[str, Any], key: str) -> str:
        """Store a draft and return its ID."""
        ...

    def mark(self, result: Drafted) -> None:
        """Note an asked question that was not stored."""
        ...


Answer = Callable[[ThemeQuestion, str], Awaitable[Answered]]


class AddDraft(Protocol):
    """Session D's `vedic.ops.approved.add_draft`, or a fake of it."""

    def __call__(
        self, question: str, language: str, answer: Mapping[str, Any], *, typed: str | None = ...
    ) -> str: ...


def request_id(key: str) -> str:
    return f"{REQUEST_PREFIX}{key}"


def read_questions(path: Path) -> list[ThemeQuestion]:
    """The theme questions, in NFC. A bad line or a repeated ID fails the whole file."""
    questions: list[ThemeQuestion] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            item = ThemeQuestion(
                id=str(row["id"]).strip(),
                question=unicodedata.normalize("NFC", str(row["question"])).strip(),
                language=str(row["language"]).strip(),
            )
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"{path.name} line {number}: {type(error).__name__}") from error
        if not item.id or not item.question or not item.language:
            raise ValueError(f"{path.name} line {number}: an empty id, question or language")
        if item.id in seen:
            raise ValueError(f"{path.name} line {number}: the id {item.id} comes twice")
        seen.add(item.id)
        questions.append(item)
    return questions


def answer_basis(scope: str, root: Path = REPO_ROOT) -> str:
    """A hash of what decides an answer beside its question (rule 10)."""
    parts = [scope]
    for name in BASIS_CONFIG:
        path = root / "config" / name
        parts += [name, path.read_text(encoding="utf-8") if path.is_file() else ""]
    app = root / "config" / "app.yaml"
    settings = yaml.safe_load(app.read_text(encoding="utf-8")) if app.is_file() else None
    settings = settings if isinstance(settings, dict) else {}
    for name in BASIS_APP_PARTS:
        parts += [f"app.{name}", json.dumps(settings.get(name), sort_keys=True, default=str)]
    for name in BASIS_PROMPTS:
        for path in sorted((root / "prompts" / name).glob("v*.md")):
            parts += [f"{name}/{path.name}", path.read_text(encoding="utf-8")]
    return content_hash(*parts)


def draft_key(question: ThemeQuestion, basis: str) -> str:
    return content_hash(question.question, question.language, basis)


def estimate_usd(count: int) -> float:
    return count * USD_PER_DEEP_ANSWER


def pending(
    questions: Iterable[ThemeQuestion], basis: str, store: DraftStore
) -> tuple[list[tuple[ThemeQuestion, str]], list[Drafted]]:
    """The questions still to ask with their keys, and the ones skipped as asked before."""
    todo: list[tuple[ThemeQuestion, str]] = []
    skipped: list[Drafted] = []
    for question in questions:
        key = draft_key(question, basis)
        if store.has(key):
            skipped.append(Drafted(id=question.id, key=key, outcome="skipped"))
        else:
            todo.append((question, key))
    return todo, skipped


def outcome_of(answered: Answered, question: ThemeQuestion) -> Outcome | None:
    """Why an answer is not stored, or None when it becomes a draft."""
    if answered.failed:
        return "failed"
    if answered.approved:
        return "approved"
    if not answered.deep:  # `deep_parts` is set only by the deep path (C on #402)
        return "not_deep"
    if answered.cut:
        return "cut"
    if answered.decision not in DRAFTED:
        return "declined"
    if answered.reply_language != question.language:
        return "language"
    return None


async def run_drafts(
    todo: Sequence[tuple[ThemeQuestion, str]],
    *,
    answer: Answer,
    store: DraftStore,
    max_usd: float | None = None,
    report: Callable[[Drafted], None] | None = None,
) -> list[Drafted]:
    """Ask each question in turn and store each finished theme answer.

    With `max_usd`, the run stops before the question whose ceiling could take the spend
    above it; the rest are `stopped` and stay unasked. `report` gets each result as it comes.
    A store that fails stops the run (batch jobs fail loudly); what was stored stays."""
    done: list[Drafted] = []
    spent = 0.0
    for question, key in todo:
        if max_usd is not None and spent + USD_PER_DEEP_ANSWER > max_usd:
            result = Drafted(id=question.id, key=key, outcome="stopped")
        else:
            answered = await answer(question, key)
            spent += answered.usd
            why = outcome_of(answered, question)
            facts = dict(answered.facts)
            if why is None:
                result = Drafted(
                    id=question.id,
                    key=key,
                    outcome="stored",
                    decision=answered.decision,
                    route=answered.route,
                    draft_id=store.add(question, answered.body, key),
                    facts=facts,
                )
            else:
                result = Drafted(
                    id=question.id,
                    key=key,
                    outcome=why,
                    decision=answered.decision,
                    route=answered.route,
                    facts=facts,
                )
                store.mark(result)
        done.append(result)
        if report is not None:
            report(result)
    return done


def fact_line(result: Drafted) -> str:
    """One question's line as it is answered: its ID and request ID, outcome, route and decision,
    then the numbers C reads in the pilot (#402). No text."""
    facts = " ".join(f"{name}={value}" for name, value in result.facts.items())
    head = (
        f"{result.id} {request_id(result.key)}: {result.outcome}, route {result.route}, "
        f"decision {result.decision}"
    )
    return f"{head}. {facts}" if facts else head


def summary(results: Sequence[Drafted]) -> list[str]:
    """The run's lines: a count per outcome, and the question IDs not stored. IDs only."""
    counts = Counter(result.outcome for result in results)
    lines = [
        "Theme drafts: "
        + ", ".join(f"{name} {counts[name]}" for name in sorted(counts))
        + f" of {len(results)}."
    ]
    for name in NOT_STORED:
        found = [r for r in results if r.outcome == name]
        if found:
            ids = ", ".join(r.id if r.route is None else f"{r.id} ({r.route})" for r in found)
            lines.append(f"Not stored, {name}: {ids}")
    return lines


def kept_path() -> Path:
    return get_settings().work_dir / "knowledge" / "themes" / "asked.jsonl"


class KeptDrafts:
    """Until session D's store by request ID is on `main` (#402, option a): every asked key in
    a file on the machine that runs, with its outcome and its draft's ID, beside D's
    `add_draft`. A line is written as soon as the question is answered, so a cut run keeps
    what it paid for, and a question is never asked twice under one request ID."""

    def __init__(self, path: Path, add_draft: AddDraft) -> None:
        self.path = path
        self.add_draft = add_draft
        self.keys: set[str] = set()
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.keys.add(json.loads(line)["key"])

    def has(self, key: str) -> bool:
        return key in self.keys

    def add(self, question: ThemeQuestion, body: Mapping[str, Any], key: str) -> str:
        language = str(body.get("language") or question.language)  # the reply's (D on #402)
        draft_id = self.add_draft(question.question, language, body, typed=question.question)
        self._keep(key, question.id, "stored", draft_id)
        return draft_id

    def mark(self, result: Drafted) -> None:
        if result.outcome != "stopped":  # a stopped question was never asked
            self._keep(result.key, result.id, result.outcome, None)

    def _keep(self, key: str, question_id: str, outcome: str, draft_id: str | None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = {"key": key, "id": question_id, "outcome": outcome, "draft_id": draft_id}
        with self.path.open("a", encoding="utf-8") as kept:
            kept.write(json.dumps(line) + "\n")
        self.keys.add(key)
