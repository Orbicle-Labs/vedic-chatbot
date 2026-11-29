from __future__ import annotations

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from vedic import __version__
from vedic.api.app import app as api
from vedic.cli import app as cli


def test_health() -> None:
    response = TestClient(api).get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_ask_is_not_built_yet() -> None:
    assert TestClient(api).post("/v1/ask").status_code == 501


def test_cli_version_and_groups() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0 and __version__ in result.output
    help_text = runner.invoke(cli, ["--help"]).output
    for group in ("doctor", "infra", "lib", "llm"):
        assert group in help_text


def test_llm_roles_prints_models_without_calling_them() -> None:
    result = CliRunner().invoke(cli, ["llm", "roles"])
    assert result.exit_code == 0
    assert "write" in result.output and "embed" in result.output
