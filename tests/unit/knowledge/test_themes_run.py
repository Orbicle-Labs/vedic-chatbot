"""Theme drafts (task A3.1, #402): the question file, the key of rule 10, which answers become
drafts (C's rules on #402), the stop before --max-usd, the pilot's lines and the command's
estimate. Invented questions only; no database, no search and no paid call."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import typer
from typer.testing import CliRunner

from vedic.answer import services as answer_services
from vedic.answer.pipeline import Services
from vedic.answer.summary import SummarySettings
from vedic.knowledge import cli, themes_run
from vedic.knowledge.themes_run import (
    USD_PER_DEEP_ANSWER,
    Answered,
    AuditedDrafts,
    ThemeQuestion,
    answer_basis,
    draft_key,
    fact_line,
    pending,
    read_questions,
    request_id,
    run_drafts,
    summary,
)
from vedic.ops.approved import ReviewError

ROWS = [
    {"id": "t01", "question": "What do the hymns say about the river crossing?", "language": "en"},
    {"id": "t02", "question": "What is taught about the lamp at the gate?", "language": "en"},
    {
        "id": "t03",
        "question": "Nadi paar karne ke baare mein kya kaha gaya?",
        "language": "hi-Latn",
    },
]
QUESTIONS = [ThemeQuestion(**row) for row in ROWS]


def write_rows(path: Path, rows: list[dict[str, str]]) -> Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return path


def answered(decision: str | None = "answered", **changes: Any) -> Answered:
    """A finished theme answer unless `changes` say otherwise. The reply's language is the
    question's unless a test sets it."""
    facts: dict[str, Any] = {"route": "theme", "deep": True, "usd": 0.15}
    facts.update(changes)
    return Answered(body={"decision": decision, "sentences": []}, decision=decision, **facts)


class FakeStore:
    def __init__(self, kept: set[str] | None = None, fail: bool = False) -> None:
        self.kept = set(kept or ())
        self.added: list[tuple[str, str]] = []
        self.fail = fail

    def has(self, key: str) -> bool:
        return key in self.kept

    def add(self, question: ThemeQuestion, answered: Answered, key: str) -> str:
        if self.fail:
            raise RuntimeError("the database is away")
        self.kept.add(key)
        self.added.append((question.id, key))
        return f"draft-{question.id}"


class FakeTables:
    """D's three functions over invented rows: the audit log by request ID, and the drafts."""

    def __init__(self, refuse: str | None = None) -> None:
        self.ask_log: dict[str, str] = {}
        self.drafts: dict[str, dict[str, Any]] = {}
        self.refuse = refuse

    def asked_before(self, request: str) -> str | None:
        return self.ask_log.get(request)

    def draft_for(self, request: str) -> str | None:
        found = self.drafts.get(request)
        return None if found is None else str(found["id"])

    def add_draft(
        self,
        question: str,
        language: str,
        answer: Mapping[str, Any],
        *,
        typed: str | None = None,
        source_request_id: str | None = None,
    ) -> str:
        if self.refuse is not None:
            raise ReviewError(self.refuse, "sentence_uncited")  # type: ignore[arg-type]
        assert source_request_id is not None
        row = {"id": f"d{len(self.drafts) + 1}", "question": question, "typed": typed}
        self.drafts[source_request_id] = {**row, "language": language}
        return str(row["id"])

    def store(self) -> AuditedDrafts:
        return AuditedDrafts(
            asked_before=self.asked_before, draft_for=self.draft_for, add_draft=self.add_draft
        )

    def answer(self, answers: dict[str, Answered]) -> themes_run.Answer:
        """As `_answer_theme`: every question asked writes its audit row under its request ID."""
        inner = by_id(answers)

        async def answer(question: ThemeQuestion, key: str) -> Answered:
            given = await inner(question, key)
            self.ask_log[request_id(key)] = given.decision or "unknown"
            return given

        return answer


def by_id(answers: dict[str, Answered], keys: list[str] | None = None) -> themes_run.Answer:
    async def answer(question: ThemeQuestion, key: str) -> Answered:
        if keys is not None:
            keys.append(key)
        given = answers[question.id]
        if given.reply_language is None:
            given = dataclasses.replace(given, reply_language=question.language)
        return given

    return answer


# ------------------------------------------------------------------ the question file


def test_the_questions_are_read_in_nfc_and_blank_lines_are_skipped(tmp_path: Path) -> None:
    decomposed = unicodedata.normalize("NFD", "What lamp burns at the café gate?")
    assert decomposed != unicodedata.normalize("NFC", decomposed)
    rows = [*ROWS, {"id": "t04", "question": decomposed, "language": "en"}]
    path = write_rows(tmp_path / "themes.jsonl", rows)
    path.write_text(path.read_text("utf-8") + "\n\n", "utf-8")
    read = read_questions(path)
    assert [q.id for q in read] == ["t01", "t02", "t03", "t04"]
    assert read[2].language == "hi-Latn"
    assert read[3].question == unicodedata.normalize("NFC", decomposed)


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("not json", "line 2"),
        (json.dumps({"id": "t09", "question": "Where?"}), "line 2"),
        (json.dumps({"id": "t09", "question": " ", "language": "en"}), "empty"),
        (json.dumps({"id": "t01", "question": "Again?", "language": "en"}), "twice"),
    ],
)
def test_a_bad_line_fails_the_whole_file(tmp_path: Path, line: str, why: str) -> None:
    path = tmp_path / "themes.jsonl"
    path.write_text(json.dumps(ROWS[0]) + "\n" + line + "\n", "utf-8")
    with pytest.raises(ValueError, match=why):
        read_questions(path)


# ------------------------------------------------------------------ rule 10


def test_the_key_follows_the_question_its_language_and_the_basis() -> None:
    first = draft_key(QUESTIONS[0], "basis-1")
    assert first == draft_key(QUESTIONS[0], "basis-1")
    assert first != draft_key(QUESTIONS[0], "basis-2")
    assert first != draft_key(QUESTIONS[0].model_copy(update={"language": "hi"}), "basis-1")
    assert request_id(first) == f"gen-themes-{first}"


def test_the_basis_changes_with_the_settings_and_the_prompts(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "pipeline.yaml").write_text("version: 1\n", "utf-8")
    (tmp_path / "prompts" / "write_deep").mkdir(parents=True)
    (tmp_path / "prompts" / "write_deep" / "v1.md").write_text("Write.\n", "utf-8")
    first = answer_basis("full", root=tmp_path)
    assert first == answer_basis("full", root=tmp_path)
    assert first != answer_basis("mini", root=tmp_path)
    (tmp_path / "prompts" / "write_deep" / "v2.md").write_text("Write well.\n", "utf-8")
    second = answer_basis("full", root=tmp_path)
    assert second != first
    (tmp_path / "config" / "pipeline.yaml").write_text("version: 2\n", "utf-8")
    assert answer_basis("full", root=tmp_path) != second


def test_of_app_yaml_only_what_touches_an_answer_is_in_the_basis(tmp_path: Path) -> None:
    """D on #402: raising the daily cap must not make every key new and pay a second run."""
    app = tmp_path / "config" / "app.yaml"
    app.parent.mkdir()
    app.write_text(
        "scope:\n  searched_languages: [hi, en]\nspend:\n  daily_cap_usd: 100\n", "utf-8"
    )
    first = answer_basis("full", root=tmp_path)
    app.write_text(
        "scope:\n  searched_languages: [hi, en]\nspend:\n  daily_cap_usd: 150\n", "utf-8"
    )
    assert answer_basis("full", root=tmp_path) == first
    app.write_text("scope:\n  searched_languages: [hi]\nspend:\n  daily_cap_usd: 150\n", "utf-8")
    assert answer_basis("full", root=tmp_path) != first


def test_a_question_asked_on_the_same_basis_is_skipped() -> None:
    store = FakeStore(kept={draft_key(QUESTIONS[1], "b")})
    todo, skipped = pending(QUESTIONS, "b", store)
    assert [q.id for q, _ in todo] == ["t01", "t03"]
    assert [(s.id, s.outcome) for s in skipped] == [("t02", "skipped")]


def test_a_second_run_asks_nothing_again_stored_or_not() -> None:
    """D's store by request ID (#402): a declined question has its audit row, a stored one its
    draft, so neither is asked or paid for again."""
    tables = FakeTables()
    store = tables.store()
    todo, _ = pending(QUESTIONS, "b", store)
    answers = {
        "t01": answered(standalone="The river crossing in the hymns?"),
        "t02": answered("declined"),
        "t03": dataclasses.replace(answered("partial"), body={"language": "hi", "sentences": []}),
    }
    results = asyncio.run(run_drafts(todo, answer=tables.answer(answers), store=store))
    assert [(r.id, r.outcome, r.draft_id) for r in results] == [
        ("t01", "stored", "d1"),
        ("t02", "declined", None),
        ("t03", "stored", "d2"),
    ]
    first, third = (tables.drafts[request_id(key)] for _, key in (todo[0], todo[2]))
    # The draft keeps the standalone form as its question and the typed one as typed (D-62).
    assert first["question"] == "The river crossing in the hymns?"
    assert first["typed"] == QUESTIONS[0].question
    assert third["question"] == QUESTIONS[2].question  # no standalone form: the typed one
    # The draft takes the reply's language from the shown answer when it has one (D on #402).
    assert (first["language"], third["language"]) == ("en", "hi")

    again, skipped = pending(QUESTIONS, "b", tables.store())
    assert again == []
    assert len(skipped) == 3


def test_a_draft_the_committee_could_not_approve_is_named_not_stored() -> None:
    tables = FakeTables(refuse="unservable")
    todo = [(QUESTIONS[0], "k0")]
    results = asyncio.run(
        run_drafts(todo, answer=tables.answer({"t01": answered()}), store=tables.store())
    )
    assert [(r.id, r.outcome, r.draft_id) for r in results] == [("t01", "unservable", None)]
    assert summary(results)[1] == "Not stored, unservable: t01 (theme)"


def test_any_other_refusal_of_the_store_stops_the_run() -> None:
    tables = FakeTables(refuse="wrong_status")
    with pytest.raises(ReviewError):
        asyncio.run(
            run_drafts(
                [(QUESTIONS[0], "k0")],
                answer=tables.answer({"t01": answered()}),
                store=tables.store(),
            )
        )


# ------------------------------------------------------------------ which answers become drafts


def test_only_a_finished_deep_answer_in_the_questions_language_becomes_a_draft() -> None:
    questions = [
        ThemeQuestion(id=f"t{n}", question=f"Invented theme {n}?", language="en") for n in range(9)
    ]
    answers = {
        "t0": answered("answered"),
        "t1": answered("partial", facts={"deep_parts": 3, "written": 9, "shown": 8}),
        "t2": answered("declined"),
        "t3": answered("answered", route="specific"),  # deep by `detailed`: stored (C)
        "t4": answered("answered", route="list", deep=False),
        "t5": answered("approved", approved=True),
        "t6": answered(None, failed=True, route=None),
        "t7": answered("partial", cut=True),  # a cut-off writer or check (C on #402)
        "t8": answered("answered", reply_language="hi"),
    }
    store = FakeStore()
    todo = [(q, draft_key(q, "b")) for q in questions]
    results = asyncio.run(run_drafts(todo, answer=by_id(answers), store=store))
    assert [(r.id, r.outcome) for r in results] == [
        ("t0", "stored"),
        ("t1", "stored"),
        ("t2", "declined"),
        ("t3", "stored"),
        ("t4", "not_deep"),
        ("t5", "approved"),
        ("t6", "failed"),
        ("t7", "cut"),
        ("t8", "language"),
    ]
    assert [question_id for question_id, _ in store.added] == ["t0", "t1", "t3"]
    assert results[1].draft_id == "draft-t1"
    assert summary(results) == [
        "Theme drafts: approved 1, cut 1, declined 1, failed 1, language 1, not_deep 1, "
        "stored 3 of 9.",
        "Not stored, failed: t6",
        "Not stored, approved: t5 (theme)",
        "Not stored, not_deep: t4 (list)",
        "Not stored, cut: t7 (theme)",
        "Not stored, declined: t2 (theme)",
        "Not stored, language: t8 (theme)",
    ]


def test_each_question_prints_its_numbers_and_no_text() -> None:
    lines: list[str] = []
    facts = {"deep_parts": 3, "deep_check": "opus", "written": 9, "shown": 8, "usd": 0.1612}
    todo = [(QUESTIONS[0], "k0")]
    asyncio.run(
        run_drafts(
            todo,
            answer=by_id({"t01": answered("partial", facts=facts)}),
            store=FakeStore(),
            report=lambda result: lines.append(fact_line(result)),
        )
    )
    assert lines == [
        "t01 gen-themes-k0: stored, route theme, decision partial. deep_parts=3 deep_check=opus "
        "written=9 shown=8 usd=0.1612"
    ]
    assert QUESTIONS[0].question not in lines[0]


def test_the_run_stops_before_a_question_that_could_pass_max_usd() -> None:
    store = FakeStore()
    todo = [(q, draft_key(q, "b")) for q in QUESTIONS]
    answers = {q.id: answered(usd=0.20) for q in QUESTIONS}
    # After two answers 0.40 is spent; a third could reach 0.40 + the ceiling, above 0.55.
    results = asyncio.run(run_drafts(todo, answer=by_id(answers), store=store, max_usd=0.55))
    assert [r.outcome for r in results] == ["stored", "stored", "stopped"]
    assert 0.40 + USD_PER_DEEP_ANSWER > 0.55


def test_a_store_that_fails_stops_the_run_loudly() -> None:
    todo = [(q, draft_key(q, "b")) for q in QUESTIONS]
    with pytest.raises(RuntimeError):
        asyncio.run(
            run_drafts(
                todo,
                answer=by_id({q.id: answered() for q in QUESTIONS}),
                store=FakeStore(fail=True),
            )
        )


# ------------------------------------------------------------------ the command (rule 4)


@pytest.fixture
def command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(cli, "theme_store", FakeStore)
    monkeypatch.setattr(themes_run, "answer_basis", lambda scope, root=None: f"basis-{scope}")

    async def no_answers(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no question may be answered here")

    monkeypatch.setattr(cli, "_draft_themes", no_answers)
    return write_rows(tmp_path / "themes.jsonl", ROWS)


def run_command(*args: str) -> Any:
    return CliRunner().invoke(cli.app, ["themes", *args])


def test_max_usd_0_prints_the_estimate_and_asks_nothing(command: Path) -> None:
    result = run_command("--questions", str(command), "--max-usd", "0")
    assert result.exit_code == 0, result.output
    assert "Theme questions: 3, 0 asked before, 3 to ask." in result.output
    assert "Items: 3 deep answers. Tokens: about 120,000 in all." in result.output
    assert f"Cost estimate: ${3 * USD_PER_DEEP_ANSWER:.4f}" in result.output
    assert "estimate only" in result.output


def test_the_pilot_counts_only_its_first_questions(command: Path) -> None:
    result = run_command("--questions", str(command), "--first", "2", "--max-usd", "0")
    assert result.exit_code == 0, result.output
    assert "The pilot: the first 2." in result.output
    assert f"Cost estimate: ${2 * USD_PER_DEEP_ANSWER:.4f}" in result.output


def test_an_estimate_above_max_usd_is_refused(command: Path) -> None:
    result = run_command("--questions", str(command), "--max-usd", "0.5")
    assert result.exit_code == 1
    assert "Refused: the estimate is above --max-usd 0.5." in result.output


def test_without_max_usd_and_nobody_to_type_it_refuses(command: Path) -> None:
    result = run_command("--questions", str(command))
    assert result.exit_code == 2
    assert "nobody here can type a yes" in result.output


def test_a_missing_question_file_is_refused(command: Path) -> None:
    result = run_command("--questions", str(command.with_name("none.jsonl")), "--max-usd", "0")
    assert result.exit_code == 2
    assert result.output.startswith("Refused:")


def test_the_run_needs_the_passages_dense_arm(capsys: pytest.CaptureFixture[str]) -> None:
    """C on #402: drafts written on keywords alone would show nowhere, so the run refuses
    before any paid call. The sets' arm may be missing, as on the full library (#38)."""
    cli.check_theme_arms(("dense_passage", "kw_passage", "kw_mantra", "exact_mantra"))
    shown = capsys.readouterr().out
    assert "Search arms wired: dense_passage, kw_passage, kw_mantra, exact_mantra" in shown
    assert "not wired: dense_question" in shown
    with pytest.raises(typer.Exit):
        cli.check_theme_arms(("kw_passage", "kw_mantra", "exact_mantra"))
    assert (
        "Refused: the passages' dense arm (dense_passage) is not wired." in capsys.readouterr().out
    )


def test_the_drafts_are_written_with_the_summary_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """C on #402: landing 83 turned D-78's summary on in build_services. An approved answer
    shows none, so the drafts are written with it off, and with every other setting as built."""
    built = Services(
        retriever=cast(Any, object()),
        selector=cast(Any, object()),
        works=lambda ids: {},
        arms=("dense_passage", "kw_passage"),
        summary=SummarySettings(),
    )

    async def build(scope: str) -> Services:
        return built

    seen: list[Services] = []

    async def answer(question: ThemeQuestion, key: str, services: Services) -> Answered:
        seen.append(services)
        return dataclasses.replace(answered(), reply_language=question.language)

    monkeypatch.setattr(answer_services, "build_services", build)
    monkeypatch.setattr(cli, "_answer_theme", answer)
    results = asyncio.run(cli._draft_themes([(QUESTIONS[0], "k0")], "full", FakeStore(), None))
    assert [r.outcome for r in results] == ["stored"]
    assert [s.summary for s in seen] == [None]
    assert seen == [dataclasses.replace(built, summary=None)]
