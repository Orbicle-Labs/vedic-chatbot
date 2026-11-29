"""The embedding job: one vector per searched record, for the model of the ``embed`` role.

    uv run vedic embed run --pilot 1000     about 1,000 mantras first
    uv run vedic embed run                  everything still missing

Only records without a vector for their current text are sent, so a rerun after a library
rebuild pays only for changed text. The job prints its size and cost and waits for a yes.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.llm import Gateway
from vedic.llm.config import ModelSpec
from vedic.llm.pricing import estimate_usd
from vedic.search.vectors import PostgresVectorStore, VectorRow

# Claude tokens per character, measured in C2. Gemini's tokenizer is close enough for an
# estimate; Spike B replaces these with measured numbers.
TOKENS_PER_CHAR = {"en": 0.38, "hi": 0.732, "sa": 0.848}
DEFAULT_TOKENS_PER_CHAR = 0.85
VEDA_NAMES = {"rig": "Rigveda", "sama": "Samaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"}


@dataclass(frozen=True, slots=True)
class PendingRecord:
    record_id: str
    mantra_id: str
    text_hash: str
    lang: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class Estimate:
    records: int
    characters: int
    tokens: int
    usd: float


_PENDING = text(
    """
    SELECT r.record_id, r.mantra_id, r.text_hash, r.lang, w.title, m.veda, m.ref,
           string_agg(f.text, E'\\n\\n' ORDER BY f.field_no) AS body
    FROM lib.records r
    JOIN lib.fields f ON f.record_id = r.record_id
    JOIN lib.works w ON w.work_id = r.work_id
    JOIN lib.mantras m ON m.mantra_id = r.mantra_id
    LEFT JOIN kb.vectors v
      ON v.kind = 'record' AND v.item_id = r.record_id AND v.model = :model
     AND v.text_hash = r.text_hash
    WHERE r.searched AND v.item_id IS NULL
      AND (CAST(:mantras AS text[]) IS NULL OR r.mantra_id = ANY(CAST(:mantras AS text[])))
    GROUP BY r.record_id, r.mantra_id, r.text_hash, r.lang, w.title, m.veda, m.ref
    ORDER BY r.record_id
    """
)


async def pending_records(
    engine: AsyncEngine, *, model: str, mantras: Sequence[str] | None, max_chars: int
) -> list[PendingRecord]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            _PENDING, {"model": model, "mantras": list(mantras) if mantras else None}
        )
        return [
            PendingRecord(
                record_id=record_id,
                mantra_id=mantra_id,
                text_hash=text_hash,
                lang=lang,
                title=f"{VEDA_NAMES[veda]} {ref.replace('/', '.')} | {title}",
                text=body[:max_chars],
            )
            for record_id, mantra_id, text_hash, lang, title, veda, ref, body in rows
        ]


def estimate(records: Sequence[PendingRecord], model: ModelSpec) -> Estimate:
    characters = sum(len(record.text) + len(record.title) for record in records)
    tokens = int(
        sum(
            (len(record.text) + len(record.title))
            * TOKENS_PER_CHAR.get(record.lang, DEFAULT_TOKENS_PER_CHAR)
            for record in records
        )
    )
    return Estimate(len(records), characters, tokens, estimate_usd(model, input_tokens=tokens))


def pilot_mantras(all_ids: Sequence[str], must_have: Sequence[str], size: int) -> list[str]:
    """A fixed sample: the given mantras first, then others in a stable hashed order."""
    known = set(all_ids)
    chosen = list(dict.fromkeys(m for m in must_have if m in known))
    taken = set(chosen)
    rest = sorted(
        (m for m in all_ids if m not in taken),
        key=lambda m: hashlib.sha256(m.encode("utf-8")).hexdigest(),
    )
    return (chosen + rest)[:size]


async def embed_records(
    records: Sequence[PendingRecord],
    *,
    gateway: Gateway,
    store: PostgresVectorStore,
    model: str,
    batch_size: int,
    concurrency: int = 4,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Embed and store the records. Returns how many were stored."""
    batches = [records[i : i + batch_size] for i in range(0, len(records), batch_size)]
    gate = asyncio.Semaphore(concurrency)
    done = 0

    async def one(batch: Sequence[PendingRecord]) -> None:
        nonlocal done
        async with gate:
            vectors = await gateway.embed(
                [record.text for record in batch],
                purpose="document",
                titles=[record.title for record in batch],
            )
            await store.upsert(
                [
                    VectorRow("record", r.record_id, r.mantra_id, model, r.text_hash, vector)
                    for r, vector in zip(batch, vectors, strict=True)
                ]
            )
            done += len(batch)
            if progress:
                progress(done, len(records))

    await asyncio.gather(*(one(batch) for batch in batches))
    return done
