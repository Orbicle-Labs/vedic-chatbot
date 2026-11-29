"""Command line.

uv run vedic doctor      check this machine and this folder
uv run vedic version

Each session owns its command groups in its own package and never edits this file. A group
appears here as soon as its module exists, so two sessions never meet in this file.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import httpx
import psycopg
import typer

from vedic import __version__
from vedic.core.config import REPO_ROOT, Settings, env_file_path, get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False)

EXPECTED_EXCEL_FILES = 155
LAPTOPS = ("data", "answer", "extra")  # a laptop works on the branch that carries its name

Check = tuple[str, str, str]  # status, name, detail

# name, module, help. The module must expose `app`, a typer.Typer.
# Bulk and paid jobs live only under gen, embed and eval. Every command in those three takes
# --max-usd and meets the budget gate first. CLAUDE.md rule 4 has the contract.
COMMAND_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("lib", "vedic.library.cli", "Session A. Ingest, passages and library builds."),
    ("gen", "vedic.knowledge.cli", "Session A. Sets, cards and topics. Paid."),
    ("embed", "vedic.search.embed_cli", "Session B. Embeddings. Paid."),
    ("index", "vedic.search.index_cli", "Session B. Qdrant and keyword indexes."),
    ("answer", "vedic.answer.cli", "Session C. Ask one question from the terminal."),
    ("eval", "vedic.evals.cli", "Session D. Test runs. Paid."),
    ("ops", "vedic.ops.cli", "Session D. Modes, spend and review tools."),
)


def load_groups(
    target: typer.Typer, groups: tuple[tuple[str, str, str], ...] = COMMAND_GROUPS
) -> list[Check]:
    """Add every command group whose module exists. Report the ones that fail to load."""
    problems: list[Check] = []
    for name, module_name, help_text in groups:
        try:
            if importlib.util.find_spec(module_name) is None:
                continue
            module = importlib.import_module(module_name)
            target.add_typer(module.app, name=name, help=help_text)
        except Exception as error:  # one broken group must not take `doctor` down with it
            detail = f"{module_name} did not load ({type(error).__name__}: {error})"
            problems.append(("FAIL", f"Command group {name}", detail))
    return problems


GROUP_PROBLEMS = load_groups(app)


@app.callback()
def main() -> None:
    """Vedic chatbot command line."""


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


def _check_python() -> Check:
    found = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info[:2] == (3, 13)
    return ("PASS" if ok else "FAIL", "Python 3.13", found)


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=10
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return done.stdout.strip()


def check_folder(root: Path = REPO_ROOT) -> list[Check]:
    """Is this laptop named, on its own branch, and are the Git hooks on?"""
    branch = _git(root, "branch", "--show-current")
    if branch is None:
        return [("WARN", "Folder", "not a Git checkout yet")]
    laptop = _git(root, "config", "--get", "vedic.laptop")
    if laptop not in LAPTOPS:
        detail = (
            f"on {branch or 'no branch'}, and this machine has no laptop name. That is right on "
            "the server. On a laptop run: uv run poe laptop data   (or answer)"
        )
        return [("WARN", "Folder", detail)]
    checks: list[Check] = []
    if branch == laptop:
        checks.append(("PASS", "Folder", f"{laptop} laptop, on its branch {branch}"))
    else:
        detail = f"{laptop} laptop, on {branch or 'no branch'}. It should be on the branch {laptop}"
        checks.append(("FAIL", "Folder", detail))
    if _git(root, "config", "--get", "core.hooksPath") == ".githooks":
        checks.append(("PASS", "Git hooks", "on"))
    else:
        checks.append(("WARN", "Git hooks", "off. Run: uv run poe laptop " + laptop))
    return checks


def _check_keys(settings: Settings) -> list[Check]:
    path = env_file_path()
    if not path.exists():
        return [("FAIL", "Keys file", f"not found at {path}")]
    checks: list[Check] = [("PASS", "Keys file", "found")]
    for name, value in (
        ("VEDIC_ANTHROPIC_API_KEY", settings.anthropic_api_key),
        ("VEDIC_GEMINI_API_KEY", settings.gemini_api_key),
        ("VEDIC_PG_PASSWORD", settings.pg_password),
    ):
        present = bool(value and value.get_secret_value())
        checks.append(("PASS" if present else "FAIL", name, "set" if present else "empty"))
    if os.environ.get("ANTHROPIC_API_KEY"):
        checks.append(
            (
                "FAIL",
                "ANTHROPIC_API_KEY",
                "is set in this shell. Remove it, or Claude Code bills coding to the API credit",
            )
        )
    else:
        checks.append(("PASS", "ANTHROPIC_API_KEY", "not set, as required"))
    return checks


def _check_folders(settings: Settings) -> list[Check]:
    checks: list[Check] = []
    if not settings.local_dir.exists():
        return [("FAIL", "Local folder", f"not found at {settings.local_dir}")]
    checks.append(("PASS", "Local folder", str(settings.local_dir)))
    count = len(list(settings.data_dir.rglob("*.xlsx"))) if settings.data_dir.exists() else 0
    if count == EXPECTED_EXCEL_FILES:
        checks.append(("PASS", "Excel export", f"{count} files"))
    else:
        checks.append(
            (
                "WARN",
                "Excel export",
                f"{count} files, expected {EXPECTED_EXCEL_FILES}. Needed for a local library build",
            )
        )
    return checks


def _check_postgres(settings: Settings) -> Check:
    if not settings.pg_password:
        return ("FAIL", "Postgres", "VEDIC_PG_PASSWORD is empty")
    try:
        with psycopg.connect(
            host=settings.pg_host,
            port=settings.pg_port,
            user=settings.pg_user,
            password=settings.pg_password.get_secret_value(),
            dbname=settings.pg_db,
            connect_timeout=3,
        ) as connection:
            row = connection.execute("select current_setting('server_version')").fetchone()
    except psycopg.Error as error:
        return ("FAIL", "Postgres", f"cannot connect ({type(error).__name__}). Try: uv run poe up")
    return ("PASS", "Postgres", f"server {row[0] if row else 'unknown'}")


def _check_qdrant(settings: Settings) -> Check:
    try:
        response = httpx.get(settings.qdrant_url, timeout=3)
        response.raise_for_status()
        found = response.json().get("version", "unknown")
    except (httpx.HTTPError, ValueError) as error:
        return ("FAIL", "Qdrant", f"cannot connect ({type(error).__name__}). Try: uv run poe up")
    return ("PASS", "Qdrant", f"server {found}")


@app.command()
def doctor(
    strict: Annotated[bool, typer.Option(help="Treat warnings as failures.")] = False,
) -> None:
    """Check this machine and this folder. Prints no secret."""
    settings = get_settings()
    checks: list[Check] = [_check_python()]
    checks += check_folder()
    checks += _check_keys(settings)
    checks += _check_folders(settings)
    checks.append(_check_postgres(settings))
    checks.append(_check_qdrant(settings))
    checks += GROUP_PROBLEMS

    for status, name, detail in checks:
        typer.echo(f"{status:<5} {name}: {detail}")

    failed = [check for check in checks if check[0] == "FAIL"]
    warned = [check for check in checks if check[0] == "WARN"]
    typer.echo(
        f"\n{len(checks) - len(failed) - len(warned)} passed, {len(warned)} warnings, "
        f"{len(failed)} failed"
    )
    if failed or (strict and warned):
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
