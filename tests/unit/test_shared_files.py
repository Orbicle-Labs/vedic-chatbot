"""Checks on the few files that more than one session depends on."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

import pytest
import typer
import yaml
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
        for undoes in ("uv run alembic *", "uv run poe down", "git merge *"):
            assert f"{shell}({undoes})" in ask
        # only a person finishes a merge that stopped on a conflict: that commit names no session
        assert f"{shell}(git commit --no-edit)" in ask
        for routine in ("uv run poe save *", "uv run poe mine *", "uv run poe status"):
            assert f"{shell}({routine})" in allow
        # phase mode: the lead tab lands the laptop's work, in one exact form only
        for landing in ("uv run poe sync", "uv run poe sync --abort", "gh pr create *"):
            assert f"{shell}({landing})" in allow
        assert f"{shell}(gh pr merge * --merge --match-head-commit *)" in allow
        assert f"{shell}(gh pr merge *)" not in allow
        for never in ("gh pr merge * --squash*", "gh pr merge * --delete-branch*"):
            assert f"{shell}({never})" in deny
        # A tab in Auto mode stands still at a prompt. What a phase needs must not ask.
        for unattended in ("uv run poe up", "uv run poe migrate", "uv run poe sql"):
            assert f"{shell}({unattended})" in allow
        # No wildcard approves a vedic subcommand that nobody has written yet.
        for rule in allow:
            if rule.startswith(f"{shell}(uv run vedic "):
                assert rule in {
                    f"{shell}(uv run vedic doctor)",
                    f"{shell}(uv run vedic version)",
                    f"{shell}(uv run vedic ops spend)",
                    f"{shell}(uv run vedic ops spend *)",
                }
        # A merge that stopped on a conflict names no session, so a tab never finishes one.
        for merge in ('git commit -m "Merge*', "git commit -m 'Merge*", "git commit -m Merge*"):
            assert f"{shell}({merge})" in deny
    assert not (deny & allow) and not (ask & allow) and not (deny & ask)
    # A tab must not write rules or permissions for every tab, or switch the hooks off.
    for personal in (
        "Edit(/.claude/settings.local.json)",
        "Edit(/CLAUDE.local.md)",
        "Edit(~/.claude/settings.json)",
    ):
        assert personal in deny
    assert "Edit(//**/vedic-secrets/**)" in deny
    assert settings["isolatePeerMachines"] is True
    assert rules["additionalDirectories"] == ["../vedic-local"]
    assert "disableAllHooks" not in settings
    # Claude Code reads this key from a developer's own settings only. In a project file it
    # switches the feature off, which is the opposite of what a phase needs.
    assert "autoContinueAtUsageLimit" not in settings


def test_a_paid_command_always_meets_the_budget_gate() -> None:
    """The three paid groups are on no list. A hook asks the phase budget instead."""
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    rules = settings["permissions"]
    deny, ask, allow = set(rules["deny"]), set(rules["ask"]), set(rules["allow"])
    for rule in allow | ask:
        for paid in ("gen", "embed", "eval"):
            assert f"vedic {paid}" not in rule

    hooks = {group["matcher"]: group["hooks"] for group in settings["hooks"]["PreToolUse"]}
    for shell in ("Bash", "PowerShell"):
        (gate,) = hooks[shell]  # one hook for each shell
        # every spelling that names vedic reaches the gate, and the gate refuses all but one
        assert gate["if"] == f"{shell}(*vedic*)"
        assert gate["type"] == "command"
        assert "scripts/budget.py" in gate["command"] and gate["command"].endswith(" gate")
        assert gate["onFailure"] == "block"  # a gate that cannot run stops the command

        # Opening a budget is the lead's yes for money: Claude Code asks a person for it.
        assert f"{shell}(uv run poe budget open *)" in ask
        for harmless in ("budget", "budget show", "budget keep", "budget close"):
            assert f"{shell}(uv run poe {harmless})" in allow
        assert not any("budget open" in rule or "budget *" in rule for rule in allow)
        assert f"{shell}(*budget.py open*)" in deny  # and not by calling the script directly
    # The budget file and the gateway's call log are written by code, never by a tab's tools.
    assert "Edit(//**/vedic-local/work/ops/**)" in deny
    assert (ROOT / "scripts" / "budget.py").is_file()


GUARD_TASKS: dict[str, object] = {
    "lint": [{"cmd": "ruff format --check ."}, {"cmd": "ruff check ."}],
    "types": "mypy",
    "test": "pytest",
    "guard": "python scripts/guard_repo.py",
    "check": ["lint", "types", "test", "guard"],
    "migrate": "alembic upgrade head",
    "sql": "alembic upgrade head --sql",
    "doctor": "vedic doctor",
    "laptop": "python scripts/laptop.py init",
    "status": "python scripts/laptop.py status",
    "mine": "python scripts/laptop.py mine",
    "save": "python scripts/laptop.py save",
    "review": "python scripts/laptop.py review",
    "sync": "python scripts/laptop.py sync",
    "budget": "python scripts/budget.py",
    "bus": "python scripts/bus.py",
    "up": (
        "docker compose --env-file ../vedic-secrets/.env -f infra/docker-compose.yml up -d --wait"
    ),
}


def test_the_allowed_poe_commands_run_what_their_names_say() -> None:
    """The settings allow these commands by name, so what each one runs is fixed here.

    pyproject.toml is a shared file. This test is a guard file: only the lead's tab changes it.
    """
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tasks = project["tool"]["poe"]["tasks"]
    for name, expected in GUARD_TASKS.items():
        assert tasks[name] == expected, f"poe {name} runs something else now"


def test_the_checks_keep_their_strength() -> None:
    tools = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]
    assert tools["mypy"]["strict"] is True
    assert tools["mypy"]["files"] == ["src", "scripts"]
    assert tools["ruff"]["lint"]["select"] == ["E", "F", "I", "UP", "B", "SIM", "RUF"]
    assert tools["ruff"]["lint"]["ignore"] == ["RUF001", "RUF002", "RUF003"]
    assert tools["ruff"]["extend-exclude"] == ["legacy", "web"]
    options = tools["pytest"]["ini_options"]
    assert options["testpaths"] == ["tests"]
    assert options["addopts"] == "-q --import-mode=importlib -m 'not data and not paid'"
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv run poe check" in workflow


ROLE_MODELS = {
    "understand": "haiku",
    "select": "haiku",
    "write_normal": "sonnet",
    "support_check": "haiku",
    "plan_deep": "sonnet",
    "write_deep": "sonnet",
    "check_deep": "opus",
    "approved_match": "haiku",
    "sets": "haiku",
    "cards": "sonnet",
    "topic_list": "opus",
    "theme_drafts": "opus",
    "translations": "haiku",
    "judge": "opus",
    # D-78, 6 Dec 2026, the lead's own word in the lead's tab: a model may write the summary that
    # stands on top of an answer, "the good Claude model or the good Gemini model". Sonnet,
    # because Opus cannot turn thinking off and would add seconds to every answer
    "summarize": "sonnet",
}


def test_the_spend_cap_and_the_model_of_each_role_are_what_the_lead_set() -> None:
    """config/app.yaml and config/models.yaml are session D's. Raising the cap is the lead's."""
    app = yaml.safe_load((ROOT / "config" / "app.yaml").read_text(encoding="utf-8"))
    # 150 on the lead's own word, 5 Dec 2026: to raise it, in the lead's tab; the figure, typed in
    # tab D (D-75). It was 100 from 1 Dec 2026, on the lead's own word in the lead's tab (40 before)
    # No cap for a visitor's question from 10 Dec 2026 (D-83), for the delivery to the society:
    # the lead's own word in the lead's tab on 9 Dec ("remove the money cap"), and the sentence
    # typed in tab D on 10 Dec. The 150 stays for the team's own jobs, tests and command lines.
    assert app["spend"] == {
        "daily_cap_usd": 150,
        "visitor_daily_cap_usd": None,
        "approval_needed_above_usd": 1,
    }
    models = yaml.safe_load((ROOT / "config" / "models.yaml").read_text(encoding="utf-8"))
    for role, model in ROLE_MODELS.items():
        assert models["roles"][role]["model"] == model, f"the role {role} moved to another model"
    unheld = sorted(set(models["roles"]) - set(ROLE_MODELS))
    assert not unheld, f"new roles with no model held here, ask the lead's tab: {unheld}"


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
