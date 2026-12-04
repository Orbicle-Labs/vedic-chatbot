"""Question-and-answer sets (task A1.7). Ported from legacy/c2/D/gen.py and filters.py.

One batch request per searched passage. The model lists every distinct point of the passage as
an exact quote, then writes one Hindi and one English question per point. Code keeps the quote
as the set's answer and checks each set:

- quote_ok: the quote is in the passage word for word (C2's filter 1);
- terms_ok: every name or Sanskrit term of both questions appears in the passage or the mantra
  details (C2's filter 2);
- search_ok: each question brings back its own passage (C2's filter 3). It needs the passage
  vectors, so it waits for session B's embeddings (#12) and is None until then.

Sets are search-only: never shown, never cited (CLAUDE.md rule 7). A set is keyed by a hash of
its passage, the prompt version and the model (rule 10), so a passage that has its sets is
skipped on the next run and never paid for twice.

A passage on one of the 776 left-out Atharvaveda mantras of D-66 is sent without the mantra's
deity, seer and metre cells, and a question cannot take its names from them. Its key holds a
mark of that, so sets written before with the cells are not done for it, and each set says it
was written so (4.5).
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.core.ids import content_hash
from vedic.knowledge.terms import TermChecker
from vedic.knowledge.textkeys import find_quote, norm
from vedic.library.shifted import LEFT_OUT_KEY, is_left_out

PROMPT = ("sets", 1)
ROLE = "sets"
# An experiment without thinking (#283): the role `sets` with `no_thinking: true` and nothing
# else changed, in config/models.yaml (session D's file), so no run edits the config.
ROLE_NO_THINKING = "sets_no_thinking"
PILOT_SEED = "7"

# Tokens per character, measured by C2 on Claude (legacy/c2/D/stage.py).
TOKENS_PER_CHAR = {"en": 0.38, "hi": 0.732, "sa": 0.848}
TOKENS_PER_CHAR_OTHER = 0.873
# Output per passage, thinking included. Assumed first: 1.6 times the passage, plus 60. The pilot
# of 30 Nov (#38: 2,000 passages, $0.6934 real against $0.3296 estimated, the input as estimated)
# measured 2.7 times that, so both terms are scaled by 2.7.
OUT_PER_PASSAGE_TOKEN = 4.32
OUT_PER_PASSAGE_BASE = 162


class SetItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point: int
    question_hi: str
    question_en: str


# What the model returns for one passage. Also written as prompts/sets/schema.json. A comment and
# not a docstring: Pydantic would send a docstring to the model as the schema's description
# (C's review of the prompt, #37).
class SetsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[str]
    sets: list[SetItem]


@dataclass(frozen=True)
class PassageForSets:
    passage_id: str
    mantra_id: str
    work_id: str
    work_title: str
    lang: str
    text: str
    mantra_text: str = ""
    pada: str = ""
    deity: str = ""
    seer: str = ""
    metre: str = ""


def item_key(
    passage: PassageForSets, prompt_sha: str, model_id: str, experiment: str | None = None
) -> str:
    """The batch key of one passage: a hash of its text and ID, the prompt and the model. An
    experiment's name joins the hash, so its sets never share a key with a product set. A
    passage on a left-out mantra has the mark of D-66 in its key too (4.5)."""
    parts = [passage.text, passage.passage_id, prompt_sha, model_id]
    if experiment is not None:
        parts.append(f"experiment:{experiment}")
    if is_left_out(passage.mantra_id):
        parts.append(LEFT_OUT_KEY)
    return content_hash(*parts)


def _context_lines(passage: PassageForSets) -> list[str]:
    """The context about the mantra. A left-out mantra's deity, seer and metre are not in it
    (D-66, 4.5)."""
    veda, _, ref = passage.mantra_id.partition("/")
    lines = [f"Mantra reference: {ref}", f"Veda: {veda}", f"Work: {passage.work_title}"]
    details = (
        ()
        if is_left_out(passage.mantra_id)
        else (
            ("Devata", passage.deity),
            ("Rishi", passage.seer),
            ("Chhanda", passage.metre),
        )
    )
    for label, value in (("Mantra", passage.mantra_text), ("Pada form", passage.pada), *details):
        if value:
            lines.append(f"{label}: {value}")
    return lines


def user_message(passage: PassageForSets) -> str:
    """The changing part of a request: the context about the mantra, then the passage."""
    return "CONTEXT\n" + "\n".join(_context_lines(passage)) + "\n\nPASSAGE\n" + passage.text


def grounding_text(passage: PassageForSets) -> str:
    """Everything a question's names and terms may come from."""
    return " ".join([passage.text, *_context_lines(passage)])


def build_sets(
    passage: PassageForSets, key: str, output: SetsOutput, checker: TermChecker
) -> tuple[list[dict[str, Any]], Counter[str]]:
    """One set per point, with the quote and term checks. A second set for the same point, or a
    set naming no point, is counted and dropped, as C2 did."""
    stats: Counter[str] = Counter(points=len(output.points))
    grounding = TermChecker.grounding_keys(grounding_text(passage))
    used: set[int] = set()
    sets: list[dict[str, Any]] = []
    for item in output.sets:
        stats["sets_raw"] += 1
        if not 1 <= item.point <= len(output.points):
            stats["sets_bad_point"] += 1
            continue
        if item.point in used:
            stats["sets_extra_for_point"] += 1
            continue
        used.add(item.point)
        answer = output.points[item.point - 1]
        question_hi, question_en = norm(item.question_hi), norm(item.question_en)
        span = find_quote(passage.text, answer)
        missing = checker.missing(question_hi, grounding) + checker.missing(question_en, grounding)
        sets.append(
            {
                "set_id": content_hash(key, str(item.point)),
                "key": key,
                "passage_id": passage.passage_id,
                "mantra_id": passage.mantra_id,
                "point": item.point,
                "answer": answer,
                "question_hi": question_hi,
                "question_en": question_en,
                "quote_ok": span is not None,
                "quote_span": list(span) if span else None,
                "terms_ok": not missing,
                "terms_missing": missing,
                "search_ok": None,  # C2's filter 3 needs the passage vectors (#12)
                # Written without a left-out mantra's deity, seer and metre (D-66, 4.5).
                # Search uses a left-out mantra's set only when this is true.
                "details_left_out": is_left_out(passage.mantra_id),
            }
        )
    stats["points_without_set"] = len(output.points) - len(used)
    return sets, stats


@dataclass(frozen=True)
class Estimate:
    items: int
    input_tokens: int
    output_tokens: int
    usd: float  # at the batch price, with the output assumption above
    usd_worst: float  # every reply at max_tokens and no discount: the gateway's cap check


def estimate(
    passages: Sequence[PassageForSets],
    *,
    system_chars: int,
    usd_in: float,
    usd_out: float,
    batch_discount: float,
    max_tokens: int,
) -> Estimate:
    """The run's size and cost before anything is sent. Prices are per million tokens."""
    system_tokens = system_chars * TOKENS_PER_CHAR["en"]
    tokens_in = tokens_out = 0.0
    worst = 0.0
    for passage in passages:
        rate = TOKENS_PER_CHAR.get(passage.lang, TOKENS_PER_CHAR_OTHER)
        message = user_message(passage)
        passage_tokens = len(passage.text) * rate
        tokens_in += system_tokens + (len(message) - len(passage.text)) * 0.6 + passage_tokens
        tokens_out += OUT_PER_PASSAGE_BASE + OUT_PER_PASSAGE_TOKEN * passage_tokens
        worst += ((system_chars + len(message)) * usd_in + max_tokens * usd_out) / 1_000_000
    usd = (tokens_in * usd_in + tokens_out * usd_out) * (1 - batch_discount) / 1_000_000
    return Estimate(len(passages), round(tokens_in), round(tokens_out), usd, worst)


def pilot_order(passage_ids: Iterable[str]) -> list[str]:
    """A fixed order that spreads a pilot over the whole library: by a seeded hash."""

    def rank(passage_id: str) -> str:
        return hashlib.sha256(f"{PILOT_SEED}|{passage_id}".encode()).hexdigest()

    return sorted(passage_ids, key=rank)
