"""Search-only sets and study cards (B2.1, B2.2; experiments E2 and E3).

The arms `dense_question`, `dense_card` and `kw_card`. Session A's reader,
`vedic.knowledge.for_search`, gives the checked sets and cards of a scope. AI wrote them, so
they only help find mantras and passages. A hit names the mantra, and a set's hit also names
the passage its point is quoted from. The pool and the writer only ever see stored passages,
and no set or card is shown or cited (rule 7).

- A set is embedded as its two questions, Hindi and English, in `query-v1`. That is the format
  a visitor's question is embedded in, so the question arm reuses that vector
  (`embed.SharedQueries`) and makes no call of its own. E2 kept `query-v1` (+0.032, 4 Dec).
  `sym-v1` was not tried: it would need a second embedding of every visitor's question.
- A card is two documents, Hindi and English: its gist, key terms, checked points and listed
  topics, in `doc-v1` titled `<Veda> <reference>, study card`.
- `kw_card` is BM25 over the same two documents, routed by script like `kw_passage`, in
  `indexes/<scope>/cards/`.
- Each kind has its own Qdrant collection, `questions_<scope>` and `cards_<scope>`, loaded
  from the vector archive only. A load never pays; `vedic embed questions|cards` pays.
- A load first passes every text through session D's injection filter (`guard_units`) and
  leaves out a set or card the filter finds unsafe. It refuses while the filter is not ready,
  and stops, loading nothing, if the filter could not check any text.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qm

from vedic.contracts.interfaces import Embedder
from vedic.contracts.models import Hit, Understanding, UnitKind
from vedic.core.ids import parse_mantra_id
from vedic.guard.content import ContentGuard, GuardInput
from vedic.knowledge.for_search import CardForSearch, SetForSearch
from vedic.search.embed import VEDA_NAMES, EmbedItem, format_text, shorten
from vedic.search.keyword import KeywordHit, KeywordIndex, KeywordPassageArm, Script
from vedic.search.keyword import PassageRow as KeywordRow
from vedic.search.qdrant import OVERSAMPLING, UPSERT_BATCH, Forms, MissingVectors
from vedic.search.vectors import VectorArchive

QUESTIONS = "questions"
CARDS = "cards"
QUESTION_FORMAT = "query-v1"
CARD_FORMAT = "doc-v1"
LANGS = ("hi", "en")
# Fixed, so a unit's point ID never changes between loads.
_POINTS = uuid.UUID("6f1c3f4e-6b0d-4c58-9a57-2b8e1d3c7a10")


@dataclass(frozen=True)
class SearchUnit:
    """One embedded text: a set's question in one language, or a card's document."""

    unit: UnitKind  # "question" or "card"
    unit_id: str  # session A's set_id or card_id (rule 10)
    mantra_id: str
    passage_id: str | None  # a set's passage; None for a card
    lang: str
    text: str
    title: str | None = None  # a card's title; a question has none

    def item(self) -> EmbedItem:
        """What is sent to the embedder, which is also the archive key's input."""
        if self.unit == "question":
            return EmbedItem(QUESTION_FORMAT, format_text(QUESTION_FORMAT, self.text))
        return EmbedItem(CARD_FORMAT, format_text(CARD_FORMAT, self.text, self.title))

    def point_id(self) -> str:
        """A UUID made from the kind, the ID and the language: two per set or card."""
        return str(uuid.uuid5(_POINTS, f"{self.unit}:{self.unit_id}:{self.lang}"))


def question_units(sets: Iterable[SetForSearch]) -> list[SearchUnit]:
    """Each set's Hindi and English questions, in the order given. An empty one is left out."""
    units: list[SearchUnit] = []
    for one in sets:
        for lang, text in (("hi", one.question_hi), ("en", one.question_en)):
            if text.strip():
                units.append(
                    SearchUnit("question", one.set_id, one.mantra_id, one.passage_id, lang,
                               text.strip())
                )  # fmt: skip
    return units


def card_title(mantra_id: str) -> str:
    """`Rigveda 1.1.1, study card`."""
    veda, parts = parse_mantra_id(mantra_id)
    return f"{VEDA_NAMES[veda]} {'.'.join(str(part) for part in parts)}, study card"


def card_text(card: CardForSearch, lang: str) -> str:
    """A card's document in one language: gist, key terms, checked points and topics, one to a
    line. Key terms are the same in both languages."""
    hindi = lang == "hi"
    lines = [
        card.gist_hi if hindi else card.gist_en,
        ", ".join(card.key_terms),
        *(point.point_hi if hindi else point.point_en for point in card.exact_points),
        ", ".join(topic.label_hi if hindi else topic.label_en for topic in card.listed_topics),
    ]
    return "\n".join(line.strip() for line in lines if line and line.strip())


def card_units(cards: Iterable[CardForSearch]) -> list[SearchUnit]:
    """Each card's Hindi and English documents. A card with nothing in one language has no
    document in it."""
    units: list[SearchUnit] = []
    for card in cards:
        title = card_title(card.mantra_id)
        for lang in LANGS:
            text = card_text(card, lang)
            if text:
                units.append(
                    SearchUnit("card", card.card_id, card.mantra_id, None, lang, text, title)
                )
    return units


def card_rows(units: Iterable[SearchUnit]) -> Iterator[KeywordRow]:
    """The card documents as keyword rows, keyed by card ID. Hindi goes to the Devanagari
    index and English to the English one, so a card ID is once in each."""
    for unit in units:
        yield KeywordRow(unit.unit_id, unit.mantra_id, unit.lang, unit.text)


def missing_units(
    units: Sequence[SearchUnit], archive: VectorArchive, *, model_id: str
) -> list[str]:
    """The units with no archived vector. A load calls this before it touches Qdrant (4.4)."""
    return [u.unit_id for u in units if u.item().key(model_id) not in archive]


@dataclass(frozen=True)
class Guarded:
    """What the injection filter leaves of the units before they are indexed (ARCHITECTURE
    13: the filter runs on AI-written sets and cards before they are indexed; #168)."""

    kept: list[SearchUnit]
    unsafe: frozenset[str]  # the sets or cards left out, by ID, in every language
    failures: dict[str, int]  # texts the classifier could not score, by the guard's reason

    @property
    def not_checked(self) -> int:
        """Texts the classifier could not score. A load stops on any (batch jobs fail loudly)."""
        return sum(self.failures.values())


def guarded_text(unit: SearchUnit) -> str:
    """What the filter scores: the unit's own text, a card's title above it."""
    return unit.text if unit.title is None else f"{unit.title}\n{unit.text}"


async def guard_units(units: Sequence[SearchUnit], guard: ContentGuard) -> Guarded:
    """Each unit's text through session D's content guard, as a set or a card. One unsafe text
    leaves its whole set or card out, in both languages. A text the classifier could not score
    is counted by the guard's reason, and the pass goes on to the end, so the caller sees every
    failure at once and stops (#348: a failure is a fault of the setup, not of one text)."""
    unsafe: set[str] = set()
    failures: Counter[str] = Counter()
    for unit in units:
        if unit.unit_id in unsafe:
            continue
        kind: Literal["set", "card"] = "set" if unit.unit == "question" else "card"
        verdict = await guard.check(
            GuardInput(kind=kind, text=guarded_text(unit), item_id=unit.unit_id)
        )
        if verdict.outcome == "unsafe":
            unsafe.add(unit.unit_id)
        elif verdict.outcome == "not_checked":
            failures[verdict.reason] += 1
    kept = [unit for unit in units if unit.unit_id not in unsafe]
    return Guarded(kept=kept, unsafe=frozenset(unsafe), failures=dict(failures))


def unit_points(
    units: Sequence[SearchUnit], archive: VectorArchive, *, model_id: str, dim: int
) -> list[qm.PointStruct]:
    """Each unit with its archived vector, shortened to `dim`, as a list. Raises before making
    any point if one vector is missing: a load never pays. For a small set; a load streams
    them with `iter_unit_points`."""
    return list(iter_unit_points(units, archive, model_id=model_id, dim=dim))


def iter_unit_points(
    units: Sequence[SearchUnit], archive: VectorArchive, *, model_id: str, dim: int
) -> Iterator[qm.PointStruct]:
    """Each unit with its archived vector, shortened to `dim`, a batch at a time, so a load
    never holds them all (4.4: the full library's sets would be millions of points). Raises
    before yielding anything if one vector is missing."""
    keys = [unit.item().key(model_id) for unit in units]
    missing = [u.unit_id for u, key in zip(units, keys, strict=True) if key not in archive]
    if missing:
        raise MissingVectors(missing)
    for start in range(0, len(units), UPSERT_BATCH):
        chunk = units[start : start + UPSERT_BATCH]
        vectors = archive.get(keys[start : start + UPSERT_BATCH])
        for unit, vector in zip(chunk, vectors, strict=True):
            payload = {
                "unit_id": unit.unit_id,
                "mantra_id": unit.mantra_id,
                "passage_id": unit.passage_id,
                "lang": unit.lang,
            }
            yield qm.PointStruct(
                id=unit.point_id(), vector=shorten(vector.tolist(), dim), payload=payload
            )


@dataclass(frozen=True)
class UnitHit:
    unit_id: str
    mantra_id: str
    passage_id: str | None
    score: float


async def search_units(
    client: AsyncQdrantClient, alias: str, vector: Sequence[float], k: int
) -> list[UnitHit]:
    """The nearest units, best first, with the quantized vectors rescored."""
    found = await client.query_points(
        alias,
        query=list(vector),
        limit=k,
        with_payload=["unit_id", "mantra_id", "passage_id"],
        search_params=qm.SearchParams(
            quantization=qm.QuantizationSearchParams(rescore=True, oversampling=OVERSAMPLING)
        ),
    )
    hits: list[UnitHit] = []
    for point in found.points:
        if point.payload is None:
            continue
        passage = point.payload.get("passage_id")
        hits.append(
            UnitHit(
                str(point.payload["unit_id"]),
                str(point.payload["mantra_id"]),
                None if passage is None else str(passage),
                float(point.score),
            )
        )
    return hits


class DenseUnitArm:
    """`dense_question` or `dense_card`: the question's forms against a collection of units.

    Its embedder should be the `SharedQueries` the passage arm uses, so the question is
    embedded once for every dense arm. `forms` follows `embedding.query_forms`, as for passages.
    """

    def __init__(
        self,
        client: AsyncQdrantClient,
        embedder: Embedder,
        alias: str,
        *,
        name: str,
        unit: UnitKind,
        forms: Forms = "typed",
    ) -> None:
        self.name = name
        self._client = client
        self._embedder = embedder
        self._alias = alias
        self._unit: UnitKind = unit
        self._forms: Forms = forms

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        texts = (
            understanding.forms.all() if self._forms == "all" else [understanding.forms.original]
        )
        vectors = await self._embedder.embed_queries(texts)
        hits: list[Hit] = []
        for vector in vectors:
            found = await search_units(self._client, self._alias, vector, k)
            hits.extend(
                Hit(
                    arm=self.name,
                    unit=self._unit,
                    unit_id=hit.unit_id,
                    mantra_id=hit.mantra_id,
                    passage_id=hit.passage_id,
                    rank=rank,
                    score=hit.score,
                )
                for rank, hit in enumerate(found, 1)
            )
        return hits


def dense_question_arm(
    client: AsyncQdrantClient, embedder: Embedder, alias: str, forms: Forms = "typed"
) -> DenseUnitArm:
    return DenseUnitArm(
        client, embedder, alias, name="dense_question", unit="question", forms=forms
    )


def dense_card_arm(
    client: AsyncQdrantClient, embedder: Embedder, alias: str, forms: Forms = "typed"
) -> DenseUnitArm:
    return DenseUnitArm(client, embedder, alias, name="dense_card", unit="card", forms=forms)


class KeywordCardArm(KeywordPassageArm):
    """The `kw_card` arm: each form against the card documents, by script. A hit names the
    card and its mantra, never a passage."""

    name = "kw_card"

    def __init__(self, indexes: Mapping[Script, KeywordIndex]) -> None:
        super().__init__(indexes)

    def _hit(self, hit: KeywordHit, rank: int) -> Hit:
        return Hit(
            arm=self.name,
            unit="card",
            unit_id=hit.passage_id,
            mantra_id=hit.mantra_id,
            passage_id=None,
            rank=rank,
            score=hit.score,
        )
