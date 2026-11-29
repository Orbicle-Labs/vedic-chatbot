"""Study cards (task A2.4): one card per mantra, written by Sonnet from the mantra and every
Hindi, Sanskrit and English commentary on it (ARCHITECTURE 4.3 and the card paragraph of 5).

A card holds a short gist in Hindi and in English, the teaching points, the key terms and the
topics chosen from the topic list. Each teaching point carries an exact quote and the number of
the passage it came from. Code maps that number to the passage ID (the model never writes an
ID or a reference, rule 5) and checks the quote word for word (rule 6). Cards are search-only:
never shown, never cited (rule 7).

A card is keyed by a hash of its mantra's passages, the prompt, the model and the topic list
version (rule 10), so a mantra whose card is done is never paid for twice.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.core.ids import content_hash
from vedic.knowledge.textkeys import find_quote

PROMPT = ("cards", 1)
ROLE = "cards"
PILOT_SEED = "7"
# Tokens per character, as C measured on #73. The fixed part (prompt and topic list) is a mix.
TOKENS_PER_CHAR = {"en": 1 / 2.77, "hi": 1 / 1.34, "sa": 1 / 1.20}
TOKENS_PER_CHAR_OTHER = 1 / 1.6
OUT_TOKENS = 1_500  # a card, with room for thinking; to be measured by the pilot


class CardPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point_hi: str  # the teaching, in a short Hindi sentence
    point_en: str  # the same, in English
    passage: int  # the number of the passage the quote comes from, from 1
    quote: str  # an exact quote from that passage


# What the model returns for one mantra. A comment and not a docstring, so no description goes
# to the model.
class CardOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gist_hi: str
    gist_en: str
    points: list[CardPoint]
    key_terms: list[str]
    topics: list[str]  # topic IDs from the list, such as t012


@dataclass(frozen=True)
class CardPassage:
    passage_id: str
    work_title: str
    lang: str
    text: str


@dataclass(frozen=True)
class MantraForCard:
    mantra_id: str
    mantra_text: str
    pada: str
    deity: str
    seer: str
    metre: str
    passages: tuple[CardPassage, ...] = field(default_factory=tuple)


def item_key(mantra: MantraForCard, prompt_sha: str, model_id: str, topics_version: str) -> str:
    """The batch key of one mantra: its passages, the prompt, the model and the topic list."""
    passages = "|".join(p.passage_id for p in mantra.passages)
    return content_hash(mantra.mantra_id, passages, prompt_sha, model_id, topics_version)


def topic_lines(topics: Sequence[tuple[str, str, str]]) -> str:
    """The topic list as the prompt's fixed part reads it: one `id<TAB>English<TAB>Hindi` line
    per topic. It is the same for every mantra, so it can be cached."""
    return "\n".join(f"{tid}\t{label_en}\t{label_hi}" for tid, label_en, label_hi in topics)


def user_message(mantra: MantraForCard, topics: str = "") -> str:
    """The request: the topic list first, the same in every request, then the mantra and its
    numbered passages."""
    veda, _, ref = mantra.mantra_id.partition("/")
    lines = [f"Mantra reference: {ref}", f"Veda: {veda}"]
    for label, value in (
        ("Mantra", mantra.mantra_text),
        ("Pada form", mantra.pada),
        ("Devata", mantra.deity),
        ("Rishi", mantra.seer),
        ("Chhanda", mantra.metre),
    ):
        if value:
            lines.append(f"{label}: {value}")
    parts = ["TOPICS\n" + topics] if topics else []
    parts += ["MANTRA\n" + "\n".join(lines), "PASSAGES"]
    for number, passage in enumerate(mantra.passages, 1):
        parts.append(f"[{number}] {passage.work_title} ({passage.lang})\n{passage.text}")
    return "\n\n".join(parts)


def card_row(
    mantra: MantraForCard, key: str, output: CardOutput, topic_ids: frozenset[str]
) -> dict[str, Any]:
    """The stored card: the model's text, each point with its passage ID and quote check, and
    the topics split into those in the list and those not."""
    points = []
    for point in output.points:
        passage = (
            mantra.passages[point.passage - 1]
            if 1 <= point.passage <= len(mantra.passages)
            else None
        )
        span = find_quote(passage.text, point.quote) if passage else None
        points.append(
            {
                "point_hi": point.point_hi,
                "point_en": point.point_en,
                "passage_id": passage.passage_id if passage else None,
                "quote": point.quote,
                "quote_ok": span is not None,
                "quote_span": list(span) if span else None,
            }
        )
    known = [t for t in dict.fromkeys(output.topics) if t in topic_ids]
    unknown = [t for t in dict.fromkeys(output.topics) if t not in topic_ids]
    return {
        "card_id": key,
        "mantra_id": mantra.mantra_id,
        "gist_hi": output.gist_hi,
        "gist_en": output.gist_en,
        "points": points,
        "key_terms": output.key_terms,
        "topics": known,
        "topics_unknown": unknown,
        "points_ok": all(p["quote_ok"] for p in points) and bool(points),
        "topics_ok": not unknown,
    }


@dataclass(frozen=True)
class Estimate:
    items: int
    input_tokens: int
    output_tokens: int
    usd: float  # at the batch price, the topic list counted once per request
    usd_worst: float  # every reply at max_tokens


def _tokens(text: str) -> int:
    """Tokens of a text in any mix of scripts: Devanagari at the Hindi and Sanskrit rate, the
    rest at the English rate."""
    devanagari = sum(1 for char in text if "ऀ" <= char <= "ॿ")
    deva_rate = (TOKENS_PER_CHAR["hi"] + TOKENS_PER_CHAR["sa"]) / 2
    return round(devanagari * deva_rate + (len(text) - devanagari) * TOKENS_PER_CHAR["en"])


def estimate(
    mantras: Sequence[MantraForCard],
    *,
    fixed_chars: int,
    usd_in: float,
    usd_out: float,
    batch_discount: float,
    max_tokens: int,
) -> Estimate:
    """The cost of the cards for these mantras. `fixed_chars` is the prompt with the topic
    list, sent with every request; the estimate does not count on caching it."""
    fixed = round(fixed_chars * TOKENS_PER_CHAR_OTHER)
    tokens_in = sum(fixed + _tokens(user_message(m)) for m in mantras)
    tokens_out = OUT_TOKENS * len(mantras)
    usd = (tokens_in * usd_in + tokens_out * usd_out) * batch_discount / 1_000_000
    worst = (tokens_in * usd_in + max_tokens * len(mantras) * usd_out) / 1_000_000
    return Estimate(len(mantras), tokens_in, tokens_out, usd, worst)
