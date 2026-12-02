"""Shared by the tests of vedic.evals. Invented text only."""

from __future__ import annotations

from typing import Any

import pytest

from vedic.evals import manifest as manifests

INVENTED_LIBRARY = "invented library: 0 passages, fingerprint none"


@pytest.fixture(autouse=True)
def no_laptop_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run's manifest reads the library's passage IDs, the index folder under ../vedic-local
    and Qdrant. No unit test may: each gets an invented, empty environment instead. A test of
    the manifest itself hands its own in."""

    async def invented(
        scope: str, qdrant: Any = None
    ) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        return INVENTED_LIBRARY, {}, {}

    monkeypatch.setattr(manifests, "environment", invented)
