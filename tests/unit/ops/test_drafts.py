"""Theme drafts (#402): stored once for their source request, refused when the committee could
not approve them, and copied to the server with a free export and import. Invented text only;
no database: the checks here come before any write."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.core.config import REPO_ROOT
from vedic.ops import approved, drafts
from vedic.ops.cli import app

CITED = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [{"passage_id": "p1", "cited_text": "lamp", "start_block": 0, "end_block": 1}],
}
REFERENCE = {"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented Veda 1.1.1"}
SHOWN: dict[str, Any] = {
    "sentences": [{"sentence": CITED, "works": ["w1"], "part": None}],
    "parts": [],
    "references": [REFERENCE],
    "related": [],
    "reference_numbers": {"p1": 1},
    "decision": "answered",
    "language": "en",
    "fixed_text": None,
}
UNCITED = {**SHOWN, "sentences": [{"sentence": {"text": "No source.", "citations": []}}]}
LIBRARY = "full library: 3 passages, fingerprint 0123456789abcdef0123"


class NoDatabase:
    """An engine that fails the test if anything opens it."""

    def begin(self) -> Any:
        raise AssertionError("the database was opened")

    connect = begin


def test_a_draft_holds_its_source_request_and_the_decision_it_was_shown_with() -> None:
    values = approved.draft_values(
        "When is the invented lamp lit?",
        "en",
        SHOWN,
        question_key="k",
        source_request_id="gen-themes-1",
    )
    assert values["status"] == "draft" and values["source"] == "draft"
    assert values["source_request_id"] == "gen-themes-1" and values["decision"] == "answered"
    assert values["vector"] is None  # the server embeds it when the committee approves it


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (UNCITED, "sentence_uncited"),
        ({**SHOWN, "reference_numbers": {}}, "citation_unnumbered"),
        ({**SHOWN, "decision": "approved"}, "decision_not_answered_or_partial"),
        ({**SHOWN, "decision": "declined"}, "decision_not_answered_or_partial"),
    ],
)
def test_a_draft_the_committee_could_not_approve_is_refused_before_any_write(
    answer: dict[str, Any], why: str
) -> None:
    with pytest.raises(approved.ReviewError) as refused:
        approved.add_draft(
            "An invented question?",
            "en",
            answer,
            source_request_id="gen-themes-1",
            engine=NoDatabase(),  # type: ignore[arg-type]
        )
    assert (refused.value.key, refused.value.why) == ("unservable", why)


def _row(source: str, answer: dict[str, Any] = SHOWN) -> dict[str, Any]:
    return {
        "approved_answer_id": f"id-{source}",
        "source_request_id": source,
        "question": "When is the invented lamp lit?",
        "question_key": "when is the invented lamp lit?",
        "language": "en",
        "decision": answer.get("decision"),
        "answer": answer,
        "vector": None,
    }


def _file(tmp_path: Path, rows: list[dict[str, Any]], library: str = LIBRARY) -> Path:
    path = tmp_path / "drafts.jsonl"
    path.write_bytes(("\n".join(drafts.export_lines(rows, library)) + "\n").encode("utf-8"))
    return path


def test_the_file_names_its_library_and_reads_back_as_written(tmp_path: Path) -> None:
    path = _file(tmp_path, [_row("gen-themes-1"), _row("gen-themes-2")])
    head = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert head == {"format": drafts.FORMAT, "library": LIBRARY, "drafts": 2}
    library, rows = drafts.read_file(path)
    assert library == LIBRARY
    assert [r["source_request_id"] for r in rows] == ["gen-themes-1", "gen-themes-2"]
    assert rows[0]["answer"] == SHOWN and "vector" not in rows[0]


@pytest.mark.parametrize(
    "lines",
    [
        [],
        ['{"format": "something-else", "library": "x", "drafts": 0}'],
        [f'{{"format": "{drafts.FORMAT}", "library": "x", "drafts": 2}}', '{"answer": {}}'],
        [f'{{"format": "{drafts.FORMAT}", "library": "x", "drafts": 1}}', '{"answer": {}}'],
        [f'{{"format": "{drafts.FORMAT}", "library": "x", "drafts": 1}}', "not json"],
    ],
)
def test_a_file_that_is_not_whole_is_refused(tmp_path: Path, lines: list[str]) -> None:
    path = tmp_path / "drafts.jsonl"
    path.write_bytes("\n".join(lines).encode("utf-8"))
    with pytest.raises(drafts.DraftFileError):
        drafts.read_file(path)


def test_a_file_from_another_library_is_refused_whole_before_any_write(tmp_path: Path) -> None:
    path = _file(tmp_path, [_row("gen-themes-1")])
    other = "full library: 4 passages, fingerprint ffff"
    with pytest.raises(drafts.DraftFileError, match="another library"):
        drafts.import_drafts(path, library=other, engine=NoDatabase())  # type: ignore[arg-type]


def test_an_import_adds_new_drafts_keeps_those_present_and_names_the_unservable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = {"gen-themes-2"}
    stored: list[dict[str, Any]] = []

    def store(values: dict[str, Any], *, engine: Any = None) -> tuple[str, bool]:
        source = values["source_request_id"]
        if source in held:
            return f"old-{source}", False
        stored.append(values)
        return f"new-{source}", True

    monkeypatch.setattr(approved, "store_draft", store)
    rows = [_row("gen-themes-1"), _row("gen-themes-2"), _row("gen-themes-3", UNCITED)]
    done = drafts.import_drafts(_file(tmp_path, rows), library=LIBRARY)
    assert done == drafts.Imported(
        added=("gen-themes-1",),
        present=("gen-themes-2",),
        unservable=(("gen-themes-3", "sentence_uncited"),),
    )
    [values] = stored
    assert values["question_key"] == "when is the invented lamp lit?"  # kept as exported
    assert values["status"] == "draft" and values["vector"] is None


def test_the_commands_refuse_a_drafts_file_inside_the_repository() -> None:
    inside = REPO_ROOT / "drafts.jsonl"
    runner = CliRunner()
    for args in (["drafts", "export", "--out", str(inside)], ["drafts", "import", str(inside)]):
        result = runner.invoke(app, args)
        assert result.exit_code == 2  # refused as a bad parameter, before the database
    assert not inside.exists()
