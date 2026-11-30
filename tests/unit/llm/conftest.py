"""Fixtures for the gateway tests. Invented text only. Nothing here reaches a provider."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.llm import retry
from vedic.llm.testing import GatewayEnv, temp_gateway

TEST_PROMPT = "You are a test prompt. Answer in one short line."


@pytest.fixture
def gateway_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GatewayEnv:
    """A test prompt, recordings and the call log in a temporary folder. Replay mode, and no
    back-off wait between retries."""
    prompts = tmp_path / "prompts"
    (prompts / "test").mkdir(parents=True)
    (prompts / "test" / "v1.md").write_text(TEST_PROMPT, encoding="utf-8")
    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(prompts))
    monkeypatch.setattr(retry, "backoff_s", lambda attempt, failure, patience=None: 0.0)
    return temp_gateway(tmp_path, monkeypatch.setenv)
