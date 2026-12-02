"""Audit item 6.2 (b): the approved store says, from its cache, whether it could serve anything in
a language and script, so the match need not pay for an embedding when it could not. Only an
answer it would serve whole counts. Invented text only."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from vedic.ops import approved


def row(answer_id: str, text: str, language: str, numbered: bool = True) -> dict[str, Any]:
    sentence = {
        "text": text,
        "citations": [{"passage_id": "p1", "cited_text": "x", "start_block": 0, "end_block": 1}],
    }
    return {
        "approved_answer_id": answer_id,
        "question": "An invented question?",
        "language": language,
        "decision": "answered",
        "status": "approved",
        "vector": [1.0],
        "created": datetime(2026, 12, 1, tzinfo=UTC),
        "decided": datetime(2026, 12, 1, tzinfo=UTC),
        "answer": {
            "sentences": [{"sentence": sentence, "works": ["w1"], "part": None}],
            "references": [{"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented"}],
            "reference_numbers": {"p1": 1} if numbered else {},
        },
    }


async def test_an_empty_store_has_nothing_to_serve() -> None:
    store = approved.DbApprovedStore()
    store._approved = lambda: []  # type: ignore[method-assign]
    assert not await store.has_servable("en", "Latn")


async def test_the_store_knows_each_language_and_script_it_could_serve() -> None:
    store = approved.DbApprovedStore()
    rows = [
        row("deva", "कल्पित टीकाकार दीपक को सेवा मानते हैं।", "hi"),
        row("broken", "An invented answer that lost its numbers.", "en", numbered=False),
    ]
    store._approved = lambda: rows  # type: ignore[method-assign]
    assert await store.has_servable("hi", "Deva")
    assert await store.has_servable("hi", None)  # no script asked: the language is enough
    assert not await store.has_servable("hi", "Latn")  # Roman Hindi: none written so
    assert not await store.has_servable("en", "Latn")  # the English one is not servable
