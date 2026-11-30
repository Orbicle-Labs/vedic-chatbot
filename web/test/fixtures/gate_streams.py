"""The twenty questions of session D's gate as the chat page receives them, for the page's tests.

It replays tests/fixtures/gate with no paid call (replay mode fails on a missing recording),
passes every pipeline event through the API's `client_event`, and writes gate_streams.json beside
this file, with the gate's kept outcome next to each stream. Invented text only: the gate's
library and questions are invented. Run it again after session D records the gate again:

    uv run python web/test/fixtures/gate_streams.py
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from typing import Any

OUT = Path(__file__).with_name("gate_streams.json")
SOURCE = (
    "Session D's gate (tests/fixtures/gate), replayed with no paid call and passed through "
    "vedic.api.stream.client_event. Made by web/test/fixtures/gate_streams.py."
)


def _steady(event: dict[str, Any]) -> dict[str, Any]:
    """The event without its run time, so the file changes only when an answer changes."""
    data = event["data"]
    if isinstance(data, dict) and "elapsed_ms" in data:
        data = {**data, "elapsed_ms": None}
    return {"event": event["event"], "data": data}


async def _streams() -> list[dict[str, Any]]:
    from vedic.answer.pipeline import answer_question
    from vedic.api.stream import client_event
    from vedic.evals import gate

    kept = {outcome.qid: outcome for outcome in gate.load_expected()}
    services = gate.services()
    streams: list[dict[str, Any]] = []
    for qid, question in gate.QUESTIONS:
        request_id = f"gate-{qid}"
        events = [
            _steady(client_event(event, request_id).model_dump(mode="json"))
            async for event in answer_question(question, request_id=request_id, services=services)
        ]
        outcome = kept[qid]
        streams.append(
            {
                "qid": qid,
                "question": question,
                "kept": {
                    "decision": outcome.decision,
                    "sentences": outcome.sentences,
                    "references": list(outcome.references),
                },
                "events": events,
            }
        )
    return streams


def main() -> None:
    from vedic.evals import gate
    from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV

    os.environ[MODE_ENV] = "replay"
    os.environ[RECORDINGS_ENV] = str(gate.RECORDINGS)
    os.environ["VEDIC_LLM_LEDGER"] = str(Path(tempfile.mkdtemp()) / "llm_calls.jsonl")
    streams = asyncio.run(_streams())
    text = json.dumps({"source": SOURCE, "streams": streams}, ensure_ascii=False, indent=1)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"{len(streams)} streams, {sum(len(s['events']) for s in streams)} events -> {OUT.name}")


if __name__ == "__main__":
    main()
