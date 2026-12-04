"""Shared by the tests of vedic.api. Invented text only."""

from __future__ import annotations

import pytest

from vedic.guard import content


@pytest.fixture(autouse=True)
def no_filter_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service's content guard, pinned to the absent guard, as on a machine without the
    injection filter's files. config/app.yaml sets a threshold since the lead's word of 5 Dec
    (#168), and on a laptop that holds the model under ../vedic-local the guard would load it
    (1.1 GB) and score every test's question with it. A test that wants a filter wires a fake
    of its own (test_ask's `filtering`, test_ready's loaded filter)."""
    monkeypatch.setattr(content, "_CURRENT", content.AbsentGuard("no model in unit tests"))
