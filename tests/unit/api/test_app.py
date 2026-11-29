from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from vedic import __version__
from vedic.api.app import State, app
from vedic.cli import app as cli
from vedic.core.config import app_config, get_settings
from vedic.ops.asklog import hash_ip


@pytest.fixture
def client() -> Any:
    """The app without its startup: no database, no pipeline loaded."""
    app.state.vedic = State(
        settings=get_settings(),
        config=app_config(),
        engine=None,  # type: ignore[arg-type]
        mode=None,  # type: ignore[arg-type]
        services=None,
        load_error="not loaded in tests",
    )
    return TestClient(app)


def test_health(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_ask_streams_a_polite_busy_reply_when_the_pipeline_is_not_loaded(
    client: TestClient,
) -> None:
    response = client.post("/v1/ask", json={"question": "What is dharma?"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.startswith("event: done\ndata: ")
    assert '"decision":"blocked"' in response.text


def test_ask_rejects_empty_and_oversized_questions(client: TestClient) -> None:
    assert client.post("/v1/ask", json={"question": ""}).status_code == 422
    assert client.post("/v1/ask", json={"question": "x" * 5000}).status_code == 422


def test_review_is_hidden_without_an_admin_token(client: TestClient) -> None:
    assert client.get("/v1/review/recent").status_code == 404


def test_the_chat_page_is_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200 and "/v1/ask" not in response.text
    assert client.get("/app.js").status_code == 200


def test_ip_hashes_change_with_the_salt_and_hide_the_address() -> None:
    first = hash_ip("203.0.113.9", "a")
    assert first and "203" not in first and first != hash_ip("203.0.113.9", "b")
    assert hash_ip(None) is None


def test_cli_version_and_groups() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0 and __version__ in result.output
    help_text = runner.invoke(cli, ["--help"]).output
    for group in ("doctor", "infra", "lib", "index", "embed", "ask", "eval", "llm"):
        assert group in help_text


def test_llm_roles_prints_models_without_calling_them() -> None:
    result = CliRunner().invoke(cli, ["llm", "roles"])
    assert result.exit_code == 0
    assert "write" in result.output and "embed" in result.output
