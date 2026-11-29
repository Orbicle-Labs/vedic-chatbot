"""The root conftest puts every unpaid test into replay mode. This test uses no gateway fixture,
so it proves that the guard holds for tests in every session's folder."""

from __future__ import annotations

import os

from vedic.llm.recording import MODE_ENV, current_mode


def test_an_unpaid_test_runs_the_gateway_in_replay_mode() -> None:
    assert os.environ[MODE_ENV] == "replay"
    assert current_mode() == "replay"
