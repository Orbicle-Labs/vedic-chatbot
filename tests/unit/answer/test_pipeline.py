"""The whole pipeline over the invented library, with a fake model. No network, no database."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from vedic.answer.pipeline import AnswerRun, Services
from vedic.contracts import Decision, StreamEvent
from vedic.llm.types import TextRequest

from .conftest import RoutedProvider, plan_reply


async def collect(services: Services, question: str) -> tuple[list[StreamEvent], AnswerRun]:
    run = AnswerRun(question, history=[], services=services, request_id="r1")
    return [event async for event in run.events()], run


def keep_first(request: TextRequest) -> str:
    return json.dumps({"keep": [1], "can_answer": True})


def supported(request: TextRequest) -> str:
    return json.dumps({"supported": True, "reason": ""})


def handlers(**overrides: Callable[[TextRequest], str]) -> dict[str, Callable[[TextRequest], str]]:
    base: dict[str, Callable[[TextRequest], str]] = {
        "plan": lambda r: plan_reply(),
        "select": keep_first,
        "write": lambda r: "ANSWER\nThe lotus stands for purity. [P1.1]\nInvented claim. [P7.7]\n",
        "verify": supported,
    }
    base.update(overrides)
    return base


def types(events: list[StreamEvent]) -> list[str]:
    return [event.type for event in events]


async def test_a_question_streams_checked_points_in_order(make_services: Any) -> None:
    services, provider, log = make_services(handlers())
    events, run = await collect(services, "What does the lotus stand for?")
    kinds = types(events)
    assert kinds[0] == "stage" and kinds[-1] == "done"
    assert kinds.index("mantras") < kinds.index("point")
    points = [e for e in events if e.type == "point"]
    assert len(points) == 1  # the point citing P7.7 was dropped by code
    point = points[0].point  # type: ignore[union-attr]
    assert point.claim == "The lotus stands for purity."
    assert point.quotes[0].text == "The lotus stands for purity."
    assert point.quotes[0].commentator == "Work One"
    assert events[-1].decision is Decision.ANSWERED  # type: ignore[union-attr]
    assert provider.calls.count("verify") == 1
    assert run.trace.kept == ["rig/1/1/1"]
    assert {call.role for call in log.calls} == {"plan", "select", "write", "verify"}


async def test_an_unsupported_point_is_not_shown_and_nothing_left_means_decline(
    make_services: Any,
) -> None:
    services, _, _ = make_services(
        handlers(verify=lambda r: json.dumps({"supported": False, "reason": "adds a fact"}))
    )
    events, run = await collect(services, "What does the lotus stand for?")
    assert "point" not in types(events)
    assert events[-1].decision is Decision.DECLINED  # type: ignore[union-attr]
    assert "related" in types(events)
    assert run.trace.drafts[0].reason == "adds a fact"


async def test_the_selector_can_decline_before_anything_is_written(make_services: Any) -> None:
    services, provider, _ = make_services(
        handlers(select=lambda r: json.dumps({"keep": [], "can_answer": False}))
    )
    events, _ = await collect(services, "What does the lotus stand for?")
    assert events[-1].decision is Decision.DECLINED  # type: ignore[union-attr]
    assert "write" not in provider.calls


async def test_out_of_scope_and_unclear_questions(make_services: Any) -> None:
    services, _, _ = make_services(handlers(plan=lambda r: plan_reply(out_of_scope=True)))
    events, _ = await collect(services, "Who won the match?")
    assert events[-1].decision is Decision.DECLINED  # type: ignore[union-attr]
    services, _, _ = make_services(
        handlers(plan=lambda r: plan_reply(unclear=True, clarify_question="Which mantra?"))
    )
    events, _ = await collect(services, "this one?")
    assert events[-1].decision is Decision.CLARIFY  # type: ignore[union-attr]
    assert events[-1].message == "Which mantra?"  # type: ignore[union-attr]


async def test_a_named_mantra_skips_search_and_selection(make_services: Any) -> None:
    services, provider, _ = make_services(handlers())
    events, run = await collect(services, "RV 1.1.1 ka arth kya hai")
    assert "select" not in provider.calls
    assert run.trace.kept == ["rig/1/1/1"]
    assert events[-1].decision is Decision.ANSWERED  # type: ignore[union-attr]


async def test_list_questions_need_no_model(make_services: Any) -> None:
    services, provider, _ = make_services(handlers())
    events, _ = await collect(services, "surya devata ke kaun se mantra hain?")
    assert provider.calls == []
    assert types(events) == ["mantras", "done"]
    assert events[0].total == 2  # type: ignore[union-attr]
    assert events[-1].decision is Decision.LISTED  # type: ignore[union-attr]


async def test_the_tokens_mode_also_streams_partial_text(make_services: Any) -> None:
    services, _, _ = make_services(handlers(), stream_mode="tokens")
    events, _ = await collect(services, "What does the lotus stand for?")
    assert "point_delta" in types(events)


async def test_a_failure_becomes_a_safe_error_event(make_services: Any) -> None:
    def broken(request: TextRequest) -> str:
        raise RuntimeError("provider exploded")

    services, _, _ = make_services(handlers(plan=broken))
    events, run = await collect(services, "What does the lotus stand for?")
    assert types(events) == ["stage", "error"]
    assert "exploded" not in events[-1].message  # type: ignore[union-attr]
    assert run.trace.error and "RuntimeError" in run.trace.error


def test_the_fake_provider_routes_by_prompt() -> None:
    provider = RoutedProvider({"plan": lambda r: "{}"})
    assert provider.handlers["plan"](None) == "{}"  # type: ignore[arg-type]
