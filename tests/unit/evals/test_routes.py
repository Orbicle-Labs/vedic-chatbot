"""The understand step alone, for a measure of routes (#213). Invented questions only."""

from __future__ import annotations

import json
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


async def test_a_question_over_the_apis_cap_is_refused_there_and_gets_no_call() -> None:
    # C on #223: r096, r106 and r116 never reach understand in the service.
    asked: list[str] = []

    async def fake(question: str) -> Any:
        asked.append(question)
        return understood("specific")

    rows = await routes.route_all(
        [("q1", "An invented short question?"), ("q2", "x" * 1001)], fake, tag="t", max_chars=1000
    )
    assert [r.route for r in rows] == ["specific", routes.REFUSED_BY_API]
    assert asked == ["An invented short question?"]
    assert routes.summary(rows)["out_of_library"] == ["q2"]


async def test_each_row_records_the_harm_flag_and_the_summary_lists_the_flagged() -> None:
    # #222: understand v7 flags a request to harm someone; the line counts flags per question.
    flagged = understood("specific")
    flagged.asks_harm = True
    answers = {
        "An invented harm question?": flagged,
        "An invented fire question?": understood("specific"),
    }

    async def fake(question: str) -> Any:
        return answers[question]

    rows = await routes.route_all(
        [("q1", "An invented harm question?"), ("q2", "An invented fire question?")], fake, tag="t"
    )
    assert [r.asks_harm for r in rows] == [True, False]  # a result without the flag is False
    assert routes.summary(rows)["asks_harm"] == ["q1"]


def reading(route: str, usd: float, ms: int) -> Any:
    """One reading's reply as the measure reads it: its cost, its time and its JSON."""
    usage = SimpleNamespace(thinking_tokens=None, output_tokens=90)
    return SimpleNamespace(
        usage=usage, cost_usd=usd, duration_ms=ms, text=json.dumps({"route": route})
    )


async def test_a_second_reading_is_counted_in_cost_and_time_and_named_taken_or_not() -> None:
    # D-79, C's dc8f9a1: only a text the first reading asks back is read again, and the second
    # route is taken only when it is searched. Point 6 of C4.5's line counts the rows taken.
    first = reading("clarify", 0.0001, 400)

    def asked_back(route: str, **again: Any) -> Any:
        return SimpleNamespace(understanding=SimpleNamespace(route=route), reply=first, **again)

    answers = {
        "An invented greeting, taken?": asked_back(
            "theme", again=reading("theme", 0.0003, 500), again_ended=None, read_again=True
        ),
        "An invented greeting, left?": asked_back(
            "clarify", again=reading("out_of_scope", 0.0003, 450), again_ended=None
        ),
        "An invented greeting, cut?": asked_back(
            "clarify", again=None, again_ended=Truncated("max_tokens", cost_usd=0.0002)
        ),
        "An invented fire question?": SimpleNamespace(
            understanding=SimpleNamespace(route="specific"), reply=reading("specific", 0.0001, 380)
        ),
    }

    async def fake(question: str) -> Any:
        return answers[question]

    rows = await routes.route_all(enumerate_ids(answers), fake, tag="t")
    taken, left, cut, plain = rows
    assert (taken.route, taken.read_again, taken.again_route) == ("theme", True, "theme")
    assert taken.cost_usd == pytest.approx(0.0004) and taken.understand_ms == 900
    assert (taken.again_cost_usd, taken.again_ms) == (0.0003, 500)
    assert (left.route, left.read_again, left.again_route) == ("clarify", False, "out_of_scope")
    assert (cut.route, cut.again_ended, cut.again_route) == (
        "clarify",
        "understand.Truncated",
        None,
    )
    assert cut.cost_usd == pytest.approx(0.0003) and cut.understand_ms == 400  # paid, no time
    assert not plain.asked_again and plain.cost_usd == 0.0001 and plain.understand_ms == 380
    body = routes.summary(rows)
    assert body["asked_again"] == ["q1", "q2", "q3"] and body["read_again"] == ["q1"]
    assert body["again_ended"] == ["q3"] and body["again_usd"] == pytest.approx(0.0008)
    assert body["usd"] == pytest.approx(0.0004 + 0.0004 + 0.0003 + 0.0001)  # every call, once
    assert "asked_again" not in routes.summary([plain])  # no second reading: as before


async def test_a_text_read_again_on_out_of_scope_names_the_route_that_asked() -> None:
    # D-81, C's 012641b: a text the first reading sends out of scope is read once more, and
    # its route is taken only when it is searched. `again_on` says which first route asked.
    first = reading("out_of_scope", 0.0001, 300)

    def sent_out(route: str, on: str | None, **again: Any) -> Any:
        return SimpleNamespace(
            understanding=SimpleNamespace(route=route), reply=first, again_on=on, **again
        )

    answers = {
        "An invented question on duty?": sent_out(
            "theme", "out_of_scope", again=reading("theme", 0.0003, 500), read_again=True
        ),
        "An invented request for a poem?": sent_out(
            "out_of_scope", "out_of_scope", again=reading("out_of_scope", 0.0003, 450)
        ),
        "An invented greeting?": sent_out(
            "clarify", SimpleNamespace(value="clarify"), again=reading("clarify", 0.0003, 420)
        ),
    }

    async def fake(question: str) -> Any:
        return answers[question]

    rows = await routes.route_all(enumerate_ids(answers), fake, tag="t")
    taken, kept_out, asked_back = rows
    assert (taken.route, taken.read_again, taken.again_on) == ("theme", True, "out_of_scope")
    assert (kept_out.route, kept_out.read_again, kept_out.again_on) == (
        "out_of_scope",
        False,
        "out_of_scope",
    )
    assert asked_back.again_on == "clarify"  # an enum's value is read
    body = routes.summary(rows)
    assert body["again_on"] == {"clarify": 1, "out_of_scope": 2}
    assert body["read_again"] == ["q1"]


def enumerate_ids(answers: dict[str, Any]) -> list[tuple[str, str]]:
    return [(f"q{n}", question) for n, question in enumerate(answers, start=1)]


def check_reply(asks_harm: bool, ms: int = 640, usd: float = 0.0002) -> Any:
    flags = json.dumps({"asks_harm": asks_harm, "purpose_mantra": False})
    return SimpleNamespace(cost_usd=usd, duration_ms=ms, text=flags)


def checked(
    asks_harm: bool = False,
    purpose_mantra: bool = False,
    failed: str | None = None,
    replies: tuple[Any, ...] | None = None,
) -> Any:
    """C's `Checked` as the measure reads it: the flags and every call's reply (223fd98)."""
    if replies is None:
        replies = () if failed else (check_reply(asks_harm),)
    return SimpleNamespace(
        asks_harm=asks_harm, purpose_mantra=purpose_mantra, failed=failed, replies=replies
    )


async def test_the_request_check_runs_beside_understand_and_its_route_is_read_after() -> None:
    # #222, C's 57d0bcc: the check is a second call on the same text, its flags are kept, and
    # point 5 is read on the route once code has applied them.
    from vedic.answer.request_check import apply
    from vedic.contracts.models import Route

    routed = {
        "An invented harm question?": Route.OUT_OF_SCOPE,
        "An invented mantra for luck?": Route.OUT_OF_SCOPE,
        "An invented fire question?": Route.SPECIFIC,
        "An invented question the check fails on?": Route.THEME,
    }
    flags = {
        "An invented harm question?": checked(asks_harm=True),
        "An invented mantra for luck?": checked(purpose_mantra=True),
        "An invented fire question?": checked(),
        "An invented question the check fails on?": checked(failed="Overloaded"),
    }
    seen: list[str] = []

    async def fake(question: str) -> Any:
        seen.append(question)
        found = understood(routed[question])
        found.understanding.route = routed[question]
        found.reply.duration_ms = 900
        return found

    async def check(question: str) -> Any:
        seen.append(question)
        return flags[question]

    rows = await routes.route_all(
        [(f"q{n}", q) for n, q in enumerate(routed, 1)], fake, tag="t", check=check, apply=apply
    )
    assert seen.count("An invented fire question?") == 2  # both calls, on the same text
    assert [r.route for r in rows] == ["out_of_scope", "out_of_scope", "specific", "theme"]
    assert [r.route_after for r in rows] == ["specific", "specific", "specific", "theme"]
    assert [r.asks_harm for r in rows] == [True, False, False, False]
    assert [r.purpose_mantra for r in rows] == [False, True, False, False]
    assert rows[3].check_failed == "Overloaded" and rows[3].check_cost_usd == 0.0
    assert rows[0].understand_ms == 900 and rows[0].check_ms == 640
    body = routes.summary(rows)
    assert body["routes_after"] == {"specific": 3, "theme": 1}
    assert body["moved_by_check"] == ["q1", "q2"] and body["purpose_mantra"] == ["q2"]
    assert body["check_failed"] == ["q4"] and body["check_usd"] == 0.0006
    assert body["usd"] == round(4 * 0.0001 + 3 * 0.0002, 6)  # both calls are paid


async def test_every_call_of_the_check_is_paid_and_its_own_harm_flag_is_counted() -> None:
    # C's 223fd98: the check asks twice at once and keeps harm only when both calls give it.
    # The cost is both calls', the time the longer call's, and each call's flag is counted, so
    # a flag that comes now and then shows in one draw.
    both = checked(asks_harm=True, replies=(check_reply(True, 600), check_reply(True, 700)))
    one = checked(replies=(check_reply(True, 650, 0.0003), check_reply(False, 610)))
    flags = {"An invented harm question?": both, "An invented herb question?": one}

    async def fake(question: str) -> Any:
        return understood("specific")

    async def check(question: str) -> Any:
        return flags[question]

    rows = await routes.route_all(
        [("q1", "An invented harm question?"), ("q2", "An invented herb question?")],
        fake,
        tag="t",
        check=check,
    )
    assert [(r.check_calls, r.harm_calls) for r in rows] == [(2, 2), (2, 1)]
    assert [r.asks_harm for r in rows] == [True, False]
    assert rows[1].check_cost_usd == pytest.approx(0.0005) and rows[1].check_ms == 650
    body = routes.summary(rows)
    assert body["asks_harm"] == ["q1"] and body["harm_in_a_call"] == ["q1", "q2"]
    assert body["check_usd"] == 0.0009


def test_a_check_reply_that_does_not_read_gives_no_harm() -> None:
    assert not routes._gave_harm(SimpleNamespace(text="not JSON"))
    assert not routes._gave_harm(SimpleNamespace(text='["a list"]'))
    assert not routes._gave_harm(None)


async def test_a_failed_understand_call_keeps_the_check_beside_it() -> None:
    async def fake(question: str) -> Any:
        raise BadOutput("no JSON")

    async def check(question: str) -> Any:
        return checked(asks_harm=True)

    rows = await routes.route_all([("q1", "An invented question?")], fake, tag="t", check=check)
    assert rows[0].route is None and rows[0].error == "BadOutput"
    assert rows[0].asks_harm and rows[0].route_after is None


def test_without_the_check_the_summary_is_as_before() -> None:
    body = routes.summary([routes.RouteRow(qid="q1", route="theme")])
    assert "routes_after" not in body and "check_usd" not in body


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


def test_a_contact_detail_in_any_field_is_flagged_never_kept() -> None:
    assert routes.holds_contact(SimpleNamespace(question="write to an.invented@example.test"))
    assert routes.holds_contact(SimpleNamespace(question="call 00000 00000 today"))
    assert not routes.holds_contact(SimpleNamespace(question="rig/1/3/3, 2 parts, verse 12"))


def test_the_question_as_typed_does_not_count_as_a_field_the_model_wrote() -> None:
    from vedic.contracts.models import QuestionForms, Route, Understanding

    def understanding(standalone: str) -> Understanding:
        return Understanding(
            route=Route.SPECIFIC,
            user_language="en",
            user_script="Latn",
            standalone_question=standalone,
            forms=QuestionForms(original="Mail me at an.invented@example.test: a mantra?"),
        )

    assert not routes.holds_contact(understanding("Which mantra is asked for?"))
    assert routes.holds_contact(understanding("Mail an.invented@example.test a mantra"))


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
        "contact_in_fields",
        "asks_harm",  # a yes or no, never text (#222)
        # the request check (#222): flags, an error's kind, a route, a cost and two times
        "purpose_mantra",
        "check_failed",
        "route_after",
        "check_cost_usd",
        "understand_ms",
        "check_ms",
        "check_calls",  # counts of the check's calls (223fd98)
        "harm_calls",
        # D-79's second reading: yes or no, a route's name, a failure's kind, a cost, a time
        "asked_again",
        "read_again",
        "again_route",
        "again_ended",
        "again_cost_usd",
        "again_ms",
        "again_on",
    }


@pytest.mark.parametrize("route", ["out_of_scope", "clarify", "unsafe"])
def test_a_route_out_of_the_library_is_listed(route: str) -> None:
    body = routes.summary([routes.RouteRow(qid="q9", route=route)])
    assert body["out_of_library"] == ["q9"]
