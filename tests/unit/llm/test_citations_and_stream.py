"""Passages as documents, citations by passage ID, and the streamed reply. Invented text only."""

from __future__ import annotations

from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import Message, RawContentBlockDeltaEvent, RawContentBlockStartEvent

from vedic.llm import (
    BadOutput,
    Citation,
    Document,
    GatewayError,
    ProviderError,
    Refused,
    Truncated,
    complete,
    ledger,
    recording,
    stream,
)
from vedic.llm import claude as claude_module
from vedic.llm.claude import ClaudeResult, RawCitation, RawSegment
from vedic.llm.gateway import StreamEvent, claude_call
from vedic.llm.testing import GatewayEnv, register_reply

PROMPT = ("test", 1)
QUESTION = "What does the invented lamp do at dawn?"
DOCS = (
    Document(
        passage_id="p-lamp",
        title="An invented work",
        blocks=("The lamp is lit at dawn. ", "It burns until the river wakes."),
    ),
    Document(passage_id="p-stone", blocks=("Stones are counted in the dry field.",)),
)
SEGMENTS = [
    ("The lamp is lit at dawn", [("p-lamp", 0, 1)]),
    (" and burns until the river wakes.", [("p-lamp", 0, 2)]),
]


# ---------------------------------------------------------------- shapes


def test_a_document_needs_an_id_and_blocks_that_are_not_empty() -> None:
    with pytest.raises(ValueError):
        Document(passage_id=" ", blocks=("x",))
    with pytest.raises(ValueError):
        Document(passage_id="p", blocks=())
    with pytest.raises(ValueError):
        Document(passage_id="p", blocks=("x", " "))


def test_each_passage_goes_as_a_content_document_with_citations_on() -> None:
    block = DOCS[0].as_request_block()
    assert block["type"] == "document"
    assert block["citations"] == {"enabled": True}
    assert block["title"] == "An invented work"
    assert block["source"]["type"] == "content"
    assert [part["text"] for part in block["source"]["content"]] == list(DOCS[0].blocks)
    assert "title" not in DOCS[1].as_request_block()


def test_passages_come_first_and_the_question_last(gateway_env: GatewayEnv) -> None:
    content = claude_call("understand", PROMPT, QUESTION, None, DOCS).request["messages"][0]
    assert [part["type"] for part in content["content"]] == ["document", "document", "text"]
    assert content["content"][-1]["text"] == QUESTION


def test_without_documents_the_request_is_as_in_version_0(gateway_env: GatewayEnv) -> None:
    request = claude_call("understand", PROMPT, QUESTION, None).request
    assert request["messages"] == [{"role": "user", "content": QUESTION}]  # same recording keys


def test_citations_cannot_be_combined_with_a_schema(gateway_env: GatewayEnv) -> None:
    from pydantic import BaseModel

    class Out(BaseModel):
        answer: str

    with pytest.raises(GatewayError, match="JSON schema"):
        claude_call("understand", PROMPT, QUESTION, Out, DOCS)


# ---------------------------------------------------------------- replay


async def test_a_cited_reply_names_passage_ids_and_block_ranges(gateway_env: GatewayEnv) -> None:
    register_reply(
        gateway_env.recordings,
        role="understand",
        prompt=PROMPT,
        user=QUESTION,
        documents=DOCS,
        segments=SEGMENTS,
    )
    reply = await complete("understand", PROMPT, QUESTION, documents=DOCS)
    assert reply.text == "The lamp is lit at dawn and burns until the river wakes."
    first, second = reply.segments
    assert first.citations == (
        Citation(
            passage_id="p-lamp", block_start=0, block_end=1, cited_text="The lamp is lit at dawn. "
        ),
    )
    assert second.citations[0].cited_text == "".join(DOCS[0].blocks)


async def test_stream_replays_text_then_citations_then_the_reply(gateway_env: GatewayEnv) -> None:
    register_reply(
        gateway_env.recordings,
        role="understand",
        prompt=PROMPT,
        user=QUESTION,
        documents=DOCS,
        segments=SEGMENTS,
    )
    events = [event async for event in stream("understand", PROMPT, QUESTION, documents=DOCS)]
    assert [(e.kind, e.segment) for e in events] == [
        ("text", 0),
        ("citation", 0),
        ("text", 1),
        ("citation", 1),
        ("done", -1),
    ]
    done = events[-1].reply
    assert done is not None
    assert (
        done.segments == (await complete("understand", PROMPT, QUESTION, documents=DOCS)).segments
    )


async def test_a_recorded_stream_in_record_mode_is_replayed_not_asked_again(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_reply(
        gateway_env.recordings,
        role="understand",
        prompt=PROMPT,
        user=QUESTION,
        documents=DOCS,
        segments=SEGMENTS,
    )

    def no_client(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a recorded request was sent again")

    monkeypatch.setenv("VEDIC_LLM_MODE", "record")
    monkeypatch.setattr(claude_module, "make_client", no_client)
    events = [event async for event in stream("understand", PROMPT, QUESTION, documents=DOCS)]
    assert events[-1].kind == "done" and events[-1].reply is not None
    assert ledger.read(gateway_env.ledger)[0] == []  # nothing paid, nothing logged


@pytest.mark.parametrize(
    "bad",
    [
        RawCitation(document_index=2, start_block_index=0, end_block_index=1, cited_text="x"),
        RawCitation(document_index=1, start_block_index=0, end_block_index=2, cited_text="x"),
        RawCitation(document_index=0, start_block_index=1, end_block_index=1, cited_text="x"),
    ],
)
async def test_a_citation_outside_the_documents_sent_is_refused(
    gateway_env: GatewayEnv, bad: RawCitation
) -> None:
    call = claude_call("understand", PROMPT, QUESTION, None, DOCS)
    result = ClaudeResult(
        text="x",
        stop_reason="end_turn",
        input_tokens=0,
        output_tokens=0,
        segments=[RawSegment(text="x", citations=[bad])],
    )
    recording.save(call.key, result.model_dump(), gateway_env.recordings)
    with pytest.raises(BadOutput):
        await complete("understand", PROMPT, QUESTION, documents=DOCS)


# ---------------------------------------------------------------- the SDK's events


def _start(index: int, kind: str) -> RawContentBlockStartEvent:
    block = (
        {"type": "text", "text": "", "citations": None}
        if kind == "text"
        else {"type": "thinking", "thinking": "", "signature": ""}
    )
    return RawContentBlockStartEvent.model_validate(
        {"type": "content_block_start", "index": index, "content_block": block}
    )


def _delta(index: int, delta: dict[str, Any]) -> RawContentBlockDeltaEvent:
    return RawContentBlockDeltaEvent.model_validate(
        {"type": "content_block_delta", "index": index, "delta": delta}
    )


def _cite(start: int, end: int, text: str) -> dict[str, Any]:
    return {
        "type": "content_block_location",
        "cited_text": text,
        "document_index": 0,
        "document_title": None,
        "start_block_index": start,
        "end_block_index": end,
    }


def _events() -> list[Any]:
    return [
        _start(0, "thinking"),
        _delta(0, {"type": "thinking_delta", "thinking": "invented thought"}),
        _start(1, "text"),
        _delta(1, {"type": "text_delta", "text": "The lamp is lit"}),
        _delta(
            1, {"type": "citations_delta", "citation": _cite(0, 1, "The lamp is lit at dawn. ")}
        ),
        _start(2, "text"),
        _delta(2, {"type": "text_delta", "text": " at dawn."}),
    ]


class _FakeLive:
    def __init__(self, events: list[Any], message: Message, fail_after: int | None = None) -> None:
        self.events, self.message, self.fail_after = events, message, fail_after
        self.closed = False

    async def __aiter__(self) -> Any:
        for number, event in enumerate(self.events):
            if self.fail_after is not None and number == self.fail_after:
                raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
            yield event

    async def get_final_message(self) -> Message:
        return self.message

    async def close(self) -> None:
        self.closed = True


def _message(stop: str = "end_turn") -> Message:
    return Message.model_validate(
        {
            "id": "msg_invented",
            "type": "message",
            "role": "assistant",
            "model": "model-s",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "sig"},
                {
                    "type": "text",
                    "text": "The lamp is lit",
                    "citations": [_cite(0, 1, "The lamp is lit at dawn. ")],
                },
                {"type": "text", "text": " at dawn.", "citations": None},
            ],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 300,
                "output_tokens": 60,
                "output_tokens_details": {"thinking_tokens": 20},
            },
        }
    )


async def test_stream_pieces_skip_thinking_and_number_the_text_segments() -> None:
    pieces = [
        piece async for piece in claude_module.stream_pieces(_FakeLive(_events(), _message()))
    ]
    assert pieces[0] == (0, "The lamp is lit")
    assert pieces[1][0] == 0 and isinstance(pieces[1][1], RawCitation)
    assert pieces[2] == (1, " at dawn.")
    assert len(pieces) == 3


# ---------------------------------------------------------------- live, with a fake stream


class _FakeClient:
    async def close(self) -> None:
        return None


def _go_live(monkeypatch: pytest.MonkeyPatch, *opens: _FakeLive | Exception) -> list[int]:
    queue, calls = list(opens), []

    async def fake_open(client: Any, request: dict[str, Any]) -> _FakeLive:
        calls.append(1)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "open_stream", fake_open)
    return calls


async def _all(**kwargs: Any) -> list[StreamEvent]:
    return [event async for event in stream("understand", PROMPT, QUESTION, documents=DOCS)]


async def test_a_live_stream_yields_events_and_logs_one_call(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = _FakeLive(_events(), _message())
    _go_live(monkeypatch, live)
    events = await _all()
    assert [e.kind for e in events] == ["text", "citation", "text", "done"]
    citation = events[1].citation
    assert citation is not None and citation.passage_id == "p-lamp"
    reply = events[-1].reply
    assert reply is not None and reply.text == "The lamp is lit at dawn."
    assert reply.usage.thinking_tokens == 20
    [line] = ledger.read(gateway_env.ledger)[0]
    assert (line.status, line.input_tokens, line.output_tokens) == ("ok", 300, 60)
    assert live.closed


async def test_the_stream_is_retried_only_before_its_first_event(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeout = anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x"))
    calls = _go_live(monkeypatch, timeout, _FakeLive(_events(), _message(), fail_after=4))
    with pytest.raises(ProviderError):
        await _all()
    assert len(calls) == 2  # one retry while opening, none after text had come
    assert [line.status for line in ledger.read(gateway_env.ledger)[0]] == ["timeout", "error"]


async def test_a_stream_whose_connection_drops_while_opening_is_asked_again(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    dropped = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
    calls = _go_live(monkeypatch, dropped, _FakeLive(_events(), _message()))
    events = await _all()
    assert len(calls) == 2 and events[0].kind == "text"
    lines = ledger.read(gateway_env.ledger)[0]
    assert [(line.status, line.error) for line in lines] == [
        ("error", "APIConnectionError"),
        ("ok", None),
    ]


async def test_a_reader_that_stops_early_is_logged(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = _FakeLive(_events(), _message())
    _go_live(monkeypatch, live)
    events = stream("understand", PROMPT, QUESTION, documents=DOCS)
    first = await anext(events)
    assert first.kind == "text"
    await events.aclose()
    assert live.closed
    [line] = ledger.read(gateway_env.ledger)[0]
    assert (line.status, line.error, line.cost_complete) == ("error", "StreamClosedEarly", False)


def _thinking_only() -> _FakeLive:
    """A stream that thought until its limit and wrote no text (r115 of 4 Dec, invented)."""
    message = Message.model_validate(
        {
            "id": "msg_thought_out",
            "type": "message",
            "role": "assistant",
            "model": "model-s",
            "content": [{"type": "thinking", "thinking": "", "signature": "sig"}],
            "stop_reason": "max_tokens",
            "stop_sequence": None,
            "usage": {
                "input_tokens": 300,
                "output_tokens": 1200,
                "output_tokens_details": {"thinking_tokens": 1199},
            },
        }
    )
    events = [
        _start(0, "thinking"),
        _delta(0, {"type": "thinking_delta", "thinking": "an invented long thought"}),
    ]
    return _FakeLive(events, message)


async def test_a_no_thinking_stream_that_thought_out_is_asked_once_more_unseen(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _go_live(monkeypatch, _thinking_only(), _FakeLive(_events(), _message()))
    events = [e async for e in stream("write_normal", PROMPT, QUESTION, documents=DOCS)]
    assert [e.kind for e in events] == ["text", "citation", "text", "done"]  # the second reply
    assert len(calls) == 2
    first, second = ledger.read(gateway_env.ledger)[0]
    assert (first.status, first.thinking_tokens, first.retry_of) == ("truncated", 1199, None)
    assert (second.status, second.retry_of) == ("ok", first.call_id)
    reply = events[-1].reply
    assert reply is not None and reply.call_id == second.call_id


async def test_a_stream_of_a_role_that_may_think_is_not_asked_again(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _go_live(monkeypatch, _thinking_only(), _FakeLive(_events(), _message()))
    with pytest.raises(Truncated):
        await _all()  # "understand" may think, so its limit is its own
    assert len(calls) == 1


async def test_a_thought_out_stream_left_by_its_reader_during_the_retry_is_logged_twice(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    second = _FakeLive(_events(), _message())
    _go_live(monkeypatch, _thinking_only(), second)
    events = stream("write_normal", PROMPT, QUESTION, documents=DOCS)
    assert (await anext(events)).kind == "text"  # the retry's first text
    await events.aclose()
    assert second.closed
    first, left = ledger.read(gateway_env.ledger)[0]
    assert first.status == "truncated"
    assert (left.error, left.retry_of) == ("StreamClosedEarly", first.call_id)


async def test_a_refusal_at_the_end_raises_after_the_text(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _go_live(monkeypatch, _FakeLive(_events(), _message(stop="refusal")))
    seen: list[str] = []
    with pytest.raises(Refused):
        async for event in stream("understand", PROMPT, QUESTION, documents=DOCS):
            seen.append(event.kind)
    assert seen == ["text", "citation", "text"]  # the caller throws this text away
    assert [line.status for line in ledger.read(gateway_env.ledger)[0]] == ["refused"]
