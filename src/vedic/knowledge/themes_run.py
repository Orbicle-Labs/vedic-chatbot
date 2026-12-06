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
from vedic.core.config import REPO_ROOT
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
    "language", "unservable",
]  # fmt: skip
NOT_STORED: tuple[Outcome, ...] = (
    "failed", "approved", "not_deep", "cut", "declined", "language", "unservable", "stopped",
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
    standalone: str | None = None  # understand's standalone form of the question (D-62)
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


class NotServable(Exception):
    """The store refused a draft the committee could not approve (D's `unservable`)."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why  # a code such as sentence_uncited: no text


class DraftStore(Protocol):
    """Where the run finds what it asked before and stores its drafts: session D's store by
    request ID (`AuditedDrafts`), or a fake of it."""

    def has(self, key: str) -> bool:
        """Whether the question with this key was asked before, whatever came of it."""
        ...

    def add(self, question: ThemeQuestion, answered: Answered, key: str) -> str:
        """Store a draft and return its ID, or raise `NotServable`."""
        ...


Answer = Callable[[ThemeQuestion, str], Awaitable[Answered]]
Lookup = Callable[[str], str | None]


class AddDraft(Protocol):
    """Session D's `vedic.ops.approved.add_draft`, or a fake of it."""

    def __call__(
        self,
        question: str,
        language: str,
        answer: Mapping[str, Any],
        *,
        typed: str | None = ...,
        source_request_id: str | None = ...,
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
    """Ask each question in turn and store each finished deep answer.

    With `max_usd`, the run stops before the question whose ceiling could take the spend
    above it; the rest are `stopped` and stay unasked. `report` gets each result as it comes.
    A draft the store refuses as one the committee could not approve is `unservable`. Any other
    failure of the store stops the run (batch jobs fail loudly); what was stored stays."""
    done: list[Drafted] = []
    spent = 0.0
    for question, key in todo:
        if max_usd is not None and spent + USD_PER_DEEP_ANSWER > max_usd:
            result = Drafted(id=question.id, key=key, outcome="stopped")
        else:
            answered = await answer(question, key)
            spent += answered.usd
            outcome = outcome_of(answered, question)
            draft_id: str | None = None
            if outcome is None:
                try:
                    draft_id = store.add(question, answered, key)
                    outcome = "stored"
                except NotServable:
                    outcome = "unservable"
            result = Drafted(
                id=question.id,
                key=key,
                outcome=outcome,
                decision=answered.decision,
                route=answered.route,
                draft_id=draft_id,
                facts=dict(answered.facts),
            )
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


class AuditedDrafts:
    """Session D's store by request ID (#402, option a; D's 1ac1c29, landing 81).

    A key was asked before when its request ID `gen-themes-<key>` has an audit row in
    `ops.ask_log` (`asked_before`: a decline or a cut was paid for too) or a row in
    `qa.approved_answers` (`draft_for`, in any status: a draft the committee turned down stays
    down). A draft carries the request ID as its `source_request_id`, the standalone question
    as `question` and the typed one as `typed` (D-62, C on #402), and the reply's language
    from the shown answer (D on #402)."""

    def __init__(self, *, asked_before: Lookup, draft_for: Lookup, add_draft: AddDraft) -> None:
        self.asked_before = asked_before
        self.draft_for = draft_for
        self.add_draft = add_draft

    def has(self, key: str) -> bool:
        asked = request_id(key)
        return self.asked_before(asked) is not None or self.draft_for(asked) is not None

    def add(self, question: ThemeQuestion, answered: Answered, key: str) -> str:
        from vedic.ops.approved import ReviewError  # session D's refusal

        language = str(answered.body.get("language") or question.language)
        try:
            return self.add_draft(
                answered.standalone or question.question,
                language,
                answered.body,
                typed=question.question,
                source_request_id=request_id(key),
            )
        except ReviewError as error:
            if error.key != "unservable":
                raise
            raise NotServable(error.why) from error
