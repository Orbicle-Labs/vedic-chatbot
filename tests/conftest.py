"""Shared test setup. The scripts folder is importable, so tests can load the Git hook code.
No test pays: the model gateway replays recordings unless a test is marked paid."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from vedic.llm.recording import MODE_ENV

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture(autouse=True)
def _model_gateway_replays(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("paid") is None:
        monkeypatch.setenv(MODE_ENV, "replay")
