"""Session D's gate as the chat page receives it, for the page's tests: the twenty questions, the
deep cases the gate keeps, and the named-mantra cases it keeps (M1: the mantra line).

It replays tests/fixtures/gate with no paid call (replay mode fails on a missing recording),
passes every pipeline event through the API's `client_event`, and writes gate_streams.json beside
this file, with the gate's kept outcome next to each stream. A detailed case also carries the
plain answer its button sits under, as the gate asks it. Invented text only: the gate's library
and questions are invented. Run it again after session D records the gate again:

    uv run python web/test/fixtures/gate_streams.py

A path as its one argument writes there instead, for a look before the file is replaced.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

OUT = Path(__file__).with_name("gate_streams.json")
SOURCE = (
    "Session D's gate (tests/fixtures/gate), replayed with no paid call and passed through "
    "vedic.api.stream.client_event: the twenty questions, the kept deep cases and the kept "
    "named-mantra cases. Made by "
    "web/test/fixtures/gate_streams.py."
)


def _steady(event: dict[str, Any]) -> dict[str, Any]:
    """The event without its run time, so the file changes only when an answer changes."""
    data = event["data"]
    if isinstance(data, dict) and "elapsed_ms" in data:
        data = {**data, "elapsed_ms": None}
    return {"event": event["event"], "data": data}


async def _stream(
    question: str,
    request_id: str,
    services: Any,
    *,
    detailed: bool = False,
    earlier: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    """One answer as the page receives it, asked as the gate asks it (the same request ID)."""
    from vedic.answer.pipeline import answer_question
    from vedic.api.stream import client_event

    return [
        _steady(client_event(event, request_id).model_dump(mode="json"))
        async for event in answer_question(
            question, request_id=request_id, services=services, detailed=detailed, earlier=earlier
        )
    ]


def _kept(outcome: Any) -> dict[str, Any]:
    kept: dict[str, Any] = {
        "decision": outcome.decision,
        "sentences": outcome.sentences,
        "references": list(outcome.references),
    }
    if outcome.deep is not None:
        kept |= {
            "parts": outcome.deep.parts,
            "shown_parts": outcome.deep.shown_parts,
            "button": outcome.deep.button,
        }
    if outcome.mantra_line:  # a named-mantra case (M1, #137): the mantra line's IDs
        kept["mantra_line"] = list(outcome.mantra_line)
    return kept


async def _streams() -> list[dict[str, Any]]:
    from vedic.evals import gate

    kept = {outcome.qid: outcome for outcome in gate.load_expected()}
    services = gate.services()
    streams: list[dict[str, Any]] = []
    for qid, question in gate.QUESTIONS:
        events = await _stream(question, f"gate-{qid}", services)
        streams.append(
            {"qid": qid, "question": question, "kept": _kept(kept[qid]), "events": events}
        )
    return streams


async def _deep_streams() -> list[dict[str, Any]]:
    """The deep cases the gate keeps, each asked as `gate.run_gate` asks it. A detailed case is
    asked plainly first; the turn the API would keep goes with the press as an earlier turn,
    from the gate's own `_plain_turn`, so the replay reads the same recordings."""
    from vedic.evals import gate

    kept = {outcome.qid: outcome for outcome in gate.load_expected()}
    services = gate.deep_services()
    streams: list[dict[str, Any]] = []
    for qid, question, detailed in gate.kept_deep():
        stream: dict[str, Any] = {"qid": qid, "question": question, "detailed": detailed}
        earlier: tuple[Any, ...] = ()
        if detailed:
            stream["plain_events"] = await _stream(question, f"gate-{qid}-plain", services)
            earlier, _ = await gate._plain_turn(qid, question, services)
        stream["events"] = await _stream(
            question, f"gate-{qid}", services, detailed=detailed, earlier=earlier
        )
        stream["kept"] = _kept(kept[qid])
        streams.append(stream)
        twin = gate.NO_TIME.get(qid)
        if twin is not None and twin in kept:
            events = await _stream(question, f"gate-{twin}", gate.deep_services(no_time=True))
            streams.append(
                {
                    "qid": twin,
                    "question": question,
                    "detailed": False,
                    "events": events,
                    "kept": _kept(kept[twin]),
                }
            )
    return streams


async def _named_streams() -> list[dict[str, Any]]:
    """The named-mantra cases the gate keeps (M1, #137), each asked with their own services as
    `gate.run_gate` asks them, so the replay reads the same recordings. Their streams carry the
    mantra line above the answer."""
    from vedic.evals import gate

    kept = {outcome.qid: outcome for outcome in gate.load_expected()}
    services = gate.named_services()
    streams: list[dict[str, Any]] = []
    for qid, question in gate.kept_named():
        events = await _stream(question, f"gate-{qid}", services)
        streams.append(
            {"qid": qid, "question": question, "kept": _kept(kept[qid]), "events": events}
        )
    return streams


def main() -> None:
    from vedic.evals import gate
    from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    os.environ[MODE_ENV] = "replay"
    os.environ[RECORDINGS_ENV] = str(gate.RECORDINGS)
    os.environ["VEDIC_LLM_LEDGER"] = str(Path(tempfile.mkdtemp()) / "llm_calls.jsonl")
    streams = asyncio.run(_streams())
    deep = asyncio.run(_deep_streams())
    named = asyncio.run(_named_streams())
    body = {"source": SOURCE, "streams": streams, "deep_streams": deep, "named_streams": named}
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    every = [*streams, *deep, *named]
    events = sum(len(s["events"]) + len(s.get("plain_events", ())) for s in every)
    print(
        f"{len(streams)} streams, {len(deep)} deep and {len(named)} named streams, "
        f"{events} events -> {out}"
    )


if __name__ == "__main__":
    main()
