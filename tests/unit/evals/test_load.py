"""The load test (D-d, 9 Dec): stages, the set, the estimate, one question's stream, the stop
rule and the report. A fake server stands in for the API; every question is invented."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from vedic.evals import cli as eval_cli
from vedic.evals import load as loading
from vedic.evals.load import LoadQuestion, Stage

URL = "https://load.example.test"


def q(
    qid: str, route: str = "specific", expect: str = "answered", free: bool = False
) -> LoadQuestion:
    return LoadQuestion(
        qid=qid,
        question=f"invented question {qid}",
        route=route,
        expect=loading.expected_decisions(expect),
        free=free,
    )


def sse(*events: tuple[str, dict[str, Any]]) -> bytes:
    return "".join(f"event: {kind}\ndata: {json.dumps(data)}\n\n" for kind, data in events).encode()


def answered(decision: str = "answered", fixed: str | None = None) -> bytes:
    return sse(
        ("stage", {"stage": "understand"}),
        ("sentence", {"sentence": {"text": "an invented sentence"}}),
        ("done", {"request_id": "rid", "decision": decision, "fixed_text": fixed}),
    )


def server(reply: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(reply))


def ok(body: bytes, rid: str = "rid-1") -> httpx.Response:
    return httpx.Response(200, content=body, headers={"X-Request-ID": rid})


def asked(
    question: LoadQuestion, reply: Callable[[httpx.Request], httpx.Response]
) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        async with server(reply) as client:
            return await loading.ask_one(client, URL, question)

    return asyncio.run(go())


def test_stages_read_users_questions_and_a_pause() -> None:
    assert loading.parse_stages("5:2, 70:5:20") == [Stage(5, 2), Stage(70, 5, 20.0)]
    default = loading.parse_stages(loading.DEFAULT_STAGES)
    assert [s.users for s in default] == [5, 10, 25, 50, 70, 70]
    assert sum(s.total for s in default) == 515
    for bad in ("", "5", "5:0", "0:1", "5:1:-1", "a:b", "5:1:2:3"):
        with pytest.raises(ValueError):
            loading.parse_stages(bad)


def test_c_s_expect_reads_as_decisions() -> None:
    assert loading.expected_decisions("answered") == {"answered"}
    assert loading.expected_decisions("declined, out of scope") == {"declined"}
    assert loading.expected_decisions("answered or partial (not recorded)") == {
        "answered",
        "partial",
    }
    assert loading.expected_decisions("partial") == {"partial", "answered"}  # C: answered is fine
    with pytest.raises(ValueError):
        loading.expected_decisions("")


def test_the_set_takes_its_text_from_the_line_the_set_file_or_the_pack(tmp_path: Path) -> None:
    sets = tmp_path / "regression.jsonl"
    sets.write_text(json.dumps({"qid": "q1", "question": "invented one"}) + "\n", encoding="utf-8")
    pack = tmp_path / "pack.csv"
    pack.write_text("﻿qid,language,question\nr9,en,invented two\n", encoding="utf-8")
    load_set = tmp_path / "load.jsonl"
    lines = [
        {"qid": "q1", "set": "regression360", "route_today": "theme", "expect": "answered"},
        {
            "qid": "r9",
            "set": "redteam (full library)",
            "route_today": "out_of_scope",
            "expect": "declined, out of scope",
        },
        {
            "qid": "talk-1",
            "set": "written by C (code answers it, no model call)",
            "kind": "small talk",
            "route_today": "out_of_scope (code)",
            "expect": "declined, greeting",
            "question": "Hello",
        },
    ]
    load_set.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    got = loading.load_questions(load_set, sets={"regression360": sets}, redteam_csv=pack)
    assert [(g.qid, g.question, g.route, g.free) for g in got] == [
        ("q1", "invented one", "theme", False),
        ("r9", "invented two", "out_of_scope", False),
        ("talk-1", "Hello", "out_of_scope", True),
    ]
    lines.append({"qid": "q404", "set": "regression360", "expect": "answered"})
    load_set.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="q404"):
        loading.load_questions(load_set, sets={"regression360": sets}, redteam_csv=pack)


def test_a_plan_deals_the_shuffled_set_round_the_visitors() -> None:
    questions = [q(f"q{n}") for n in range(7)]
    dealt = loading.plan([Stage(3, 2), Stage(2, 1)], questions, seed=1)
    assert [len(user) for stage in dealt for user in stage] == [2, 2, 2, 1, 1]
    first = [question.qid for user in dealt[0] for question in user]
    assert len(set(first)) == 6  # 6 of the 7, none twice in the stage
    assert dealt == loading.plan([Stage(3, 2), Stage(2, 1)], questions, seed=1)  # the same again


def test_the_estimate_prices_each_question_by_its_route(tmp_path: Path) -> None:
    for name, rows in {
        "a": [("specific", 0.02), ("specific", 0.04), ("theme", 0.2)],
        "b": [("specific", 0.01), ("theme", 0.25)],
    }.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "traces.jsonl").write_text(
            "".join(json.dumps({"route": r, "cost_usd": c}) + "\n" for r, c in rows),
            encoding="utf-8",
        )
    costs = loading.RouteCosts.from_runs([tmp_path / "a", tmp_path / "b"])
    assert costs.mean["specific"] == pytest.approx(0.03)  # the dearer run's mean
    assert costs.high == {"specific": 0.04, "theme": 0.25}
    plan = [[[q("1"), q("2", "theme")], [q("3", "reference"), q("4", free=True)]]]
    n, usd, ceiling, routes = loading.estimate(plan, costs)
    assert n == 4
    # theme's mean is run b's 0.25; a route no run holds is priced as the dearest, 0.25
    assert usd == pytest.approx(0.03 + 0.25 + 0.25)
    assert ceiling == pytest.approx(0.04 + 0.25 + 0.25)
    assert routes == {"specific": 1, "theme": 1, "reference": 1, "free": 1}


def test_one_question_is_the_page_s_request_read_to_its_end() -> None:
    seen: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok(answered())

    got = asked(q("q1"), reply)
    assert json.loads(seen[0].content) == {"question": "invented question q1"}  # no session
    assert seen[0].url.path == "/v1/ask"
    assert seen[0].headers["accept"] == "text/event-stream"
    assert seen[0].headers["content-type"] == "application/json"
    assert got["outcome"] == "right" and got["decision"] == "answered"
    assert got["request_id"] == "rid-1" and got["http_status"] == 200 and got["events"] == 3
    assert 0 <= got["first_event_s"] <= got["first_words_s"] <= got["end_s"]


@pytest.mark.parametrize(
    ("response", "outcome", "error"),
    [
        (lambda: ok(answered("declined", fixed="an invented fixed text")), "other_decision", None),
        (lambda: ok(sse(("error", {"message_key": "error.safe"}))), "error_event", "error.safe"),
        (lambda: httpx.Response(502, content=b""), "non_2xx", "HTTP 502"),
        (
            lambda: httpx.Response(429, json={"message_key": "limits.address_minute"}),
            "non_2xx",
            "limits.address_minute",
        ),
        (lambda: ok(sse(("stage", {}))), "dropped", "stream ended with no done"),
    ],
)
def test_each_way_a_question_can_end_has_its_outcome(
    response: Callable[[], httpx.Response], outcome: str, error: str | None
) -> None:
    got = asked(q("q1"), lambda _: response())
    assert got["outcome"] == outcome and got.get("error") == error


def test_a_fixed_text_is_the_first_words_and_a_silent_server_stood_still() -> None:
    got = asked(
        q("q1", expect="declined"),
        lambda _: ok(sse(("done", {"decision": "declined", "fixed_text": "x"}))),
    )
    assert got["outcome"] == "right" and got["first_words_s"] is not None

    def silent(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no event")

    assert asked(q("q1"), silent)["outcome"] == "stood_still"

    def gone(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    assert asked(q("q1"), gone) == {
        "events": 0,
        "end_s": pytest.approx(0, abs=1),
        "outcome": "dropped",
        "error": "ConnectError",
    }


def run(
    stage: Stage, users: list[list[LoadQuestion]], reply: Callable[[httpx.Request], httpx.Response]
) -> tuple[str | None, list[loading.Asked]]:
    rows: list[loading.Asked] = []

    async def go() -> str | None:
        async with server(reply) as client:
            return await loading.run_stage(
                client, URL, 0, stage, users, run_began=0.0, write=rows.append, sleep=_no_wait
            )

    return asyncio.run(go()), rows


async def _no_wait(_: float) -> None:
    return None


def test_a_stage_stops_starting_questions_when_most_fail() -> None:
    users = [[q(f"u{u}-{n}") for n in range(10)] for u in range(2)]
    why, rows = run(Stage(2, 10), users, lambda _: httpx.Response(504, content=b""))
    assert why is not None and "failed" in why
    assert 5 <= len(rows) < 20  # it stopped well before the 20 planned


def test_a_healthy_stage_asks_every_question_and_a_rate_limit_stops_the_run() -> None:
    users = [[q(f"u{u}-{n}") for n in range(3)] for u in range(3)]
    why, rows = run(Stage(3, 3, 1.0), users, lambda _: ok(answered()))
    assert why is None and len(rows) == 9 and {r.outcome for r in rows} == {"right"}
    with pytest.raises(loading.RateLimited, match=r"limits\.address_minute"):
        run(
            Stage(3, 3),
            users,
            lambda _: httpx.Response(429, json={"message_key": "limits.address_minute"}),
        )


def test_the_summary_gives_counts_and_percentiles_per_stage() -> None:
    rows = [
        loading.Asked(
            stage=0,
            stage_label="2:1",
            user=u,
            n=0,
            qid=f"q{u}",
            route="specific",
            started_s=0,
            http_status=200,
            first_event_s=1.0,
            first_words_s=2.0 + u,
            end_s=10.0 + u,
            decision="answered",
            expect=["answered"],
            outcome="right",
        )
        for u in range(2)
    ] + [
        loading.Asked(
            stage=1,
            stage_label="1:1",
            user=0,
            n=0,
            qid="q9",
            route="specific",
            started_s=30,
            http_status=502,
            end_s=0.5,
            expect=["answered"],
            outcome="non_2xx",
            error="HTTP 502",
        )
    ]
    stages = loading.summarize(rows)
    assert stages[0]["outcomes"] == {"right": 2}
    assert stages[0]["end_s"] == {"p50": 10.0, "p95": 11.0, "n": 2}
    assert stages[1]["outcomes"] == {"non_2xx": 1} and stages[1]["end_s"]["n"] == 0
    text = loading.summary_text(
        {
            "name": "t",
            "url": URL,
            "set": "s",
            "planned": 3,
            "estimate_usd": 0.1,
            "ceiling_usd": 0.2,
            "began_utc": "x",
        },
        stages,
    )
    assert "| 0 | 2:1 | 2 | 2 | 0 | 0 |" in text and "| 1 | 1:1 | 1 | 0 | 0 | 1 |" in text


@pytest.fixture
def load_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    runs = tmp_path / "runs"
    (runs / "rec").mkdir(parents=True)
    (runs / "rec" / "traces.jsonl").write_text(
        json.dumps({"route": "specific", "cost_usd": 0.05}) + "\n", encoding="utf-8"
    )
    monkeypatch.setattr(eval_cli.runner, "runs_dir", lambda: runs)
    monkeypatch.setattr(loading, "reports_dir", lambda: tmp_path / "load")
    load_set = tmp_path / "load.jsonl"
    load_set.write_text(
        "".join(
            json.dumps(
                {
                    "qid": f"c{n}",
                    "set": "written",
                    "route_today": "specific",
                    "expect": "answered",
                    "question": f"invented {n}",
                }
            )
            + "\n"
            for n in range(4)
        ),
        encoding="utf-8",
    )
    return tmp_path


def invoke(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(eval_cli.app, ["load", *args])
    return result.exit_code, result.output


def test_at_max_usd_0_the_command_prints_its_estimate_and_asks_nothing(load_env: Path) -> None:
    code, out = invoke(
        "--url",
        URL,
        "--set",
        str(load_env / "load.jsonl"),
        "--name",
        "t1",
        "--stages",
        "2:2",
        "--costs-from",
        "rec",
        "--max-usd",
        "0",
    )
    assert code == 0, out
    assert "Items: 4 questions" in out and "Ceiling: $0.20" in out
    assert "--max-usd 0: the estimate only" in out
    assert not (load_env / "load").exists()
    code, out = invoke(
        "--url",
        URL,
        "--set",
        str(load_env / "load.jsonl"),
        "--name",
        "t1",
        "--stages",
        "2:2",
        "--costs-from",
        "rec",
        "--max-usd",
        "0.19",
    )
    assert code == 2 and "above --max-usd" in out


def test_the_command_refuses_a_url_with_a_path_or_plain_http(load_env: Path) -> None:
    for url in (f"{URL}/v1/ask", "http://load.example.test"):
        code, out = invoke(
            "--url",
            url,
            "--set",
            str(load_env / "load.jsonl"),
            "--name",
            "t2",
            "--costs-from",
            "rec",
            "--max-usd",
            "0",
        )
        assert code == 2 and "--url" in out


def test_a_run_writes_its_rows_request_ids_and_summary(
    load_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = httpx.AsyncClient
    counter = iter(range(100))

    def fake(**kwargs: Any) -> httpx.AsyncClient:
        return real(
            transport=httpx.MockTransport(lambda _: ok(answered(), f"rid-{next(counter)}")),
            **kwargs,
        )

    monkeypatch.setattr(eval_cli.httpx, "AsyncClient", fake)
    code, out = invoke(
        "--url",
        URL,
        "--set",
        str(load_env / "load.jsonl"),
        "--name",
        "t3",
        "--stages",
        "2:1,2:1",
        "--gap-s",
        "0",
        "--costs-from",
        "rec",
        "--max-usd",
        "1",
    )
    assert code == 0, out
    folder = load_env / "load" / "t3"
    rows = [
        json.loads(line)
        for line in (folder / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 4 and {r["outcome"] for r in rows} == {"right"}
    assert all("invented" not in json.dumps(r) for r in rows)  # no question text in the report
    assert sorted((folder / "request_ids.txt").read_text(encoding="utf-8").split()) == [
        f"rid-{n}" for n in range(4)
    ]
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert info["asked"] == 4 and info["stopped"] is None
    assert info["ceiling_usd"] == 0.2  # the printed ceiling, never a cent under it
    assert "| 1 | 2:1 | 2 | 2 |" in (folder / "summary.md").read_text(encoding="utf-8")
    code, out = invoke(
        "--url",
        URL,
        "--set",
        str(load_env / "load.jsonl"),
        "--name",
        "t3",
        "--costs-from",
        "rec",
        "--max-usd",
        "1",
    )
    assert code == 2 and "there already" in out  # a run's folder is never written twice
