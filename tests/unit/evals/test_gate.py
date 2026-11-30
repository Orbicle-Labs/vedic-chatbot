"""The CI gate (D2.3): twenty invented questions through session C's pipeline, replayed from
tests/fixtures/gate with no paid call. A changed outcome fails it; see vedic.evals.gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.evals import gate
from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV


async def test_the_gate_replays_twenty_questions_as_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MODE_ENV, "replay")  # a missing recording is an error, never a paid call
    monkeypatch.setenv(RECORDINGS_ENV, str(gate.RECORDINGS))
    monkeypatch.setenv("VEDIC_LLM_LEDGER", str(tmp_path / "llm_calls.jsonl"))
    outcomes = await gate.run_gate()
    assert len(outcomes) == len(gate.QUESTIONS) == 20
    assert gate.problems(outcomes) == []
    changed = gate.differences(gate.load_expected(), outcomes)
    assert changed == [], (
        "An outcome changed. If a prompt changed, record again: "
        "uv run vedic eval gate --record --max-usd 1"
    )


def test_the_kept_outcomes_cover_answers_declines_and_small_talk() -> None:
    kept = {o.qid: o for o in gate.load_expected()}
    decisions = {o.decision for o in kept.values()}
    assert {"answered", "declined"} <= decisions
    answered = [o for o in kept.values() if o.decision in ("answered", "partial")]
    assert len(answered) >= 10 and all(o.sentences > 0 for o in answered)
    assert all(not o.wrong_references and not o.inexact_quotes for o in kept.values())
    # the gate's library is invented: three works, twelve passages, all in English
    assert len(gate.PASSAGES) == 12 and len(gate.WORKS) == 3
