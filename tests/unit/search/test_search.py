"""Keyword indexes, lookups, fusion and the fused search. Invented text."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from vedic.core.config import SearchConfig
from vedic.core.translit import loose_key, name_key, stem
from vedic.llm import Gateway, MemoryCallLog, load_models_config
from vedic.llm.providers.scripted import ScriptedProvider
from vedic.search.embed import PendingRecord, estimate, pilot_mantras
from vedic.search.fusion import rrf, unique_in_order
from vedic.search.indexes import MantraInfo, collect_names, collect_words
from vedic.search.keyword import KeywordIndex
from vedic.search.search import search
from vedic.search.vectors import VectorHit, to_literal

CONFIG = SearchConfig(rrf_k=60, vector_top_k=10, keyword_top_k=10, candidates=5)


def test_rank_fusion_rewards_agreement_and_breaks_ties_by_id() -> None:
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]], k=60)
    assert [item for item, _ in fused][:2] == ["a", "b"]  # tie on score, broken by id
    assert [item for item, _ in fused][2:] == ["c", "d"]
    assert unique_in_order(["x", None, "x", "y"]) == ["x", "y"]


def test_a_keyword_index_saves_loads_and_ranks(tmp_path: Path) -> None:
    index = KeywordIndex.build(["m1", "m2"], ["river mountain wind", "lotus sun light"])
    index.save(tmp_path / "kw")
    loaded = KeywordIndex.load(tmp_path / "kw")
    hits = loaded.search("sun and lotus", 5)
    assert [hit.item_id for hit in hits] == ["m2"]
    assert loaded.search("nothing matches", 5) == []


def test_names_match_across_scripts_and_endings() -> None:
    assert stem(loose_key("अग्निः")) == stem(loose_key("agni")) == stem(loose_key("Agnim"))
    assert name_key("Vishve Devah") == name_key("विश्वे देवाः")


def _info(mantra_id: str, devata: str, pada: str = "") -> MantraInfo:
    return MantraInfo(mantra_id, "", pada, devata, "", "", mantra_id)


def test_names_and_words_are_collected_per_mantra() -> None:
    mantras = [
        _info("rig/1/1/1", "अग्निः", "कमलम् । जलम्"),
        _info("rig/1/1/2", "अग्नि देवता, इन्द्रः"),
    ]
    names = {(entry.kind, entry.key): entry.mantra_ids for entry in collect_names(mantras)}
    assert names[("devata", name_key("agni"))] == ("rig/1/1/1", "rig/1/1/2")
    assert names[("devata", name_key("indra"))] == ("rig/1/1/2",)
    assert collect_words(mantras)["कमलम्"] == ["rig/1/1/1"]


def test_the_pilot_takes_the_given_mantras_first_then_a_fixed_sample() -> None:
    every = [f"rig/1/1/{n}" for n in range(1, 50)]
    first = pilot_mantras(every, ["rig/1/1/7", "unknown"], 10)
    assert first[0] == "rig/1/1/7" and len(first) == 10
    assert first == pilot_mantras(every, ["rig/1/1/7"], 10)


def test_the_embedding_estimate_uses_language_rates() -> None:
    model = load_models_config().models["gemini-embed"]
    records = [PendingRecord("r", "m", "h", "hi", "title", "क" * 1000)]
    planned = estimate(records, model)
    assert planned.records == 1 and planned.tokens > 700
    assert planned.usd > 0


def test_vectors_are_written_as_pgvector_text() -> None:
    assert to_literal([0.5, -1.0, 0.125]) == "[0.5,-1,0.125]"


class FakeVectors:
    def __init__(self, hits: list[VectorHit]) -> None:
        self.hits = hits

    async def nearest(
        self, vector: Sequence[float], *, model: str, k: int, kind: str = "record"
    ) -> list[VectorHit]:
        return self.hits[:k]


async def test_fused_search_combines_keyword_and_vector_ranks() -> None:
    from vedic.search.indexes import Indexes

    ids = ["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"]
    index = KeywordIndex.build(ids, ["lotus purity", "river wind", "tree seed"])
    indexes = Indexes("t", index, index, {}, [], {})
    vectors = FakeVectors(
        [
            VectorHit("rec-a", "rig/1/1/3", 0.1, 1),
            VectorHit("rec-b", "rig/1/1/1", 0.2, 2),
            VectorHit("rec-c", "rig/1/1/3", 0.3, 3),
        ]
    )
    provider = ScriptedProvider()
    gateway = Gateway.with_providers(
        load_models_config(), {"google": provider, "anthropic": provider}, call_log=MemoryCallLog()
    )
    result = await search(
        ["lotus"],
        indexes=indexes,
        vectors=vectors,
        gateway=gateway,
        config=CONFIG,
        vector_model="gemini-embed",
    )
    by_id = {c.mantra_id: c for c in result.candidates}
    assert result.candidates[0].mantra_id == "rig/1/1/1"  # found by both
    assert by_id["rig/1/1/1"].keyword_rank == 1 and by_id["rig/1/1/1"].vector_rank == 2
    assert by_id["rig/1/1/3"].record_ids == ("rec-a", "rec-c")
    keyword_only = await search(
        ["lotus"], indexes=indexes, vectors=None, gateway=None, config=CONFIG, vector_model=None
    )
    assert [c.mantra_id for c in keyword_only.candidates] == ["rig/1/1/1"]
