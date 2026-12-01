"""The understand step alone, for a measure of routes (#213). Invented questions only."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from vedic.evals import routes
from vedic.llm.errors import BadOutput, Truncated


def understood(route: str, thinking: int | None = None, output: int = 120) -> Any:
    usage = SimpleNamespace(thinking_tokens=thinking, output_tokens=output)
    return SimpleNamespace(
        understanding=SimpleNamespace(route=route),
        reply=SimpleNamespace(usage=usage, cost_usd=0.0001),
    )


async def test_each_question_gets_its_route_and_a_cut_off_call_is_counted_not_fatal() -> None:
    answers = {
        "An invented question about a fire?": understood("specific"),
        "An invented overview of the dawn?": understood("theme", thinking=300, output=520),
    }

    async def fake(question: str) -> Any:
        if "cut" in question:
            raise Truncated("max_tokens", cost_usd=0.0004)
        if "broken" in question:
            raise BadOutput("no JSON")
        return answers[question]

    rows = await routes.route_all(
        [
            ("q1", "An invented question about a fire?"),
            ("q2", "An invented overview of the dawn?"),
            ("q3", "An invented question that is cut off?"),
            ("q4", "An invented broken question?"),
        ],
        fake,
        tag="t",
    )
    assert [r.route for r in rows] == ["specific", "theme", None, None]
    assert rows[2].ended == "understand.Truncated" and rows[3].error == "BadOutput"
    body = routes.summary(rows)
    assert body["deep"] == 1 and body["cut_off"] == ["q3"] and body["errors"] == ["q4"]
    assert body["thought"] == ["q2"] and body["max_output_tokens"] == 520


def test_the_summary_names_each_route_that_changed_against_a_run() -> None:
    rows = [
        routes.RouteRow(qid="q1", route="theme"),
        routes.RouteRow(qid="q2", route="specific"),
        routes.RouteRow(qid="q3", route="out_of_scope"),
    ]
    body = routes.summary(rows, {"q1": "specific", "q2": "specific", "q3": "specific"})
    assert body["changed_n"] == 2
    assert body["changed"] == ["q1: specific -> theme", "q3: specific -> out_of_scope"]
    assert body["deep"] == 1 and body["base_deep"] == 0
    assert body["out_of_library"] == ["q3"]


def test_no_text_of_a_question_is_kept() -> None:
    row = routes.RouteRow(qid="q1", route="specific")
    assert set(row.model_dump()) == {
        "qid",
        "route",
        "thinking_tokens",
        "output_tokens",
        "cost_usd",
        "ended",
        "error",
    }


@pytest.mark.parametrize("route", ["out_of_scope", "clarify", "unsafe"])
def test_a_route_out_of_the_library_is_listed(route: str) -> None:
    body = routes.summary([routes.RouteRow(qid="q9", route=route)])
    assert body["out_of_library"] == ["q9"]
