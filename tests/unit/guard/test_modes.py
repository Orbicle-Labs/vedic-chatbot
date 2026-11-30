"""Operating modes (task D2.4): the stored mode, the safe side, and the daily cap."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.core.config import load_config
from vedic.guard import modes


def test_the_modes_are_those_of_config_app_yaml() -> None:
    assert list(modes.MODES) == load_config("app")["modes"]


def test_no_file_means_normal_and_a_set_mode_is_read_back(tmp_path: Path) -> None:
    path = tmp_path / "flags.json"
    assert modes.stored_mode(path) == "normal"
    modes.set_mode("passages_only", path)
    assert modes.stored_mode(path) == "passages_only"
    assert json.loads(path.read_text(encoding="utf-8"))["mode"] == "passages_only"
    with pytest.raises(ValueError, match="normal, approved_only, passages_only, off"):
        modes.set_mode("everything", path)


def test_an_unreadable_file_or_an_unknown_mode_is_the_safe_side(tmp_path: Path) -> None:
    path = tmp_path / "flags.json"
    path.write_text("{not json", encoding="utf-8")
    assert modes.stored_mode(path) == "approved_only"
    path.write_text('{"mode": "turbo"}', encoding="utf-8")
    assert modes.stored_mode(path) == "approved_only"


def test_the_daily_cap_turns_normal_into_approved_only_and_nothing_else() -> None:
    assert modes.effective_mode("normal", 39.9, 40.0) == "normal"
    assert modes.effective_mode("normal", 40.0, 40.0) == "approved_only"
    assert modes.effective_mode("off", 50.0, 40.0) == "off"
    assert modes.effective_mode("passages_only", 50.0, 40.0) == "passages_only"


def test_the_reader_reads_at_most_every_few_seconds() -> None:
    reads: list[str] = []
    now = [0.0]

    def stored() -> modes.Mode:
        reads.append("x")
        return "normal"

    reader = modes.ModeReader(
        stored=stored, spent=lambda: 0.0, cap=lambda: 40.0, clock=lambda: now[0]
    )
    assert [reader(), reader(), reader()] == ["normal"] * 3
    assert len(reads) == 1
    now[0] += modes.CACHE_S
    reader()
    assert len(reads) == 2


def test_vedic_ops_mode_sets_and_shows_the_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.ops.cli import app

    path = tmp_path / "flags.json"
    held: dict[str, str] = {}  # stands in for ops.flags
    monkeypatch.setattr(modes, "flags_path", lambda: path)
    monkeypatch.setattr(modes, "db_set_mode", lambda mode, engine=None: held.update(mode=mode))
    monkeypatch.setattr(modes, "db_mode", lambda engine=None: held.get("mode", "normal"))
    monkeypatch.setattr(modes, "_spent_today", lambda: 0.0)
    result = CliRunner().invoke(app, ["mode", "--set", "off"])
    assert result.exit_code == 0, result.output
    assert "Stored mode: off" in result.output and "ops.flags" in result.output
    assert held == {"mode": "off"} and modes.file_mode(path) == "off"  # the mirror too
    refused = CliRunner().invoke(app, ["mode", "--set", "turbo"])
    assert refused.exit_code == 2 and "Refused" in refused.output


def test_the_guard_s_modes_equal_the_pipeline_s() -> None:
    from typing import get_args

    from vedic.answer import pipeline

    assert get_args(modes.Mode) == get_args(pipeline.Mode)


def test_the_reader_tells_a_capped_mode_from_one_a_person_set() -> None:
    capped = modes.ModeReader(stored=lambda: "normal", spent=lambda: 41.0, cap=lambda: 40.0)
    assert capped() == "approved_only" and capped.capped is True
    chosen = modes.ModeReader(stored=lambda: "approved_only", spent=lambda: 0.0, cap=lambda: 40.0)
    assert chosen() == "approved_only" and chosen.capped is False


def test_with_the_database_down_the_mirror_answers_else_the_safe_side(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(engine: object = None) -> str:
        raise OSError("the invented database is down")

    mirror = tmp_path / "flags.json"
    monkeypatch.setattr(modes, "flags_path", lambda: mirror)
    monkeypatch.setattr(modes, "db_mode", down)
    assert modes.stored_mode() == modes.SAFE  # no mirror: approved_only, which costs nothing
    modes.write_file_mode("off", mirror)
    assert modes.stored_mode() == "off"  # the last mode set still holds
    monkeypatch.setattr(modes, "db_mode", lambda engine=None: "passages_only")
    assert modes.stored_mode() == "passages_only"  # the database, when it answers
    assert modes._known("turbo") == modes.SAFE
