"""Search for one scope, wired: the arms, their indexes, the store, the retriever and the selector.

    service = await build_search("full")
    candidates = await service.retriever.retrieve(understanding)
    selection = await service.selector.select(understanding, candidates)

- `exact_mantra` always: its index is built from `mantras_for_lookup(scope)`, about 6 seconds
  for 20,380 mantras, so build the service once and keep it.
- `kw_passage` when the keyword indexes of the scope exist (`vedic index keyword`).
- `kw_roman` when that build holds the Roman copy (B2.4; kept by experiment E5).
- `dense_passage` only when asked for and its Qdrant collection exists (`vedic index load`).
- `dense_translation` the same way, over the search-only copies (B2.6), when `translations_<scope>`
  exists. It runs only if `config/pipeline.yaml` enables it.
- `dense_question` and `dense_card` the same way, over `questions_<scope>` and `cards_<scope>`,
  and `kw_card` when `indexes/<scope>/cards/` exists (B2.1, B2.2). Each runs only if enabled.

A dense search embeds the question, which is a live Gemini call, once for every dense arm
(`SharedQueries`). Without any dense arm, fusion uses the weights measured without vectors
(`fusion.without_dense`, #144).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import structlog
from qdrant_client import AsyncQdrantClient

from vedic.contracts.interfaces import SearchArm
from vedic.core.config import get_settings, load_config
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.search.embed import GeminiEmbedder, SharedQueries
from vedic.search.exact import ExactMantraArm, MantraText, MantraTextIndex
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.qdrant import DensePassageArm, Forms, pipeline_dim
from vedic.search.retriever import PipelineRetriever, RetrieverSettings
from vedic.search.select import HaikuSelector
from vedic.search.sets_cards import (
    CARDS,
    QUESTIONS,
    KeywordCardArm,
    dense_card_arm,
    dense_question_arm,
)
from vedic.search.store import DbPassageStore
from vedic.search.translations import COLLECTION as TRANSLATIONS
from vedic.search.translations import DenseTranslationArm

log = structlog.get_logger("vedic.search")


def indexes_root(scope: Scope) -> Path:
    return get_settings().work_dir / "indexes" / scope


def vectors_root(model_id: str) -> Path:
    return get_settings().work_dir / "vectors" / model_id


def dense_alias(scope: Scope, collection: str = "passages") -> str:
    return f"{collection}_{scope}"


def exact_index(scope: Scope) -> MantraTextIndex:
    rows = lib_read.mantras_for_lookup(scope)
    return MantraTextIndex(
        MantraText(row.mantra_id, row.text, row.pada, row.text_accented) for row in rows
    )


async def _exists(qdrant: AsyncQdrantClient, alias: str) -> bool:
    """True when the collection is there. If Qdrant cannot be reached, the service still
    starts without that dense arm: the exact and keyword arms answer, with the weights measured
    without vectors (`fusion.without_dense`), and the failure is logged (#152). The client
    belongs to the caller, who closes it when no dense arm was wired (session C, #155)."""
    try:
        return bool(await qdrant.collection_exists(alias))
    except Exception as error:  # any failure to reach Qdrant; the service must still start
        log.warning("dense_unavailable", collection=alias, error=type(error).__name__)
        return False


@dataclass(frozen=True)
class SearchService:
    retriever: PipelineRetriever
    selector: HaikuSelector
    arms: tuple[str, ...]  # the arms wired and enabled in config/pipeline.yaml, for the log


async def build_search(
    scope: Scope,
    *,
    qdrant: AsyncQdrantClient | None = None,
    dense: bool = False,
    settings: RetrieverSettings | None = None,
) -> SearchService:
    """The wired search of a scope. `settings` replaces config/pipeline.yaml's for a measured
    run; `service.retriever.with_settings` makes such a copy without building again."""
    arms: list[SearchArm] = [ExactMantraArm(await asyncio.to_thread(exact_index, scope))]
    keyword = load_indexes(indexes_root(scope))
    if keyword:
        arms.append(KeywordPassageArm(keyword))
    if "roman" in keyword:
        arms.append(KeywordRomanArm(keyword["roman"]))
    card_keyword = load_indexes(indexes_root(scope) / CARDS)
    if card_keyword:
        arms.append(KeywordCardArm(card_keyword))
    if dense and qdrant is not None:
        arms.extend(await _dense_arms(scope, qdrant))
    settings = settings or RetrieverSettings.from_pipeline()
    retriever = PipelineRetriever(arms, DbPassageStore(scope), settings)
    used = tuple(arm.name for arm in arms if arm.name in settings.weights)
    version = int(load_config("pipeline")["select"].get("prompt_version", 1))
    return SearchService(retriever, HaikuSelector(version), used)


async def _dense_arms(scope: Scope, qdrant: AsyncQdrantClient) -> list[SearchArm]:
    """Every dense arm whose collection exists, all on one `SharedQueries`, so a question is
    embedded once for all of them (A on #149)."""
    forms = load_config("pipeline")["embedding"].get("query_forms", "all")
    if forms not in ("all", "typed"):
        raise ValueError(f"embedding.query_forms is 'all' or 'typed', not {forms!r}")
    chosen = cast(Forms, forms)
    embedder = SharedQueries(GeminiEmbedder(pipeline_dim()))
    arms: list[SearchArm] = []
    if await _exists(qdrant, alias := dense_alias(scope)):
        arms.append(DensePassageArm(qdrant, embedder, alias, chosen))
    if await _exists(qdrant, alias := dense_alias(scope, TRANSLATIONS)):
        arms.append(DenseTranslationArm(qdrant, embedder, alias))
    if await _exists(qdrant, alias := dense_alias(scope, QUESTIONS)):
        arms.append(dense_question_arm(qdrant, embedder, alias, chosen))
    if await _exists(qdrant, alias := dense_alias(scope, CARDS)):
        arms.append(dense_card_arm(qdrant, embedder, alias, chosen))
    return arms
