"""Checks on the few files that more than one session depends on."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

import pytest
import typer
from alembic.config import Config
from alembic.script import ScriptDirectory
from typer.testing import CliRunner

from vedic import cli

ROOT = Path(__file__).resolve().parents[2]


def test_migrations_have_exactly_one_head() -> None:
    """Two sessions that add a migration at the same time leave two heads. CI stops that here."""
    alembic = Config(str(ROOT / "alembic.ini"))
    alembic.set_main_option("script_location", str(ROOT / "migrations"))
    heads = ScriptDirectory.from_config(alembic).get_heads()
    assert len(heads) == 1, f"migrations have {len(heads)} heads: {heads}. Merge them into one."


def test_command_groups_that_are_not_built_yet_are_skipped() -> None:
    assert cli.GROUP_PROBLEMS == []
    result = CliRunner().invoke(cli.app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.output


def test_a_command_group_appears_when_its_module_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "invented_group_cli.py").write_text(
        "import typer\n\napp = typer.Typer()\n\n\n@app.command()\ndef hello() -> None:\n"
        "    typer.echo('hello from the group')\n\n\n@app.command()\ndef other() -> None:\n"
        "    typer.echo('other')\n",
        encoding="utf-8",
    )
    (tmp_path / "invented_broken_cli.py").write_text("raise RuntimeError('boom')\n", "utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "invented_group_cli", raising=False)

    target = typer.Typer()
    problems = cli.load_groups(
        target,
        (
            ("demo", "invented_group_cli", "An invented group."),
            ("broken", "invented_broken_cli", "A group that fails to load."),
            ("later", "invented_missing_cli", "A group nobody has written yet."),
        ),
    )

    assert [problem[1] for problem in problems] == ["Command group broken"]
    result = CliRunner().invoke(target, ["demo", "hello"])
    assert result.exit_code == 0
    assert "hello from the group" in result.output


def test_shared_claude_code_settings_keep_their_guards() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    rules = settings["permissions"]
    deny, ask, allow = set(rules["deny"]), set(rules["ask"]), set(rules["allow"])

    assert "Read(//**/vedic-secrets/**)" in deny
    assert "EnterWorktree" in deny  # one folder per laptop: no session moves into a worktree
    for shell in ("Bash", "PowerShell"):
        assert f"{shell}(*vedic-secrets*)" in deny
        assert f"{shell}(git push * main)" in deny
        assert f"{shell}(git worktree add*)" in deny
        # two sessions share one folder: nothing may sweep up or throw away the other's work
        for sweeping in ("git add -A*", "git add .", "git commit -a*", "git commit --amend*"):
            assert f"{shell}({sweeping})" in deny
        for sweeping in ("uv run ruff format .", "uv run ruff check --fix ."):
            assert f"{shell}({sweeping})" in deny
        for destructive in ("git stash*", "git clean*", "git rebase*", "git reset --hard*"):
            assert f"{shell}({destructive})" in deny
        for needs_a_yes in ("uv run poe fmt", "uv sync", "uv add *", "git switch *", "ssh *"):
            assert f"{shell}({needs_a_yes})" in ask
        for undoes in ("uv run alembic downgrade *", "uv run poe down", "git merge *"):
            assert f"{shell}({undoes})" in ask
        for routine in ("uv run poe save *", "uv run poe mine *", "uv run poe status"):
            assert f"{shell}({routine})" in allow
        # phase mode: the lead tab lands the laptop's work, in one exact form only
        for landing in ("uv run poe sync", "uv run poe sync --abort", "gh pr create *"):
            assert f"{shell}({landing})" in allow
        assert f"{shell}(gh pr merge * --merge --match-head-commit *)" in allow
        assert f"{shell}(gh pr merge *)" not in allow
        for never in ("gh pr merge * --squash*", "gh pr merge * --delete-branch*"):
            assert f"{shell}({never})" in deny
        # A paid run needs the lead's yes: a click in manual mode, or the budget in the phase
        # prompt. So the three paid groups are never on the allow list. They are not on the ask
        # list either, because a prompt would freeze a tab that runs inside the budget.
        for paid in ("gen", "embed", "eval"):
            for rule in allow | ask:
                assert f"vedic {paid}" not in rule
        # A tab in Auto mode stands still at a prompt. What a phase needs must not ask.
        for unattended in ("uv run poe up", "git commit --no-edit", "uv run poe migrate"):
            assert f"{shell}({unattended})" in allow
        assert f"{shell}(uv run alembic upgrade head --sql)" in allow
        assert f"{shell}(uv run alembic *)" not in ask  # it would win over the allow rule above
    assert not (deny & allow) and not (ask & allow) and not (deny & ask)
    assert settings["isolatePeerMachines"] is True
    assert rules["additionalDirectories"] == ["../vedic-local"]


def test_the_three_git_hooks_call_the_laptop_script() -> None:
    for name in ("pre-commit", "commit-msg", "pre-push"):
        raw = (ROOT / ".githooks" / name).read_bytes()
        assert raw.startswith(b"#!/bin/sh\n")
        assert b"\r" not in raw  # Git for Windows runs hooks with sh, which needs plain line ends
        assert f'scripts/laptop.py hook {name} "$@"'.encode() in raw


def test_every_poe_command_named_in_the_documents_exists() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tasks = set(project["tool"]["poe"]["tasks"])
    documents = [ROOT / "CLAUDE.md", ROOT / "SETUP.md", ROOT / "README.md"]
    documents += sorted((ROOT / "docs").rglob("*.md")) + sorted((ROOT / ".claude").rglob("*.md"))
    named: set[str] = set()
    for document in documents:
        named.update(re.findall(r"uv run poe ([a-z]+)", document.read_text(encoding="utf-8")))
    assert named, "the documents should name poe commands"
    assert named <= tasks, f"documents name commands that do not exist: {sorted(named - tasks)}"
    for everyday in ("status", "mine", "save", "review", "sync", "laptop", "check"):
        assert everyday in named
