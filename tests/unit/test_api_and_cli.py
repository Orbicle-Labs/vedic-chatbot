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


def test_ask_says_it_is_not_built_yet() -> None:
    assert TestClient(api).post("/v1/ask").status_code == 501


def test_cli_version() -> None:
    result = CliRunner().invoke(cli, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output
