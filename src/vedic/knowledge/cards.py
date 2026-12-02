"""Study cards (task A2.4): one card per mantra, written by Sonnet from the mantra and every
Hindi, Sanskrit and English commentary on it (ARCHITECTURE 4.3 and the card paragraph of 5).

A card holds a short gist in Hindi and in English, the teaching points, the key terms and the
topics chosen from the topic list. Each teaching point carries an exact quote and the number of
the passage it came from. Code maps that number to the passage ID (the model never writes an
ID or a reference, rule 5) and checks the quote word for word (rule 6). Cards are search-only:
never shown, never cited (rule 7).

A card is keyed by a hash of its mantra's passages, the prompt, the model and the topic list
(rule 10), so a mantra whose card is done is never paid for twice.

The 776 left-out Atharvaveda mantras of D-66 are sent without their deity, seer and metre
cells, which stand in other columns in the export. Their key holds a mark of that, so a card
written before with the cells is not done for them, and the card says it was written so (4.5).

The topic list goes to the gateway as the batch's shared text (#121): first in each request, as
its own block, and cached with the prompt file. Each item's own text starts with the mantra.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.core.ids import content_hash
from vedic.knowledge.textkeys import find_quote
from vedic.library.shifted import LEFT_OUT_KEY, is_left_out

PROMPT = ("cards", 1)
ROLE = "cards"
PILOT_SEED = "7"
# Tokens per character, as C measured on #73. The fixed part (prompt and topic list) is a mix.
TOKENS_PER_CHAR = {"en": 1 / 2.77, "hi": 1 / 1.34, "sa": 1 / 1.20}
TOKENS_PER_CHAR_OTHER = 1 / 1.6
OUT_TOKENS = 1_500  # a card, with room for thinking; to be measured by the pilot
# The share of requests that read the prompt file and the topic list from the cache. In a batch
# hits are best effort, 30 to 98 % by the provider's batch page (D on #121). The pilot of 200
# cards read it in 199 requests (D on #140); the estimate takes a little less, to err high.
CACHE_HIT = 0.90
# A topic ID with its leading zeros dropped, such as t66 for t066 (5 of the pilot's cards, D on
# #140). The list writes every ID with three digits (`vedic.knowledge.topics`).
_SHORT_TOPIC = re.compile(r"t(\d{1,2})")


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


def item_key(mantra: MantraForCard, prompt_sha: str, model_id: str, shared_sha: str) -> str:
    """The batch key of one mantra: its passages, the prompt, the model and the topic list, by
    the hash of the shared text, so an edited list makes new keys even under the same version.
    A left-out mantra's key holds the mark of D-66 too (4.5)."""
    passages = "|".join(p.passage_id for p in mantra.passages)
    parts = [mantra.mantra_id, passages, prompt_sha, model_id, shared_sha]
    if is_left_out(mantra.mantra_id):
        parts.append(LEFT_OUT_KEY)
    return content_hash(*parts)


def topic_lines(topics: Sequence[tuple[str, str, str]]) -> str:
    """The topic list as the prompt reads it: one `id<TAB>English<TAB>Hindi` line per topic."""
    return "\n".join(f"{tid}\t{label_en}\t{label_hi}" for tid, label_en, label_hi in topics)


def shared_text(topics: str) -> str:
    """The batch's shared text: the TOPICS block, the same in every request of a topic list."""
    return "TOPICS\n" + topics


def user_message(mantra: MantraForCard) -> str:
    """One mantra's own text: the mantra and its numbered passages. The TOPICS block comes
    before it, as the batch's shared text. A left-out mantra goes without its deity, seer and
    metre (D-66, 4.5)."""
    veda, _, ref = mantra.mantra_id.partition("/")
    lines = [f"Mantra reference: {ref}", f"Veda: {veda}"]
    details = (
        ()
        if is_left_out(mantra.mantra_id)
        else (
            ("Devata", mantra.deity),
            ("Rishi", mantra.seer),
            ("Chhanda", mantra.metre),
        )
    )
    for label, value in (("Mantra", mantra.mantra_text), ("Pada form", mantra.pada), *details):
        if value:
            lines.append(f"{label}: {value}")
    parts = ["MANTRA\n" + "\n".join(lines), "PASSAGES"]
    for number, passage in enumerate(mantra.passages, 1):
        parts.append(f"[{number}] {passage.work_title} ({passage.lang})\n{passage.text}")
    return "\n\n".join(parts)


def topic_id(written: str) -> str:
    """A topic ID as the list writes it: a short one such as t66 becomes t066. Anything else
    stays as the model wrote it, so an ID not in the list is still found unknown."""
    short = _SHORT_TOPIC.fullmatch(written)
    return f"t{int(short.group(1)):03d}" if short else written


def card_row(
    mantra: MantraForCard,
    key: str,
    output: CardOutput,
    topic_ids: frozenset[str],
    *,
    topics_version: str,
) -> dict[str, Any]:
    """The stored card: the model's text, each point with its passage ID and quote check, and
    the topics split into those in the list and those not, with the list's version, so that
    search can name the topics (`vedic.knowledge.for_search`)."""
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
    topics = list(dict.fromkeys(topic_id(t) for t in output.topics))
    known = [t for t in topics if t in topic_ids]
    unknown = [t for t in topics if t not in topic_ids]
    return {
        "card_id": key,
        "mantra_id": mantra.mantra_id,
        "gist_hi": output.gist_hi,
        "gist_en": output.gist_en,
        "points": points,
        "key_terms": output.key_terms,
        "topics": known,
        "topics_unknown": unknown,
        "topics_version": topics_version,
        "points_ok": all(p["quote_ok"] for p in points) and bool(points),
        "topics_ok": not unknown,
        # Written without the deity, seer and metre of a left-out mantra (D-66, 4.5). Search
        # uses a left-out mantra's card only when this is true.
        "details_left_out": is_left_out(mantra.mantra_id),
    }


def exact_points(row: dict[str, Any]) -> list[dict[str, Any]]:
    """The points of a stored card that search may use: each with its passage and its quote
    found word for word there (rule 6, A2.4's "done when"). A failing point stays in the file
    for the record and is left out here."""
    return [point for point in row["points"] if point["quote_ok"] and point["passage_id"]]


def listed_topics(row: dict[str, Any], topic_ids: frozenset[str]) -> list[str]:
    """The topics of a stored card that search may use: those in the list (A2.4's "done when").
    A card stored before `topic_id` (the pilot's, #140) may hold a short ID among its unknown
    topics, so both fields are read through it again, and no card is paid for twice."""
    written = [*row["topics"], *row["topics_unknown"]]
    return [t for t in dict.fromkeys(topic_id(t) for t in written) if t in topic_ids]


@dataclass(frozen=True)
class Estimate:
    items: int
    input_tokens: int
    output_tokens: int
    usd: float  # at the batch price, CACHE_HIT of the fixed part read from the cache
    usd_no_cache: float  # the same with every request a cache write
    usd_worst: float  # every fixed token a cache write at full price, every reply at max_tokens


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
    usd_cache_write: float,
    usd_cache_read: float,
    batch_discount: float,
    max_tokens: int,
    cache_hit: float = CACHE_HIT,
) -> Estimate:
    """The cost of the cards for these mantras. `fixed_chars` is the prompt file with the topic
    list, sent with every request and cached together. A request that reads them from the cache
    pays the cache read price for them, any other one the 5-minute cache write price. The batch
    discount covers cache reads and writes too (the provider's pricing page, 30 Nov 2026)."""
    count = len(mantras)
    fixed = round(fixed_chars * TOKENS_PER_CHAR_OTHER) * count
    own = sum(_tokens(user_message(m)) for m in mantras)
    tokens_out = OUT_TOKENS * count

    def dollars(hit: float) -> float:
        fixed_usd = fixed * (hit * usd_cache_read + (1 - hit) * usd_cache_write)
        return (own * usd_in + fixed_usd + tokens_out * usd_out) * batch_discount / 1_000_000

    worst = (
        fixed * max(usd_in, usd_cache_write) + own * usd_in + max_tokens * count * usd_out
    ) / 1_000_000
    return Estimate(count, fixed + own, tokens_out, dollars(cache_hit), dollars(0.0), worst)
