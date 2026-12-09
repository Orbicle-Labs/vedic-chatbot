"""The injection filter's scores of AI-written sets and cards, kept once made (#38, #435).

The full library's set questions are about 3.0 million texts. In session D's sorted batches the
filter scores them in about 18 to 19 hours on the Answer laptop (#435). So each score is kept as
soon as it is made: a stop loses at most the chunk in hand, a second start scores only what has
no score, and a load reads the scores instead of running the model (CLAUDE.md rule 10). The
scoring can run on one machine and the load on another, such as the Answer laptop and the
server (#38).

One file per guard fingerprint, under `../vedic-local/work/guard-scores/`:

    <fingerprint>.jsonl    one line per text: {"text_sha256": "...", "score": 0.0123}

- The key is the SHA-256 of the exact text the filter scores (`guarded_text`). The fingerprint
  is session D's: the model's name, a hash over its files, and its window settings. Under
  another fingerprint the store is another file, empty at first, so a score is never reused
  for another model.
- The score is kept at full precision. The threshold is not in the store: whoever reads a
  score applies the threshold of the day, as `ClassifierGuard` does (unsafe at or above it).
- Lines are appended a chunk at a time, flushed and synced to disk. A last line that a stop cut
  short is dropped when the store is opened. A broken line anywhere else stops the read: batch
  jobs fail loudly.

The file holds hashes and numbers only, no text, so it may travel between machines with the
vectors.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from vedic.core.config import get_settings
from vedic.guard.content import Verdict
from vedic.search.sets_cards import Guarded, SearchUnit, guarded_text

_FINGERPRINT = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,199}")
_KEY = re.compile(r"[0-9a-f]{64}")
_TAIL = 4096  # bytes read at a time when looking for the last whole line


def scores_root() -> Path:
    """`../vedic-local/work/guard-scores/`."""
    return get_settings().work_dir / "guard-scores"


def text_key(text: str) -> str:
    """The SHA-256 of the exact text the filter scores, in hex."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unit_key(unit: SearchUnit) -> str:
    """The key of the text the filter scores for this unit: a card's title is part of it."""
    return text_key(guarded_text(unit))


class ScoreStore:
    """The kept scores of one guard fingerprint. Opening reads them all into memory: about
    3 million entries for the full library's questions."""

    def __init__(self, root: Path, fingerprint: str) -> None:
        if not _FINGERPRINT.fullmatch(fingerprint):
            raise ValueError(f"not a fingerprint a file can be named after: {fingerprint!r}")
        self.fingerprint = fingerprint
        self.path = root / f"{fingerprint}.jsonl"
        root.mkdir(parents=True, exist_ok=True)
        self.dropped_bytes = _drop_cut_tail(self.path)
        self._scores: dict[str, float] = dict(_read(self.path))

    def __len__(self) -> int:
        return len(self._scores)

    def __contains__(self, key: object) -> bool:
        return key in self._scores

    def get(self, key: str) -> float | None:
        return self._scores.get(key)

    def scores(self) -> Mapping[str, float]:
        return self._scores

    def add(self, scores: Mapping[str, float]) -> int:
        """Append the scores not yet kept, then flush and sync. Returns how many were new. A
        key kept already is not written again, whatever its new score."""
        fresh = {key: _checked(key, score) for key, score in scores.items() if key not in self}
        if not fresh:
            return 0
        lines = "".join(
            json.dumps({"text_sha256": key, "score": score}) + "\n" for key, score in fresh.items()
        )
        with self.path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(lines)
            out.flush()
            os.fsync(out.fileno())
        self._scores.update(fresh)
        return len(fresh)


def judge(units: Sequence[SearchUnit], scores: Mapping[str, float], threshold: float) -> Guarded:
    """The units the kept scores let through at this threshold. A text scored at or above it is
    unsafe and leaves its whole set or card out, in every language, as `guard_units` does. A
    text with no kept score is counted as not checked, so the caller stops (#348)."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError(f"threshold must be above 0 and at most 1, not {threshold}")
    unsafe: set[str] = set()
    unscored = 0
    for unit in units:
        score = scores.get(unit_key(unit))
        if score is None:
            unscored += 1
        elif score >= threshold:
            unsafe.add(unit.unit_id)
    kept = [unit for unit in units if unit.unit_id not in unsafe]
    failures = {"no kept score": unscored} if unscored else {}
    return Guarded(kept=kept, unsafe=frozenset(unsafe), failures=failures)


def unscored(units: Sequence[SearchUnit], store: ScoreStore) -> dict[str, SearchUnit]:
    """The texts with no kept score, by key, each once, with the first unit that holds it."""
    missing: dict[str, SearchUnit] = {}
    for unit in units:
        key = unit_key(unit)
        if key not in store and key not in missing:
            missing[key] = unit
    return missing


ChunkScorer = Callable[[Sequence[SearchUnit]], Awaitable[Sequence[Verdict]]]
"""Session D's filter on a chunk of units: one verdict a unit, in order, with its score."""

CHUNK = 1024  # texts kept a write at a time: a stop loses at most this many scores


@dataclass(frozen=True)
class ScoringRun:
    """What one pass of the scoring did. Counts only."""

    texts: int  # distinct texts in the units
    kept_before: int  # had a kept score when the pass began
    scored: int  # scored and kept by this pass
    failures: dict[str, int]  # texts the filter could not score, by its reason
    seconds: float

    @property
    def not_checked(self) -> int:
        return sum(self.failures.values())

    @property
    def per_second(self) -> float:
        return self.scored / self.seconds if self.seconds > 0 else 0.0


async def score_missing(
    units: Sequence[SearchUnit],
    store: ScoreStore,
    score_chunk: ChunkScorer,
    *,
    chunk: int = CHUNK,
    progress: Callable[[int, int], None] | None = None,
) -> ScoringRun:
    """Score every text that has no kept score, a chunk at a time, and keep each chunk's scores
    before the next is asked. A text the filter could not score is counted by its reason and
    the pass goes on, so the caller sees every failure at once (#348). `progress` is told the
    texts done and the texts to do after each chunk."""
    if chunk < 1:
        raise ValueError(f"chunk must be at least 1, not {chunk}")
    started = time.monotonic()
    texts = len({unit_key(unit) for unit in units})
    missing = unscored(units, store)
    keys = list(missing)
    failures: Counter[str] = Counter()
    scored = 0
    for start in range(0, len(keys), chunk):
        part = keys[start : start + chunk]
        verdicts = await score_chunk([missing[key] for key in part])
        if len(verdicts) != len(part):
            raise ValueError(f"the filter gave {len(verdicts)} verdicts for {len(part)} texts")
        fresh: dict[str, float] = {}
        for key, verdict in zip(part, verdicts, strict=True):
            if verdict.outcome in ("safe", "unsafe") and verdict.score is not None:
                fresh[key] = verdict.score
            else:
                failures[verdict.reason or verdict.outcome] += 1
        scored += store.add(fresh)
        if progress is not None:
            progress(start + len(part), len(keys))
    return ScoringRun(
        texts=texts,
        kept_before=texts - len(keys),
        scored=scored,
        failures=dict(failures),
        seconds=time.monotonic() - started,
    )


def _checked(key: str, score: float) -> float:
    if not _KEY.fullmatch(key):
        raise ValueError(f"not a SHA-256 key: {key!r}")
    if isinstance(score, bool) or not isinstance(score, int | float):
        raise ValueError(f"score of {key} is not a number: {score!r}")
    value = float(score)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"score of {key} is not between 0 and 1: {value!r}")
    return value


def _read(path: Path) -> Iterator[tuple[str, float]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            try:
                row = json.loads(line)
                yield row["text_sha256"], _checked(row["text_sha256"], row["score"])
            except (ValueError, KeyError, TypeError) as broken:
                raise ValueError(f"{path.name} line {number} is broken: {broken}") from None


def _drop_cut_tail(path: Path) -> int:
    """Cut off a last line that has no newline, which only a stop mid-write leaves. Returns the
    bytes removed. Its text is scored again; nothing else is lost."""
    if not path.exists():
        return 0
    size = path.stat().st_size
    if size == 0:
        return 0
    with path.open("r+b") as raw:
        raw.seek(size - 1)
        if raw.read(1) == b"\n":
            return 0
        end = size
        cut = 0
        while end > 0:
            start = max(0, end - _TAIL)
            raw.seek(start)
            found = raw.read(end - start).rfind(b"\n")
            if found >= 0:
                cut = start + found + 1
                break
            end = start
        raw.truncate(cut)
    return size - cut
