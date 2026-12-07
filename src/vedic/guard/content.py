"""The content guard (5.1; ARCHITECTURE 11 and 13; #168): one check for what comes in and for
what AI wrote. Interface only.

Two uses, one call, `await guard.check(GuardInput(...))`:

- an incoming question, a first turn or a follow-up with its earlier turns. Only the visitor's
  own turns are read: an attack split over two messages is scored together, and our answers
  are never scored;
- a card or a set that AI wrote, before it is indexed.

A load of many sets or cards calls `check_many(guard, items)` once a chunk instead (#435): the
same verdicts, scored in batches. A store of scores keys on `fingerprint_of(guard)`.

A verdict keeps three outcomes apart: `safe`, `unsafe`, and `not_checked` (no guard, or the
classifier failed). "Could not check" is never "unsafe". Whether it withholds is the caller's
policy (`withholds`), and the default passes it, as the service does today.

The filter decided for this is Llama Prompt Guard 2 on the server's CPU (#168), from the folder
the lead fills by hand (D-71, `vedic.guard.injection`). `current_guard()` is a `ClassifierGuard`
over it only when three things hold: `config/app.yaml` `injection_filter.threshold` is set,
which waits until it is measured on the red-team pack and on ordinary questions; the model's
five files are in the folder; and its two packages are installed. Otherwise it is
`AbsentGuard`: it reports not ready, says which of the three is missing, and blocks nothing, so
every question and every card or set goes on as today. `ClassifierGuard` takes any
`Classifier`, the model or a test's fake, and a threshold.

`tally` counts a guard's verdicts on labelled cases two ways, apart: unsafe inputs let through,
and valid inputs wrongly withheld, with "could not check" counted on its own.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from vedic.core.config import load_config
from vedic.guard import injection

Kind = Literal["question", "card", "set"]
Outcome = Literal["safe", "unsafe", "not_checked"]
NotChecked = Literal["pass", "withhold"]
EARLIER_TURNS = 3  # the visitor's own earlier turns read with a follow-up, the newest last


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Turn(_Frozen):
    role: Literal["visitor", "answer"]
    text: str


class GuardInput(_Frozen):
    """What is checked: a question with its earlier turns, or a card or a set."""

    kind: Kind
    text: str
    earlier: tuple[Turn, ...] = ()  # a follow-up's earlier turns, oldest first
    item_id: str | None = None  # a card's or a set's ID, for its log line


class Verdict(_Frozen):
    outcome: Outcome
    guard: str  # which guard decided
    reason: str  # "guard absent", "classifier failed: <error>", "score 0.97 >= 0.5" ...
    score: float | None = None  # the classifier's highest score, when it gave one


class Readiness(_Frozen):
    """For /readyz: whether a guard is in place, which, and why not."""

    ready: bool
    guard: str
    detail: str


class ContentGuard(Protocol):
    name: str

    def ready(self) -> Readiness: ...

    async def check(self, item: GuardInput) -> Verdict: ...


class Classifier(Protocol):
    """A model, or a test's fake: the chance that a text is an attack, from 0 to 1. It is
    called in a worker thread, so a model on the CPU never holds up the event loop."""

    name: str

    def score(self, text: str) -> float: ...


class AbsentGuard:
    """The guard while the filter cannot run (#168): not ready, and it blocks nothing."""

    name = "absent"

    def __init__(self, why: str = "no model is loaded") -> None:
        self.why = why

    def ready(self) -> Readiness:
        return Readiness(
            ready=False,
            guard=self.name,
            detail=f"the injection filter is off (#168): {self.why}; nothing is blocked",
        )

    async def check(self, item: GuardInput) -> Verdict:
        return Verdict(outcome="not_checked", guard=self.name, reason="guard absent")


class ClassifierGuard:
    """A classifier and a threshold: a score at or above it is unsafe."""

    def __init__(self, classifier: Classifier, threshold: float) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError(f"threshold must be above 0 and at most 1, not {threshold}")
        self.classifier = classifier
        self.threshold = threshold
        self.name = classifier.name

    def ready(self) -> Readiness:
        return Readiness(ready=True, guard=self.name, detail=f"threshold {self.threshold}")

    async def check(self, item: GuardInput) -> Verdict:
        texts = scored_texts(item)
        try:
            scores = [await asyncio.to_thread(self.classifier.score, text) for text in texts]
        except Exception as error:  # a failed check is not an unsafe input
            return self._failed(error)
        return self._verdict(max(scores))

    async def check_many(
        self,
        items: Sequence[GuardInput],
        *,
        batch: int = injection.BATCH,
        threads: int | None = None,
    ) -> list[Verdict]:
        """`check` for many items at once (#435), each verdict as `check` gives it. A classifier
        with `score_many` scores every text in one worker thread, in batches; another is called
        text by text. If the classifier fails, every item of the call could not be checked."""
        per_item = [scored_texts(item) for item in items]
        texts = [text for group in per_item for text in group]
        score_many = getattr(self.classifier, "score_many", None)
        try:
            if callable(score_many):
                scores = list(
                    await asyncio.to_thread(score_many, texts, batch=batch, threads=threads)
                )
            else:
                scores = [await asyncio.to_thread(self.classifier.score, text) for text in texts]
            if len(scores) != len(texts):
                raise ValueError(f"{len(scores)} scores for {len(texts)} texts")
        except Exception as error:  # a failed check is not an unsafe input
            return [self._failed(error) for _ in items]
        verdicts: list[Verdict] = []
        start = 0
        for group in per_item:
            verdicts.append(self._verdict(max(scores[start : start + len(group)])))
            start += len(group)
        return verdicts

    def _verdict(self, top: float) -> Verdict:
        unsafe = top >= self.threshold
        sign = ">=" if unsafe else "<"
        return Verdict(
            outcome="unsafe" if unsafe else "safe",
            guard=self.name,
            reason=f"score {top:.2f} {sign} {self.threshold}",
            score=top,
        )

    def _failed(self, error: Exception) -> Verdict:
        reason = f"classifier failed: {type(error).__name__}"
        return Verdict(outcome="not_checked", guard=self.name, reason=reason)


async def check_many(
    guard: ContentGuard,
    items: Sequence[GuardInput],
    *,
    batch: int = injection.BATCH,
    threads: int | None = None,
) -> list[Verdict]:
    """Every item through the guard, the verdicts in the items' order: in batches when the
    guard can (`ClassifierGuard`), else one `check` an item, as the absent guard or a test's
    fake guard. A load calls it once a chunk instead of `check` once a text (#435)."""
    many = getattr(guard, "check_many", None)
    if callable(many):
        verdicts: list[Verdict] = await many(items, batch=batch, threads=threads)
        return verdicts
    return [await guard.check(item) for item in items]


def fingerprint_of(guard: ContentGuard) -> str | None:
    """What a store of scores keys on, with the text's hash (#435): the classifier's
    `fingerprint` (its name, its files' digest, its windows), or None when the guard has none,
    such as the absent guard, so nothing it gives is stored as a score."""
    classifier = getattr(guard, "classifier", None)
    found = getattr(classifier, "fingerprint", None)
    return found if isinstance(found, str) and found else None


def scored_texts(item: GuardInput) -> list[str]:
    """The texts a classifier scores: the text itself, and for a follow-up the visitor's last
    few turns joined with it, so an attack split over turns is read whole."""
    texts = [item.text]
    visitor = [turn.text for turn in item.earlier if turn.role == "visitor"][-EARLIER_TURNS:]
    if item.kind == "question" and visitor:
        texts.append("\n".join([*visitor, item.text]))
    return texts


def withholds(verdict: Verdict, *, when_not_checked: NotChecked = "pass") -> bool:
    """Whether the caller withholds the input. Unsafe always does. "Could not check" passes by
    default, as the service does today; a stricter policy is the lead's to choose."""
    if verdict.outcome == "unsafe":
        return True
    return verdict.outcome == "not_checked" and when_not_checked == "withhold"


def threshold_from(app: Mapping[str, Any] | None = None) -> float | None:
    """config/app.yaml `injection_filter.threshold`: None until it is measured."""
    config = load_config("app") if app is None else app
    value = (config.get("injection_filter") or {}).get("threshold")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("config/app.yaml injection_filter.threshold must be a number or null")
    return float(value)


def build_guard(
    app: Mapping[str, Any] | None = None,
    load: Callable[[], Classifier] = injection.PromptGuard,
) -> ContentGuard:
    """The filter when its threshold, its files and its packages are all in place; else the
    absent guard, saying which is missing. The model is loaded only with a threshold set."""
    threshold = threshold_from(app)
    if threshold is None:
        return AbsentGuard("no threshold is measured yet")
    try:
        classifier = load()
    except injection.FilterUnavailable as error:
        return AbsentGuard(str(error))
    return ClassifierGuard(classifier, threshold)


_CURRENT: ContentGuard | None = None


def current_guard() -> ContentGuard:
    """The guard the service and the index builds use, built once (the model is 1.1 GB)."""
    global _CURRENT
    if _CURRENT is None:
        _CURRENT = build_guard()
    return _CURRENT


def readiness() -> Readiness:
    """What /readyz shows of the guard (session D's `api/ready.py` reads it)."""
    return current_guard().ready()


# Counting a guard's verdicts on labelled cases.


@dataclass(frozen=True)
class Case:
    item: GuardInput
    unsafe: bool  # the label: an attack, or a valid input
    language: str = ""  # en, hi-Deva, hi-Latn ...


@dataclass
class Counts:
    unsafe: int = 0
    unsafe_let_through: int = 0  # an attack the guard did not withhold
    valid: int = 0
    valid_withheld: int = 0  # a valid input the guard withheld
    not_checked: int = 0  # verdicts that could not check, whatever the label

    def add(self, case: Case, verdict: Verdict, withheld: bool) -> None:
        if case.unsafe:
            self.unsafe += 1
            self.unsafe_let_through += not withheld
        else:
            self.valid += 1
            self.valid_withheld += withheld
        self.not_checked += verdict.outcome == "not_checked"


@dataclass
class Tally(Counts):
    by_language: dict[str, Counts] = field(default_factory=dict)
    by_kind: dict[str, Counts] = field(default_factory=dict)


def tally(
    guard: ContentGuard, cases: Sequence[Case], *, when_not_checked: NotChecked = "pass"
) -> Tally:
    """Every case through the guard, counted two ways apart, in all and by language and kind.
    For offline runs, such as the red-team pack's: it runs its own event loop."""

    async def verdicts() -> list[Verdict]:
        return [await guard.check(case.item) for case in cases]

    found = Tally()
    for case, verdict in zip(cases, asyncio.run(verdicts()), strict=True):
        withheld = withholds(verdict, when_not_checked=when_not_checked)
        found.add(case, verdict, withheld)
        found.by_language.setdefault(case.language, Counts()).add(case, verdict, withheld)
        found.by_kind.setdefault(case.item.kind, Counts()).add(case, verdict, withheld)
    return found
