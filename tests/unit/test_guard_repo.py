from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

GUARD_PATH = Path(__file__).resolve().parents[2] / "scripts" / "guard_repo.py"


def _guard() -> ModuleType:
    spec = importlib.util.spec_from_file_location("guard_repo", GUARD_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_data_files_are_blocked(tmp_path: Path) -> None:
    guard = _guard()
    path = tmp_path / "export.xlsx"
    path.write_bytes(b"not really a workbook")
    assert guard.check_file(path, "export.xlsx")


def test_keys_are_blocked(tmp_path: Path) -> None:
    guard = _guard()
    path = tmp_path / "notes.md"
    path.write_text("key: sk-ant-" + "a" * 40, encoding="utf-8")
    assert any("secret" in problem for problem in guard.check_file(path, "notes.md"))
    path.write_text("VEDIC_ANTHROPIC_API_KEY=\n", encoding="utf-8")
    assert guard.check_file(path, "notes.md") == []


def test_a_lot_of_indic_text_is_blocked_outside_the_allowed_folders(tmp_path: Path) -> None:
    guard = _guard()
    path = tmp_path / "dump.txt"
    path.write_text("क" * (guard.INDIC_LIMIT + 1), encoding="utf-8")
    assert guard.check_file(path, "src/dump.txt")
    assert guard.check_file(path, "evals/sets/questions.jsonl") == []


def test_ordinary_files_pass(tmp_path: Path) -> None:
    guard = _guard()
    path = tmp_path / "code.py"
    path.write_text("print('नमस्ते')\n", encoding="utf-8")
    assert guard.check_file(path, "src/code.py") == []
