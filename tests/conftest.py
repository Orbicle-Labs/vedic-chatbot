"""Shared test setup.

Unit tests use invented text only and never touch the network, the database or the library.
Tests marked ``data`` need the built library; tests marked ``paid`` call a model.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture(autouse=True)
def _isolated_settings(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[None]:
    """Unit tests read an empty env file, so none can pick up real keys by accident."""
    from vedic.core import config

    if request.node.get_closest_marker("data") or request.node.get_closest_marker("paid"):
        yield
        return
    empty = tmp_path / "empty.env"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("VEDIC_ENV_FILE", str(empty))
    for name in ("VEDIC_ANTHROPIC_API_KEY", "VEDIC_GEMINI_API_KEY", "VEDIC_OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()
