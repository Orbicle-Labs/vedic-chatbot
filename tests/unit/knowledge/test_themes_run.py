"""Theme drafts (task A3.1, #402): the question file, the key of rule 10, which answers become
drafts, the stop before --max-usd, and the command's estimate. Invented questions only; no
database, no search and no paid call."""

from __future__ import annotations

import asyncio
import json
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.knowledge import cli, themes_run
from vedic.knowledge.themes_run import (
    USD_PER_DEEP_ANSWER,
    Answered,
    KeptDrafts,
    ThemeQuestion,
    answer_basis,
    draft_key,
    pending,
    read_questions,
    run_drafts,
    summary,
)

ROWS = [
    {"id": "t01", "question": "What do the hymns say about the river crossing?", "language": "en"},
    {"id": "t02", "question": "What is taught about the lamp at the gate?", "language": "en"},
    {"id": "t03", "question": "Nadi paar karne ke baare mein kya kaha gaya hai?", "language": "hi"},
]
QUESTIONS = [ThemeQuestion(**row) for row in ROWS]


def write_rows(path: Path, rows: list[dict[str, str]]) -> Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return path


def answered(decision: str | None = "answered", **changes: Any) -> Answered:
    facts: dict[str, Any] = {"deep": True, "approved": False, "failed": False, "usd": 0.15}
    facts.update(changes)
    return Answered(body={"decision": decision, "sentences": []}, decision=decision, **facts)


class FakeStore:
    def __init__(self, kept: set[str] | None = None, fail: bool = False) -> None:
        self.kept = set(kept or ())
        self.added: list[tuple[str, str]] = []
        self.fail = fail

    def has(self, key: str) -> bool:
        return key in self.kept

    def add(self, question: ThemeQuestion, body: Mapping[str, Any], key: str) -> str:
        if self.fail:
            raise RuntimeError("the database is away")
        self.kept.add(key)
        self.added.append((question.id, key))
        return f"draft-{question.id}"


def by_id(answers: dict[str, Answered]) -> themes_run.Answer:
    async def answer(question: ThemeQuestion) -> Answered:
        return answers[question.id]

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


def test_a_question_drafted_on_the_same_basis_is_skipped() -> None:
    store = FakeStore(kept={draft_key(QUESTIONS[1], "b")})
    todo, skipped = pending(QUESTIONS, "b", store)
    assert [q.id for q, _ in todo] == ["t01", "t03"]
    assert [(s.id, s.outcome) for s in skipped] == [("t02", "skipped")]


def test_a_second_run_pays_for_nothing_twice(tmp_path: Path) -> None:
    calls: list[str] = []

    def add_draft(
        question: str, language: str, answer: Mapping[str, Any], *, typed: str | None = None
    ) -> str:
        calls.append(question)
        return f"d{len(calls)}"

    path = tmp_path / "themes" / "drafts.jsonl"
    store = KeptDrafts(path, add_draft)
    todo, _ = pending(QUESTIONS, "b", store)
    answers = {q.id: answered() for q in QUESTIONS}
    asyncio.run(run_drafts(todo, answer=by_id(answers), store=store))
    assert len(calls) == 3
    kept = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    assert [k["id"] for k in kept] == ["t01", "t02", "t03"]
    assert [k["draft_id"] for k in kept] == ["d1", "d2", "d3"]

    again, skipped = pending(QUESTIONS, "b", KeptDrafts(path, add_draft))
    assert again == []
    assert len(skipped) == 3


# ------------------------------------------------------------------ which answers become drafts


def test_only_a_finished_deep_answer_becomes_a_draft() -> None:
    questions = [
        ThemeQuestion(id=f"t{n}", question=f"Invented theme {n}?", language="en") for n in range(6)
    ]
    answers = {
        "t0": answered("answered"),
        "t1": answered("partial"),
        "t2": answered("declined"),
        "t3": answered("answered", deep=False),
        "t4": answered("approved", approved=True),
        "t5": answered(None, failed=True),
    }
    store = FakeStore()
    todo = [(q, draft_key(q, "b")) for q in questions]
    results = asyncio.run(run_drafts(todo, answer=by_id(answers), store=store))
    assert [(r.id, r.outcome) for r in results] == [
        ("t0", "stored"),
        ("t1", "stored"),
        ("t2", "declined"),
        ("t3", "not_deep"),
        ("t4", "approved"),
        ("t5", "failed"),
    ]
    assert [question_id for question_id, _ in store.added] == ["t0", "t1"]
    assert results[0].draft_id == "draft-t0"
    assert summary(results) == [
        "Theme drafts: approved 1, declined 1, failed 1, not_deep 1, stored 2 of 6.",
        "Not stored, failed: t5",
        "Not stored, declined: t2",
        "Not stored, not_deep: t3",
        "Not stored, approved: t4",
    ]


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
    monkeypatch.setattr(themes_run, "get_settings", lambda: SimpleNamespace(work_dir=tmp_path))
    monkeypatch.setattr(themes_run, "answer_basis", lambda scope, root=None: f"basis-{scope}")

    async def no_answers(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no question may be answered here")

    monkeypatch.setattr(cli, "_draft_themes", no_answers)
    return write_rows(tmp_path / "themes.jsonl", ROWS)


def test_max_usd_0_prints_the_estimate_and_answers_nothing(command: Path) -> None:
    result = CliRunner().invoke(cli.app, ["themes", "--questions", str(command), "--max-usd", "0"])
    assert result.exit_code == 0, result.output
    assert "Theme questions: 3, 0 drafted already, 3 to answer." in result.output
    assert "Items: 3 deep answers. Tokens: about 120,000 in all." in result.output
    assert f"Cost estimate: ${3 * USD_PER_DEEP_ANSWER:.4f}" in result.output
    assert "estimate only" in result.output


def test_an_estimate_above_max_usd_is_refused(command: Path) -> None:
    result = CliRunner().invoke(
        cli.app, ["themes", "--questions", str(command), "--max-usd", "0.5"]
    )
    assert result.exit_code == 1
    assert "Refused: the estimate is above --max-usd 0.5." in result.output


def test_without_max_usd_and_nobody_to_type_it_refuses(command: Path) -> None:
    result = CliRunner().invoke(cli.app, ["themes", "--questions", str(command)])
    assert result.exit_code == 2
    assert "nobody here can type a yes" in result.output


def test_a_missing_question_file_is_refused(command: Path) -> None:
    result = CliRunner().invoke(
        cli.app, ["themes", "--questions", str(command.with_name("none.jsonl")), "--max-usd", "0"]
    )
    assert result.exit_code == 2
    assert result.output.startswith("Refused:")
