"""Shared by the tests of vedic.evals. Invented text only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vedic.evals import manifest as manifests
from vedic.guard import content

INVENTED_LIBRARY = "invented library: 0 passages, fingerprint none"


@pytest.fixture(autouse=True)
def no_laptop_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """A run's manifest reads the library's passage IDs, the index folder under ../vedic-local,
    Qdrant, and the files under src/vedic as they lie on disk. No unit test may depend on any
    of them: each gets an invented, empty environment and a source folder of its own, which
    no other tab's unsaved work can change between the two parts of a resumed run (session D's
    read of 0919040: a resume test failed once while another tab was editing). A test of the
    manifest itself hands its own in.

    The source folder holds one file on a question's path (`answer/invented.py`) and one off
    it (`guard/other.py`), so a test can change either."""

    async def invented(
        scope: str, qdrant: Any = None
    ) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        return INVENTED_LIBRARY, {}, {}

    source: Path = tmp_path_factory.mktemp("source")
    for name in ("answer/invented.py", "guard/other.py"):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_text("ANSWER = 1\n", encoding="utf-8")
    monkeypatch.setattr(manifests, "environment", invented)
    monkeypatch.setattr(manifests, "SOURCE_DIR", source)
    # The service's content guard as on a machine without the filter's model under
    # ../vedic-local: test_parity starts the service, which would load it (1.1 GB, #168).
    monkeypatch.setattr(content, "_CURRENT", content.AbsentGuard("no model in unit tests"))
