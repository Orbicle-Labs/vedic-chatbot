"""Live calls through the gateway. Paid: never runs in CI or in a plain pytest run.

    uv run pytest -m paid tests/integration/llm -s

One Haiku call (about $0.0001) and one embedding call of two short texts (well under $0.0001).
Both are logged to the real call log, ../vedic-local/work/ops/llm_calls.jsonl. Invented text only.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from vedic.llm import complete, embed, ledger
from vedic.llm.config import model_book

pytestmark = pytest.mark.paid

FIXTURE_PROMPTS = Path(__file__).resolve().parents[2] / "fixtures" / "prompts"


def _logged(call_id: str) -> list[ledger.CallRecord]:
    return [record for record in ledger.read()[0] if record.call_id == call_id]


async def test_one_haiku_call_runs_and_its_cost_is_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(FIXTURE_PROMPTS))
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")

    reply = await complete("understand", ("ping", 1), "Is the line open?")

    assert reply.model == model_book().claude["haiku"].id
    assert reply.stop_reason == "end_turn"
    assert reply.text.strip()
    assert reply.cost_usd > 0
    [line] = [record for record in _logged(reply.call_id) if record.status == "ok"]
    assert line.cost_usd == reply.cost_usd
    print(
        f"\nHAIKU call={reply.call_id} attempts={reply.attempts} stop={reply.stop_reason} "
        f"in={reply.usage.input_tokens} out={reply.usage.output_tokens} "
        f"thinking={reply.usage.thinking_tokens} cost=${reply.cost_usd:.6f} "
        f"complete={reply.cost_complete} ms={reply.duration_ms}"
    )


async def test_two_texts_in_one_embed_call_give_two_different_vectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not model_book().gemini_paid_tier:
        pytest.skip("live Gemini calls wait for providers.gemini_paid_tier (issue #12)")
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    texts = [
        "An invented sentence about a lamp left burning by a river at dawn.",
        "A second invented line, about counting smooth stones in a dry field.",
    ]

    result = await embed(texts, dim=768)

    assert len(result.vectors) == 2
    assert all(len(vector) == 768 for vector in result.vectors)
    assert result.vectors[0] != result.vectors[1]
    norms = [math.sqrt(sum(x * x for x in vector)) for vector in result.vectors]
    [line] = [record for record in _logged(result.call_id) if record.status == "ok"]
    assert line.items == 2
    print(
        f"\nEMBED call={result.call_id} attempts={result.attempts} dim={result.dim} "
        f"tokens={result.input_tokens} cost=${result.cost_usd:.8f} complete={result.cost_complete} "
        f"ms={result.duration_ms} norms={[round(n, 4) for n in norms]}"
    )
