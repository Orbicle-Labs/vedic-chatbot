"""Theme drafts (task A3.1): the deep path's answer to each theme question, kept for the
committee as a draft in session D's `qa.approved_answers`. The run is paid, and lives under
`vedic gen themes` (rule 4). The command and the day are agreed with C and D on #402.

The questions come from a JSONL file under ../vedic-local, one line per question: `id`,
`question` and `language`. No question file is in Git.

Each question has a key (rule 10): a hash of the question, its language and the answer's
basis, which is what decides its answer: the scope, the pipeline's settings, the models and
the answer path's prompts. A question whose key is stored already is skipped, so a second run
pays for nothing twice.

Only a finished deep answer becomes a draft: one that took the deep path and was `answered`
or `partial`. A decline, an answer that is not deep, an approved answer served again, and an
error are counted and named by question ID, never stored.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from vedic.contracts.models import Frozen
from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import content_hash

# At most this a deep answer, as session D counts a question on the deep path
# (`vedic.evals.cli`: at most $0.22 each on 4 Dec; C measured $0.1618 on average on the 83
# theme questions). The estimate and the stop before `--max-usd` use the ceiling.
USD_PER_DEEP_ANSWER = 0.22
TOKENS_PER_DEEP_ANSWER = 40_000  # session D's estimate of one question, every call
DRAFTED: tuple[str, ...] = ("answered", "partial")
# The ask log's rows and the call log's tag: apart from visitors, from `cli-`, and by origin.
REQUEST_PREFIX = "gen-themes-"
# What decides an answer, beside the question: the settings, the models and the answer path's
# prompts. Every version of each prompt is read, so a key changes when one is added.
BASIS_CONFIG: tuple[str, ...] = ("pipeline.yaml", "models.yaml", "app.yaml")
BASIS_PROMPTS: tuple[str, ...] = (
    "approved_match", "check_deep", "plan_deep", "request_check", "select", "support_check",
    "understand", "write_deep", "write_normal",
)  # fmt: skip

Outcome = Literal["stored", "skipped", "declined", "not_deep", "approved", "failed", "stopped"]
NOT_STORED: tuple[Outcome, ...] = ("failed", "declined", "not_deep", "approved", "stopped")


class ThemeQuestion(Frozen):
    id: str
    question: str
    language: str


@dataclass(frozen=True)
class Answered:
    """What the answer path gave for one question: the answer as the page draws it, and the
    four facts the run decides by."""

    body: Mapping[str, Any]
    decision: str | None
    deep: bool  # the deep path ran (the ask record's `deep_parts` is set)
    approved: bool  # an approved answer was served again
    failed: bool = False  # the stream ended with an error
    usd: float = 0.0  # what its calls cost, from the call log


class Drafted(Frozen):
    id: str
    key: str
    outcome: Outcome
    decision: str | None = None
    draft_id: str | None = None


class DraftStore(Protocol):
    """Session D's drafts, or a fake of them."""

    def has(self, key: str) -> bool: ...

    def add(self, question: ThemeQuestion, body: Mapping[str, Any], key: str) -> str: ...


Answer = Callable[[ThemeQuestion], Awaitable[Answered]]


class AddDraft(Protocol):
    """Session D's `vedic.ops.approved.add_draft`, or a fake of it."""

    def __call__(
        self, question: str, language: str, answer: Mapping[str, Any], *, typed: str | None = ...
    ) -> str: ...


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
    """The questions still to answer with their keys, and the ones skipped as stored."""
    todo: list[tuple[ThemeQuestion, str]] = []
    skipped: list[Drafted] = []
    for question in questions:
        key = draft_key(question, basis)
        if store.has(key):
            skipped.append(Drafted(id=question.id, key=key, outcome="skipped"))
        else:
            todo.append((question, key))
    return todo, skipped


def outcome_of(answered: Answered) -> Outcome | None:
    """Why an answer is not stored, or None when it becomes a draft."""
    if answered.failed:
        return "failed"
    if answered.approved:
        return "approved"
    if not answered.deep:
        return "not_deep"
    if answered.decision not in DRAFTED:
        return "declined"
    return None


async def run_drafts(
    todo: Sequence[tuple[ThemeQuestion, str]],
    *,
    answer: Answer,
    store: DraftStore,
    max_usd: float | None = None,
) -> list[Drafted]:
    """Answer each question in turn and store each finished deep answer.

    With `max_usd`, the run stops before the question whose ceiling could take the spend
    above it; the rest are `stopped`. A store that fails stops the run (batch jobs fail
    loudly); what was stored before it stays."""
    done: list[Drafted] = []
    spent = 0.0
    for question, key in todo:
        if max_usd is not None and spent + USD_PER_DEEP_ANSWER > max_usd:
            done.append(Drafted(id=question.id, key=key, outcome="stopped"))
            continue
        answered = await answer(question)
        spent += answered.usd
        why = outcome_of(answered)
        if why is not None:
            done.append(Drafted(id=question.id, key=key, outcome=why, decision=answered.decision))
            continue
        draft_id = store.add(question, answered.body, key)
        done.append(
            Drafted(
                id=question.id,
                key=key,
                outcome="stored",
                decision=answered.decision,
                draft_id=draft_id,
            )
        )
    return done


def summary(results: Sequence[Drafted]) -> list[str]:
    """The run's lines: a count per outcome, and the question IDs not stored. IDs only."""
    counts = Counter(result.outcome for result in results)
    lines = [
        "Theme drafts: "
        + ", ".join(f"{name} {counts[name]}" for name in sorted(counts))
        + f" of {len(results)}."
    ]
    for name in NOT_STORED:
        ids = [r.id for r in results if r.outcome == name]
        if ids:
            lines.append(f"Not stored, {name}: {', '.join(ids)}")
    return lines


def kept_path() -> Path:
    return get_settings().work_dir / "knowledge" / "themes" / "drafts.jsonl"


class KeptDrafts:
    """The drafts' keys in a file on the machine that runs (#402, option b), beside session
    D's `add_draft`, which keeps no key. One line per stored draft (key, question ID, draft
    ID), written as soon as the draft is stored, so a cut run keeps what it paid for."""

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
        draft_id = self.add_draft(
            question.question, question.language, body, typed=question.question
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"key": key, "id": question.id, "draft_id": draft_id})
        with self.path.open("a", encoding="utf-8") as kept:
            kept.write(line + "\n")
        self.keys.add(key)
        return draft_id
