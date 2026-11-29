"""Checks on the repository itself: migrations, documented commands, the stream contract."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]


def test_migrations_have_exactly_one_head() -> None:
    alembic = Config(str(ROOT / "alembic.ini"))
    alembic.set_main_option("script_location", str(ROOT / "migrations"))
    heads = ScriptDirectory.from_config(alembic).get_heads()
    assert len(heads) == 1, f"migrations have {len(heads)} heads: {heads}"


def test_every_poe_command_named_in_the_docs_exists() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tasks = set(project["tool"]["poe"]["tasks"])
    documents = [ROOT / "README.md", ROOT / "CLAUDE.md", *sorted((ROOT / "docs").rglob("*.md"))]
    named: set[str] = set()
    for document in documents:
        named.update(re.findall(r"uv run poe ([a-z]+)", document.read_text(encoding="utf-8")))
    assert named, "the docs should name poe commands"
    assert named <= tasks, f"docs name commands that do not exist: {sorted(named - tasks)}"


def test_only_the_gateway_imports_a_provider_sdk() -> None:
    pattern = re.compile(r"^\s*(?:import|from)\s+(anthropic|google\.genai|google|openai)\b", re.M)
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src" / "vedic").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
        and "llm" not in path.relative_to(ROOT / "src" / "vedic").parts[:1]
    ]
    assert offenders == []


def test_no_model_id_appears_in_python_code() -> None:
    pattern = re.compile(r"claude-(?:sonnet|haiku|opus|fable)-\d|gemini-embedding-\d|gpt-\d")
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
