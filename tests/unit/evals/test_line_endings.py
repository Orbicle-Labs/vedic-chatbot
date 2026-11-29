"""Files that session D's code writes into Git end their lines with "\n" on every system (#86).

On Windows, Python's text mode writes "\r\n", and csv ends rows with "\r\n" everywhere. A file
in Git rewritten that way shows as changed though its content is the same, and a sync refuses.
Each writer is run here and its bytes are read back."""

from __future__ import annotations

from pathlib import Path

from vedic.api import demo
from vedic.evals import exact, human, regression, runner
from vedic.llm import recording


def no_crlf(path: Path) -> bool:
    data = path.read_bytes()
    return b"\r\n" not in data and data.endswith(b"\n")


def test_every_writer_of_a_file_in_git_ends_lines_with_lf(tmp_path: Path) -> None:
    items = exact.reference_items(["rig/1/1/1", "rig/1/1/2", "sama/1"])
    exact.write_items(items, tmp_path / "references.jsonl")
    assert no_crlf(tmp_path / "references.jsonl")

    questions = regression.load_questions(regression.SMOKE_FILE)[:3]
    regression.write_questions(questions, tmp_path / "smoke.jsonl")
    assert no_crlf(tmp_path / "smoke.jsonl")

    demo.write_fixtures(tmp_path / "main.jsonl", tmp_path / "other.jsonl")
    assert no_crlf(tmp_path / "main.jsonl") and no_crlf(tmp_path / "other.jsonl")

    asked = human.HumanQuestion(
        qid="h001",
        question="An invented question?",
        language="en",
        group="specific",
        answerable=True,
        part="open",
    )
    human.write_set([asked, asked.model_copy(update={"qid": "h002"})], tmp_path / "set.jsonl")
    assert no_crlf(tmp_path / "set.jsonl")

    runner.append_history({"run_id": "r1", "n_questions": 1}, tmp_path / "history.csv")
    runner.append_history({"run_id": "r2", "n_questions": 2}, tmp_path / "history.csv")
    assert no_crlf(tmp_path / "history.csv")

    recording.save("k1", {"text": "an invented reply", "lines": "a\nb"}, tmp_path / "rec")
    assert no_crlf(tmp_path / "rec" / "k1.json")
