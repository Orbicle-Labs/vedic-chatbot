from __future__ import annotations

import json
from pathlib import Path

import pytest

from vedic.llm.calllog import JsonlCallLog
from vedic.llm.prompts import latest_version, load_prompt
from vedic.llm.types import CallRecord, Usage


def test_the_newest_prompt_version_is_loaded_with_its_schema(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    folder.mkdir()
    (folder / "v1.md").write_text("old\n", encoding="utf-8")
    (folder / "v2.md").write_text("new\n", encoding="utf-8")
    (folder / "schema.json").write_text(json.dumps({"type": "object"}), encoding="utf-8")
    assert latest_version("plan", tmp_path) == 2
    prompt = load_prompt("plan", prompts_dir=tmp_path)
    assert (prompt.id, prompt.text, prompt.schema) == ("plan/v2", "new", {"type": "object"})
    assert load_prompt("plan", 1, tmp_path).text == "old"


def test_a_prompt_with_no_versions_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(FileNotFoundError):
        latest_version("empty", tmp_path)


async def test_the_file_log_sums_todays_spend(tmp_path: Path) -> None:
    log = JsonlCallLog(tmp_path / "logs" / "calls.jsonl")
    assert await log.spent_today_usd() == 0
    for cost in (0.25, 0.5):
        await log.record(CallRecord("write", "p", "m", "m-1", "ok", Usage(), cost, latency_ms=3))
    assert await log.spent_today_usd() == pytest.approx(0.75)
    row = json.loads(
        (tmp_path / "logs" / "calls.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert "text" not in row and row["role"] == "write"
