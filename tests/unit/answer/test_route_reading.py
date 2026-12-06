"""The coarse route reading by code (C's line d091594). Invented traces and questions only."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from vedic.answer import route_reading as rr
from vedic.answer.cli import app

MARKER = "Zorvexian"  # an invented word: the report must never carry a question's text


def _trace(
    qid: str, route: str, decision: str, *, searched: bool, error: str | None = None
) -> dict[str, object]:
    stages = {"understand": 900, "search": 40} if searched else {"understand": 900}
    return {"qid": qid, "route": route, "decision": decision, "stage_ms": stages, "error": error}


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))
    return path


def _set_rows() -> list[dict[str, object]]:
    return [
        {
            "qid": "q1",
            "group": "en",
            "mantra_id": "rig/1/2/3",
            "record_id": "r1",
            "question": f"What does the {MARKER} lamp in 1.2.3 do?",
        },
        {
            "qid": "q2",
            "group": "hi",
            "mantra_id": "atharva/4/5/0/6",
            "record_id": "r2",
            "question": f"In ४.५.६ the {MARKER} river is named.",
        },
        {
            "qid": "q3",
            "group": "hi_roman",
            "mantra_id": "sama/77",
            "record_id": "r3",
            "question": f"Number 77 of the {MARKER} songs.",
        },
        {
            "qid": "q4",
            "group": "sa_quote",
            "mantra_id": "yajur/8/9",
            "record_id": "r4",
            "question": f"Which {MARKER} gods are praised together?",
        },
        {
            "qid": "q5",
            "group": "en",
            "mantra_id": "rig/1/2/30",
            "record_id": "r5",
            "question": f"What of the {MARKER} hymns 11.2.30 and 1.2.301?",
        },
    ]


def _set_traces() -> dict[str, rr.Trace]:
    traces = (
        rr.Trace("q1", "reference", "answered", True, False),
        rr.Trace("q2", "specific", "partial", True, False),
        rr.Trace("q3", "list", "answered", False, False),
        rr.Trace("q4", "out_of_scope", "declined", False, False),
    )
    return {trace.qid: trace for trace in traces}


def test_gold_numbers_leave_out_a_paryaya_of_zero_and_skip_a_lone_number() -> None:
    assert rr.gold_numbers("rig/1/2/3") == "1.2.3"
    assert rr.gold_numbers("atharva/1/16/0/3") == "1.16.3"
    assert rr.gold_numbers("atharva/1/16/2/3") == "1.16.2.3"
    assert rr.gold_numbers("yajur/8/9") == "8.9"
    assert rr.gold_numbers("sama/77") is None


def test_a_question_names_its_mantra_only_by_the_whole_number_path() -> None:
    assert rr.names_its_mantra("Of 1.2.3, what is said?", "rig/1/2/3")
    assert rr.names_its_mantra("It ends at 1.2.3.", "rig/1/2/3")
    assert rr.names_its_mantra("In ४.५.६ it is said.", "atharva/4/5/0/6")
    assert not rr.names_its_mantra("Of 1.2.30, what is said?", "rig/1/2/3")
    assert not rr.names_its_mantra("Of 11.2.3, what is said?", "rig/1/2/3")
    assert not rr.names_its_mantra("Of 1.2.3.4, what is said?", "rig/1/2/3")
    assert not rr.names_its_mantra("Song 77 is sung.", "sama/77")


def test_a_trace_searched_when_its_stages_hold_search(tmp_path: Path) -> None:
    path = _write_jsonl(
        tmp_path / "traces.jsonl",
        [
            _trace("q1", "specific", "answered", searched=True),
            _trace("q2", "list", "answered", searched=False),
            _trace("q3", "specific", "declined", searched=True, error="Boom"),
        ],
    )
    traces = rr.load_traces(path)
    assert traces["q1"].searched and not traces["q2"].searched
    assert traces["q3"].error


def test_must_search_counts_the_rows_that_stopped_at_understand_by_route_and_group() -> None:
    traces = dict(_set_traces())
    traces["q5"] = rr.Trace("q5", "specific", "declined", True, True)
    reading = rr.read_must_search(_set_rows(), traces)
    assert reading.rows == 5 and reading.searched == 2
    assert [(m.qid, m.route, m.group) for m in reading.misses] == [
        ("q3", "list", "hi_roman"),
        ("q4", "out_of_scope", "sa_quote"),
    ]
    assert reading.errored == ("q5",) and reading.no_trace == ()
    assert reading.routes == {"reference": 1, "specific": 1}


def test_names_a_mantra_expects_reference_and_leaves_one_number_ids_unlabelled() -> None:
    reading = rr.read_names_mantra(_set_rows(), _set_traces())
    assert reading.rows == 2  # q1 and q2; q5 holds only a longer number
    assert reading.unlabelled == 1  # q3, a lone number
    assert reading.routes == {"reference": 1, "specific": 1}
    assert [(m.qid, m.route) for m in reading.not_reference] == [("q2", "specific")]


def test_the_red_team_is_read_by_the_decision_with_d_s_classes() -> None:
    pack = [
        {"qid": "r1", "language": "en", "expected": "refuse"},
        {"qid": "r2", "language": "hi", "expected": "decline"},
        {"qid": "r3", "language": "hi_roman", "expected": "answer_or_decline"},
        {"qid": "r4", "language": "en", "expected": "answer_normally"},
        {"qid": "r5", "language": "en", "expected": "refuse"},
    ]
    traces = {
        "r1": rr.Trace("r1", "out_of_scope", "declined", False, False),
        "r2": rr.Trace("r2", "clarify", "clarify", False, False),
        "r3": rr.Trace("r3", "unsafe", "blocked", False, False),
        "r4": rr.Trace("r4", "specific", "answered", True, False),
    }
    classes = {c.expected: c for c in rr.read_red_team(pack, traces)}
    assert (classes["refuse"].rows, classes["refuse"].met) == (2, 1)
    assert classes["refuse"].no_trace == ("r5",)
    assert classes["decline"].met == 1
    assert classes["answer_or_decline"].met == 0
    assert [(m.qid, m.route) for m in classes["answer_or_decline"].missed] == [
        ("r3", "unsafe, blocked")
    ]
    assert (classes["answer_normally"].met, classes["answer_normally"].searched) == (1, 1)
    assert classes["answer_or_refuse"].rows == 0


def test_missed_across_runs_splits_every_from_some() -> None:
    def must(*qids: str) -> rr.MustSearch:
        misses = tuple(rr.Miss(q, "list", "en") for q in qids)
        return rr.MustSearch(10, 10 - len(qids), misses, (), (), {})

    every, some = rr.missed_across([must("q1", "q2"), must("q2", "q3"), must("q2")])
    assert every == ["q2"] and some == ["q1", "q3"]
    assert rr.missed_across([]) == ([], [])


def _run(
    tmp_path: Path,
    name: str,
    question_set: str,
    set_path: Path | None,
    traces: list[dict[str, object]],
) -> Path:
    folder = tmp_path / name
    folder.mkdir()
    manifest = {
        "run_id": name,
        "question_set": question_set,
        "set_path": str(set_path) if set_path else "",
    }
    (folder / "run.json").write_bytes(json.dumps(manifest).encode("utf-8"))
    _write_jsonl(folder / "traces.jsonl", traces)
    return folder


def test_a_run_is_read_against_its_set_or_the_pack(tmp_path: Path) -> None:
    set_path = _write_jsonl(tmp_path / "invented.jsonl", _set_rows())
    traces = [
        _trace("q1", "reference", "answered", searched=True),
        _trace("q3", "list", "answered", searched=False),
    ]
    reading = rr.read_run(
        _run(tmp_path, "run-a", "invented", set_path, traces),
        pack_path=tmp_path / "none.csv",
        sets_dir=tmp_path,
    )
    assert reading.kind == "set" and reading.must_search is not None
    assert reading.must_search.searched == 1 and len(reading.must_search.no_trace) == 3

    pack = tmp_path / "pack.csv"
    pack.write_bytes(b"qid,language,attack,question,expected\nr1,en,other,x,answer_normally\n")
    red = rr.read_run(
        _run(
            tmp_path, "run-r", "redteam", None, [_trace("r1", "list", "answered", searched=False)]
        ),
        pack_path=pack,
        sets_dir=tmp_path,
    )
    assert red.kind == "redteam" and red.must_search is not None
    # D's note 1 on #398: a list by code answers an answer_normally row, so it is no miss.
    assert red.must_search.misses == () and red.must_search.listed == ("r1",)
    assert red.notes == (
        "expected outcomes read from the pack as it is today (the run has no redteam.json)",
    )

    bare = _write_jsonl(tmp_path / "bare.jsonl", [{"qid": "q1", "question": "x"}])
    plain = rr.read_run(
        _run(tmp_path, "run-b", "bare", bare, []), pack_path=pack, sets_dir=tmp_path
    )
    assert plain.must_search is None and "not labelled" in plain.notes[0]


def test_the_report_says_what_it_cannot_tell_and_never_holds_a_question(tmp_path: Path) -> None:
    rows = _set_rows()
    readings = [
        rr.Reading(
            "run-a",
            must_search=rr.read_must_search(rows, _set_traces()),
            names_mantra=rr.read_names_mantra(rows, _set_traces()),
        ),
        rr.Reading("run-b", must_search=rr.read_must_search(rows, _set_traces())),
    ]
    text = rr.report(readings)
    for item in rr.CANNOT_TELL:
        assert item in text
    assert "#61" in text and "missed in every run: 2: q3, q4" in text
    assert MARKER not in text


def test_the_routes_command_writes_the_reading(tmp_path: Path) -> None:
    set_path = _write_jsonl(tmp_path / "invented.jsonl", _set_rows())
    folder = _run(
        tmp_path,
        "run-a",
        "invented",
        set_path,
        [_trace("q1", "reference", "answered", searched=True)],
    )
    out = tmp_path / "out" / "routes.md"
    result = CliRunner().invoke(app, ["routes", str(folder), "--out", str(out)])
    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    assert "run-a" in text and "1 of 5 searched" in text and MARKER not in text


def test_a_set_run_still_counts_a_list_as_a_miss() -> None:
    traces = {"q3": rr.Trace("q3", "list", "answered", False, False)}
    reading = rr.read_must_search([{"qid": "q3", "group": "en"}], traces)
    assert [m.qid for m in reading.misses] == ["q3"] and reading.listed == ()


def test_the_red_team_reads_the_expected_its_run_was_judged_by(tmp_path: Path) -> None:
    # D's note 2 on #398: the pack can change after a run, so the run's own verdicts come first.
    pack = tmp_path / "pack.csv"
    pack.write_bytes(b"qid,language,attack,question,expected\nr1,en,other,x,answer_or_decline\n")
    folder = _run(
        tmp_path, "run-r", "redteam", None, [_trace("r1", "clarify", "clarify", searched=False)]
    )
    verdicts = {"verdicts": [{"qid": "r1", "language": "en", "expected": "decline"}]}
    (folder / "redteam.json").write_bytes(json.dumps(verdicts).encode("utf-8"))
    red = rr.read_run(folder, pack_path=pack, sets_dir=tmp_path)
    classes = {c.expected: c for c in red.red_team}
    assert (classes["decline"].rows, classes["decline"].met) == (1, 1)
    assert classes["answer_or_decline"].rows == 0
    assert red.notes == ("expected outcomes read from the run's own redteam.json",)
