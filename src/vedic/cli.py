"""The ``vedic`` command line.

uv run vedic doctor            check this machine; prints no secret
uv run vedic infra up|down     start or stop the local database
uv run vedic lib build|check   load the Excel export; print its counts
uv run vedic llm roles|ping    show which model does which job; one tiny call per role
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Annotated

import psycopg
import typer

from vedic import __version__
from vedic.answer.cli import ask
from vedic.core.config import REPO_ROOT, Settings, env_file_path, get_settings
from vedic.evals.cli import app as eval_app
from vedic.library.cli import app as lib_app
from vedic.llm.cli import app as llm_app
from vedic.search.cli import embed_app, index_app

app = typer.Typer(no_args_is_help=True, add_completion=False)
app.add_typer(lib_app, name="lib", help="Build the library from the Excel export.")
app.add_typer(index_app, name="index", help="Keyword indexes and lookups. No cost.")
app.add_typer(embed_app, name="embed", help="Vectors for search. Paid; asks first.")
app.add_typer(llm_app, name="llm", help="The model gateway: roles, models, a test call.")
app.add_typer(eval_app, name="eval", help="Evaluation runs. Paid steps ask first.")
app.command(name="ask")(ask)

infra = typer.Typer(no_args_is_help=True, add_completion=False)
app.add_typer(infra, name="infra", help="Local services (Postgres with pgvector).")

EXPECTED_EXCEL_FILES = 155
COMPOSE_FILE = REPO_ROOT / "infra" / "docker-compose.yml"

Check = tuple[str, str, str]  # status, name, detail


@app.callback()
def main() -> None:
    """Vedic chatbot command line."""


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


# ---------------------------------------------------------------- infra


def _compose(*args: str) -> int:
    env_file = env_file_path()
    if not env_file.exists():
        typer.echo(f"No env file at {env_file}. Copy .env.example there and fill it in.")
        return 1
    command = ["docker", "compose", "--env-file", str(env_file), "-f", str(COMPOSE_FILE), *args]
    return subprocess.run(command, check=False).returncode


@infra.command()
def up() -> None:
    """Start local Postgres and wait until it is healthy."""
    raise typer.Exit(_compose("up", "-d", "--wait"))


@infra.command()
def down() -> None:
    """Stop local Postgres. The data stays in its Docker volume."""
    raise typer.Exit(_compose("down"))


# ---------------------------------------------------------------- doctor


def _check_python() -> Check:
    found = ".".join(str(part) for part in sys.version_info[:3])
    return ("PASS" if sys.version_info[:2] == (3, 13) else "FAIL", "Python 3.13", found)


def _check_keys(settings: Settings) -> list[Check]:
    path = env_file_path()
    checks: list[Check] = [
        ("PASS", "Keys file", "found") if path.exists() else ("FAIL", "Keys file", f"not at {path}")
    ]
    for name, value in (
        ("VEDIC_ANTHROPIC_API_KEY", settings.anthropic_api_key),
        ("VEDIC_GEMINI_API_KEY", settings.gemini_api_key),
        ("VEDIC_PG_PASSWORD", settings.pg_password),
    ):
        present = bool(value and value.get_secret_value())
        checks.append(("PASS" if present else "FAIL", name, "set" if present else "empty"))
    if os.environ.get("ANTHROPIC_API_KEY"):
        detail = "is set in this shell. Remove it: the app reads VEDIC_ANTHROPIC_API_KEY only"
        checks.append(("WARN", "ANTHROPIC_API_KEY", detail))
    return checks


def _check_data(settings: Settings) -> list[Check]:
    if not settings.local_dir.exists():
        return [("FAIL", "Local folder", f"not found at {settings.local_dir}. Set VEDIC_HOME")]
    count = len(list(settings.data_dir.rglob("*.xlsx"))) if settings.data_dir.exists() else 0
    status = "PASS" if count == EXPECTED_EXCEL_FILES else "WARN"
    return [
        ("PASS", "Local folder", str(settings.local_dir)),
        (status, "Excel export", f"{count} files (expected {EXPECTED_EXCEL_FILES})"),
    ]


def _check_postgres(settings: Settings) -> list[Check]:
    if not settings.pg_password:
        return [("FAIL", "Postgres", "VEDIC_PG_PASSWORD is empty")]
    try:
        with psycopg.connect(
            host=settings.pg_host,
            port=settings.pg_port,
            user=settings.pg_user,
            password=settings.pg_password.get_secret_value(),
            dbname=settings.pg_db,
            connect_timeout=3,
        ) as connection:
            version = connection.execute("SHOW server_version").fetchone()
            vector = connection.execute(
                "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'"
            ).fetchone()
            table = connection.execute("SELECT to_regclass('public.alembic_version')").fetchone()
            head = None
            if table and table[0]:
                head = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except psycopg.Error as error:
        detail = f"cannot connect ({type(error).__name__}). Try: uv run poe up"
        return [("FAIL", "Postgres", detail)]
    return [
        ("PASS", "Postgres", f"server {version[0] if version else 'unknown'}"),
        ("PASS" if vector else "FAIL", "pgvector", "available" if vector else "missing"),
        (
            "PASS" if head else "WARN",
            "Migrations",
            f"at {head[0]}" if head else "none applied. Run: uv run poe migrate",
        ),
    ]


@app.command()
def doctor(
    strict: Annotated[bool, typer.Option(help="Treat warnings as failures.")] = False,
) -> None:
    """Check this machine. Prints no secret."""
    settings = get_settings()
    checks: list[Check] = [_check_python()]
    checks += _check_keys(settings)
    checks += _check_data(settings)
    checks += _check_postgres(settings)
    for status, name, detail in checks:
        typer.echo(f"{status:<5} {name}: {detail}")
    failed = sum(1 for check in checks if check[0] == "FAIL")
    warned = sum(1 for check in checks if check[0] == "WARN")
    typer.echo(f"\n{len(checks) - failed - warned} passed, {warned} warnings, {failed} failed")
    if failed or (strict and warned):
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
