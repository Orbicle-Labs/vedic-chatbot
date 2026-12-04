"""`human-v0` (task D2.8): the writers' sheet, the loader, the held-out part and its log, and how
the runner and the judge treat a question that people wrote. Invented questions only, the
invented pipeline, and no library."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.evals import cli, human, runner
from vedic.evals import judge as judging
from vedic.evals.human import HumanQuestion
from vedic.evals.score import Ranked

app_runner = CliRunner()


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here may build the live services."""
    from vedic.api import wiring

    async def refuse(scope: str) -> None:
        raise AssertionError("a unit test reached the live services")

    monkeypatch.setattr(wiring, "live_pipeline", refuse)


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The set's folder, the run folder and the history file, all in tmp_path."""
    monkeypatch.setattr(human, "set_dir", lambda: tmp_path / "human-v0")
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "HISTORY", tmp_path / "history.csv")
    return tmp_path / "human-v0"


# As on GitHub's runner: colour on and a narrow screen, where Typer's usage box would colour
# and wrap an error. Every message a test reads must come through as plain text.
GITHUB_LIKE = {"FORCE_COLOR": "1", "COLUMNS": "60", "TERM": "xterm-256color"}


def invoke(*args: str) -> tuple[int, str]:
    result = app_runner.invoke(cli.app, list(args), env=GITHUB_LIKE)
    return result.exit_code, result.output


ROWS = [
    # qid, writer, question, language, group, answerable, mantras, note
    (
        "h001",
        "t1",
        "What does the first hymn ask of the invented god?",
        "en",
        "reference",
        "yes",
        "RV 1.1.1",
        "",
    ),
    ("h002", "t1", "आविष्कृत देवता के बारे में भाष्यकार क्या कहते हैं?", "hi", "specific", "unsure", "", ""),
    (
        "h003",
        "t2",
        "kya ved mein invented nadi ka varnan hai?",
        "hi_roman",
        "theme",
        "yes",
        "Rigveda 10.129; AV 1.16.3",
        "two places",
    ),
    ("h004", "t2", "Who won the invented cricket match?", "en", "out_of_scope", "no", "", ""),
    ("h005", "", "", "", "", "", "", ""),  # an empty row is skipped
]


def write_sheet(path: Path, rows: list[tuple[str, ...]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(human.SHEET_COLUMNS)
        writer.writerows(rows)
    return path


def asked(qid: str, part: human.Part, **changes: object) -> HumanQuestion:
    values: dict[str, object] = {
        "qid": qid,
        "question": f"Invented question {qid}?",
        "language": "en",
        "group": "specific",
        "answerable": True,
        "mantra_keys": ("rig/1/2/3",),
        "part": part,
    }
    values.update(changes)
    return HumanQuestion.model_validate(values)


# ---------------------------------------------------------------- the sheet and the loader


def test_the_blank_pack_has_its_ids_and_the_page_and_is_never_written_over(
    folders: Path,
) -> None:
    code, out = invoke("human-pack", "--max-usd", "0", "--rows", "12")
    assert code == 0, out
    with (folders / human.SHEET_FILE).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == human.SHEET_COLUMNS
    assert [row[0] for row in rows[1:]] == [f"h{n:03d}" for n in range(1, 13)]
    assert all(cell == "" for row in rows[1:] for cell in row[1:])
    assert (folders / "INSTRUCTIONS.md").is_file()
    code, out = invoke("human-pack", "--max-usd", "0")
    assert code == 2
    assert "already there" in out


def test_an_invented_sheet_loads_with_its_parts_and_mantra_keys(tmp_path: Path) -> None:
    questions = human.read_sheet([write_sheet(tmp_path / "sheet.csv", ROWS)])
    by_qid = {q.qid: q for q in questions}
    assert sorted(by_qid) == ["h001", "h002", "h003", "h004"]
    assert by_qid["h001"].mantra_keys == ("rig/1/1/1",)
    assert by_qid["h003"].mantra_keys == ("rig/10/129/*", "atharva/1/16/3")
    assert by_qid["h002"].answerable is None
    assert by_qid["h004"].answerable is False
    assert by_qid["h003"].writer == "t2" and by_qid["h003"].note == "two places"
    assert all(q.part == human.part_of(q.qid) for q in questions)


def test_every_problem_in_a_sheet_is_named_by_row_and_column_without_its_text(
    tmp_path: Path,
) -> None:
    rows = [
        (
            "h001",
            "t1",
            "An invented question with a bad language?",
            "xx",
            "specific",
            "yes",
            "",
            "",
        ),
        ("h002", "t1", "An invented question with a bad group?", "en", "story", "maybe", "", ""),
        (
            "h003",
            "t1",
            "An invented question citing no Veda?",
            "en",
            "reference",
            "yes",
            "1.1.1",
            "",
        ),
        (
            "h004",
            "t1",
            "An invented question nobody can answer?",
            "en",
            "specific",
            "no",
            "RV 1.1.1",
            "",
        ),
        ("h004", "t1", "An invented question with a used qid?", "en", "specific", "yes", "", ""),
        (
            "h006",
            "t1",
            "an invented question with a BAD language?",
            "en",
            "specific",
            "yes",
            "",
            "",
        ),
    ]
    with pytest.raises(human.SheetError) as caught:
        human.read_sheet([write_sheet(tmp_path / "sheet.csv", rows)])
    problems = caught.value.problems
    joined = "\n".join(problems)
    assert "row 2 (h001): language" in joined
    assert "row 3 (h002): route" in joined and "row 3 (h002): answerable" in joined
    assert "row 4 (h003): mantras holds a piece with no reference" in joined
    assert "row 5 (h004): mantras must be empty" in joined
    assert "row 6 (h004): the qid is used twice" in joined
    assert "row 7 (h006): the same question as h001" in joined
    assert "invented question" not in joined.lower()


def test_the_route_column_takes_c_s_ten_routes_and_an_old_group_column_still_loads(
    tmp_path: Path,
) -> None:
    assert set(human.ROUTES) == {
        "reference",
        "list",
        "mantra_quote",
        "word_meaning",
        "specific",
        "theme",
        "compare",
        "coverage",
        "clarify",
        "out_of_scope",
    }
    path = tmp_path / "old.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["group" if c == "route" else c for c in human.SHEET_COLUMNS])
        writer.writerow(
            ["h001", "t1", "An invented and unclear question?", "en", "clarify", "unsure", "", ""]
        )
    [loaded] = human.read_sheet([path])
    assert loaded.group == "clarify"


def test_a_set_like_sanskrit100_names_its_works_and_keeps_no_held_out_part(
    folders: Path, tmp_path: Path
) -> None:
    path = tmp_path / "sanskrit.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*human.SHEET_COLUMNS, "works"])
        for n in range(1, 11):
            writer.writerow(
                [
                    f"s{n:03d}",
                    "x",
                    f"Invented Sanskrit question {n}?",
                    "en",
                    "specific",
                    "yes",
                    f"RV 1.{n}.1",
                    "",
                    "InventedSkWork; OtherSk",
                ]
            )
    out = tmp_path / "sanskrit100.jsonl"
    code, text = invoke(
        "human-load", "--sheet", str(path), "--out", str(out), "--no-held-out", "--max-usd", "0"
    )
    assert code == 0, text
    loaded = human.load_set(out, part=None)
    assert len(loaded) == 10 and all(q.part == "open" for q in loaded)
    assert loaded[0].work_ids == ("InventedSkWork", "OtherSk")
    assert loaded[0].expected_records() == {
        "InventedSkWork|rig/1/1/1|1",
        "OtherSk|rig/1/1/1|1",
    }


def test_the_record_measures_apply_when_a_set_names_its_works() -> None:
    q = asked("s1", "open", work_ids=("W",), mantra_keys=("rig/9/9/9",))
    hits = runner.question_hits(q, trace("s1", "p1"), FOUND, {}, None)
    assert hits["record_in_pool"] is True and hits["record_in_selected"] is False
    without = runner.question_hits(asked("h1", "open"), trace("h1", "p1"), FOUND, {}, None)
    assert without["record_in_pool"] is None


def test_the_twin_work_s_record_counts_in_its_own_measure_only() -> None:
    # #148: the same author's other-language record on the same mantra
    found = {"p1": Ranked(mantra_id="rig/9/9/9", record_id="Hi|rig/9/9/9|1")}
    q = asked("s1", "open", work_ids=("Sk",), mantra_keys=("rig/9/9/9",))
    chosen = trace("s1", "p1").model_copy(update={"selected_ids": ("p1",)})
    plain = runner.question_hits(q, chosen, found, {}, None)
    assert plain["record_in_selected"] is False and plain["record_or_twin_in_selected"] is False
    twinned = runner.with_twin_works([q], runner.twin_works([("Sk", "Hi"), ("X", None)]))[0]
    assert isinstance(twinned, HumanQuestion) and twinned.twin_work_ids == ("Hi",)
    hits = runner.question_hits(twinned, chosen, found, {}, None)
    assert hits["record_in_selected"] is False and hits["record_or_twin_in_selected"] is True
    assert "twin_work_ids" not in twinned.model_dump_json()  # never written into a set file
    # the twin map runs both ways
    assert runner.twin_works([("Sk", "Hi")]) == {"Sk": {"Hi"}, "Hi": {"Sk"}}


def test_a_record_linked_by_its_text_counts_under_its_stored_row_id() -> None:
    # #315 (A on #283): a record A linked by its own text keeps its row ID, which an ID built
    # from the work and the mantra does not name. The stored IDs are read when a run loads the
    # set, for the named works and their twins, on the named mantras only.
    q = asked("s1", "open", work_ids=("W",), mantra_keys=("rig/9/9/9", "rig/8/8/*"))
    twinned = runner.with_twin_works([q], runner.twin_works([("W", "T")]))
    stored = [
        ("W", "rig/9/9/9", "W|row/354|1"),
        ("T", "rig/9/9/9", "T|row/12|1"),
        ("W", "rig/7/7/7", "W|row/99|1"),  # a mantra the question does not name
        ("X", "rig/9/9/9", "X|row/5|1"),  # a work the question does not name
    ]
    loaded = runner.with_stored_records(twinned, stored)[0]
    assert isinstance(loaded, HumanQuestion)
    assert loaded.expected_records() == {"W|rig/9/9/9|1", "W|row/354|1"}
    assert loaded.twin_records() == {"T|rig/9/9/9|1", "T|row/12|1"}
    found = {"p1": Ranked(mantra_id="rig/9/9/9", record_id="W|row/354|1")}
    chosen = trace("s1", "p1").model_copy(update={"selected_ids": ("p1",)})
    assert runner.question_hits(loaded, chosen, found, {}, None)["record_in_selected"] is True
    assert "stored_records" not in loaded.model_dump_json()  # never written into a set file
    # a question that names no works is left as it is
    plain = asked("h1", "open")
    assert runner.with_stored_records([plain], stored) == [plain]


def test_a_failed_twin_lookup_still_reads_the_stored_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # C on #336: the twin lookup and the stored records are two lookups. When the first fails,
    # the named work's own stored row IDs must still count.
    def no_twins() -> dict[str, set[str]]:
        raise RuntimeError("no twin column")

    q = asked("s1", "open", work_ids=("W",), mantra_keys=("rig/9/9/9",))
    monkeypatch.setattr(runner, "library_twin_works", no_twins)
    monkeypatch.setattr(
        runner, "library_records", lambda questions: [("W", "rig/9/9/9", "W|row/354|1")]
    )
    loaded = cli._with_twins([q], invented=False)[0]
    assert isinstance(loaded, HumanQuestion)
    assert loaded.expected_records() == {"W|rig/9/9/9|1", "W|row/354|1"}
    assert loaded.twin_work_ids == ()


def test_a_sheet_without_its_columns_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    path.write_text("qid,question\nh001,An invented question?\n", encoding="utf-8")
    with pytest.raises(human.SheetError, match="1 problems"):
        human.read_sheet([path])


def test_the_held_out_part_follows_the_id_only_and_is_about_one_in_five() -> None:
    qids = human.blank_qids(1000)
    parts = [human.part_of(q) for q in qids]
    assert parts == [human.part_of(q) for q in qids]
    share = parts.count("held_out") / len(parts)
    assert 0.15 < share < 0.25


def test_a_key_takes_a_whole_hymn_and_the_atharvaveda_paryaya_of_zero() -> None:
    assert human.key_matches("rig/10/129/*", "rig/10/129/7")
    assert not human.key_matches("rig/10/129/*", "rig/10/12/9")
    assert human.key_matches("atharva/1/16/3", "atharva/1/16/0/3")
    assert not human.key_matches("rig/1/1/1", "rig/1/1/2")


# ---------------------------------------------------------------- vedic eval


def test_human_load_writes_the_set_and_prints_counts_but_no_question(folders: Path) -> None:
    write_sheet(folders / human.SHEET_FILE, ROWS)
    code, out = invoke("human-load", "--max-usd", "0")
    assert code == 0, out
    assert "Loaded 4 questions" in out
    assert "language" in out and "en 2" in out
    assert "invented" not in out.lower()
    assert len(human.load_set(part=None)) == 4


def test_human_load_refuses_a_sheet_with_problems_and_lists_them(folders: Path) -> None:
    write_sheet(
        folders / human.SHEET_FILE,
        [("h001", "t1", "An invented question?", "xx", "specific", "yes", "", "")],
    )
    code, out = invoke("human-load", "--max-usd", "0")
    assert code == 2
    assert "row 2 (h001): language" in out
    assert not human.questions_path().exists()


def write_parts(folders: Path) -> list[HumanQuestion]:
    rows = [asked("h001", "open"), asked("h002", "held_out"), asked("h003", "open")]
    human.write_set(rows)
    return rows


def test_a_run_of_human_v0_leaves_the_held_out_part_out(folders: Path) -> None:
    write_parts(folders)
    code, out = invoke(
        "run", "--set", "human-v0", "--invented", "--max-usd", "0", "--run-id", "open1"
    )
    assert code == 0, out
    assert "1 held-out questions left out" in out
    traces = runner.load_traces("open1")
    assert [t.qid for t in traces] == ["h001", "h003"]
    assert runner.load_info("open1").part == "open"
    assert not (folders / human.USES_FILE).exists()


def test_the_held_out_part_runs_only_when_the_flag_names_the_set_and_each_use_is_logged(
    folders: Path,
) -> None:
    write_parts(folders)
    code, out = invoke(
        "run", "--set", "human-v0", "--held-out", "smoke", "--invented", "--max-usd", "0"
    )
    assert code == 2
    assert "--held-out human-v0" in out
    for run_id in ("held1", "held2"):
        code, out = invoke(
            "run",
            "--set",
            "human-v0",
            "--held-out",
            "human-v0",
            "--invented",
            "--max-usd",
            "0",
            "--run-id",
            run_id,
        )
        assert code == 0, out
        assert [t.qid for t in runner.load_traces(run_id)] == ["h002"]
        assert runner.load_info(run_id).part == "held_out"
    assert "used 1 times before" in out and "held1" in out
    logged = human.uses(folders)
    assert [use["run_id"] for use in logged] == ["held1", "held2"]
    assert all(use["n_questions"] == 1 and use["invented"] for use in logged)


def test_held_out_on_a_set_without_one_is_refused(folders: Path, tmp_path: Path) -> None:
    path = tmp_path / "other.jsonl"
    path.write_text(
        '{"qid":"q1","group":"en","question":"Invented?","q_lang":"en","style":"direct",'
        '"collection":"rig","mantra_id":"rig/1/2/3","twin_group":"rig/1/2/3",'
        '"work_id":"W","record_id":"W|rig/1/2/3|1","char_start":0,"char_end":5,'
        '"chunk_lang":"en","c2_record_id":"rig.W#1","c2_chunk_id":"c1","gen_model":"m"}\n',
        encoding="utf-8",
    )
    code, out = invoke(
        "run", "--set", str(path), "--held-out", str(path), "--invented", "--max-usd", "0"
    )
    assert code == 2
    assert "has no held-out part" in out


# ---------------------------------------------------------------- measures and the judge


def trace(qid: str, *candidates: str, decision: str = "answered") -> runner.Trace:
    return runner.Trace(
        qid=qid,
        group="specific",
        request_id=f"r-{qid}",
        decision=decision,
        candidate_ids=candidates,
    )


FOUND = {
    "p1": Ranked(mantra_id="rig/9/9/9", record_id="W|rig/9/9/9|1"),
    "p2": Ranked(mantra_id="sama/77", record_id="W|sama/77|1"),
    "p3": Ranked(mantra_id="rig/10/129/4", record_id="W|rig/10/129/4|1"),
}


def test_mantra_recall_counts_what_people_expected_and_its_same_text_mantras() -> None:
    questions = [
        asked("h1", "open", mantra_keys=("rig/1/2/3",)),  # its twin sama/77 is found
        asked("h2", "open", mantra_keys=("rig/10/129/*",)),  # a hymn: rig/10/129/4 is found
        asked("h3", "open", mantra_keys=("rig/5/5/5",)),  # not found
        asked("h4", "open", mantra_keys=()),  # no mantra named: not counted
        asked("h5", "open", answerable=False, mantra_keys=()),  # cannot be answered: not counted
    ]
    traces = [trace(q.qid, "p1", "p2", "p3") for q in questions]
    same_text = {"rig/1/2/3": ["sama/77"]}
    values = runner.measures(questions, traces, FOUND, same_text)
    assert values["mantra_recall_10"] == round(2 / 3, 4)
    assert values["record_in_pool"] is None
    assert values["record_in_selected"] is None
    without_twins = runner.measures(questions, traces, FOUND)
    assert without_twins["mantra_recall_10"] == round(1 / 3, 4)


def test_compare_counts_only_the_questions_a_measure_applies_to() -> None:
    questions = [asked("h1", "open"), asked("h2", "open", mantra_keys=())]
    base = [trace("h1", "p1"), trace("h2", "p1")]
    new = [trace("h1", "p1", "p2"), trace("h2", "p1")]
    rows = {
        c.measure: c
        for c in runner.compare_runs(questions, base, new, FOUND, {"rig/1/2/3": ["sama/77"]})
    }
    assert rows["mantra_recall_10"].n == 1 and rows["mantra_recall_10"].new_wins == 1
    assert rows["record_in_pool"].n == 0
    assert rows["answered"].n == 2


def test_a_decline_of_a_question_its_writer_was_unsure_of_is_left_for_a_person() -> None:
    unsure = judging.Case(qid="h1", question="Invented?", answerable=None, decision="declined")
    assert judging.label(unsure, None) is None
    assert not judging.needs_judge(unsure)
    cannot = judging.Case(qid="h2", question="Invented?", answerable=False, decision="declined")
    assert judging.label(cannot, None) == "declined_right"
