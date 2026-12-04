"""Recorded mode, so tests never pay.

VEDIC_LLM_MODE picks the mode:
- live    call the provider (the default)
- record  call the provider and save the reply under a hash of the request. A request already
          recorded is replayed, not asked again: the same request asked twice only adds the
          model's own drift (C on f9ce687: a gate recording moved outcomes no prompt changed).
          To record a request afresh, remove its recording first. Batch jobs ask every request.
- replay  return the saved reply. A missing recording is an error, never a paid call

Recordings of real library calls hold library text, so they live in ../vedic-local/work/recordings.
Only recordings made from invented text may go into tests/fixtures.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from vedic.core.config import get_settings
from vedic.core.ids import content_hash
from vedic.llm.errors import GatewayError, RecordingMissing

MODE_ENV = "VEDIC_LLM_MODE"
RECORDINGS_ENV = "VEDIC_LLM_RECORDINGS"

Mode = Literal["live", "record", "replay"]
_MODES: tuple[Mode, ...] = ("live", "record", "replay")


def current_mode() -> Mode:
    value = os.environ.get(MODE_ENV, "").strip().lower() or "live"
    if value not in _MODES:
        raise GatewayError(f"{MODE_ENV} must be one of {', '.join(_MODES)}, not {value!r}")
    return value


def recordings_dir() -> Path:
    override = os.environ.get(RECORDINGS_ENV)
    return Path(override) if override else get_settings().work_dir / "recordings"


def request_key(request: Mapping[str, Any]) -> str:
    """The same request always gets the same key: provider, model, settings, prompt and input."""
    canonical = json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return content_hash(canonical, length=32)


def replays(mode: Mode, key: str, directory: Path | None = None) -> bool:
    """Whether a direct call answers from its recording: always in replay mode, and in record
    mode when the request is recorded already."""
    if mode == "replay":
        return True
    return mode == "record" and ((directory or recordings_dir()) / f"{key}.json").is_file()


def load(key: str, directory: Path | None = None) -> dict[str, Any]:
    path = (directory or recordings_dir()) / f"{key}.json"
    if not path.is_file():
        raise RecordingMissing(
            f"no recording {key} in replay mode. Register a canned reply with "
            "vedic.llm.testing, or record one with VEDIC_LLM_MODE=record"
        )
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise GatewayError(f"recording {key} is not a JSON object")
    return loaded


def save(key: str, response: Mapping[str, Any], directory: Path | None = None) -> Path:
    target = directory or recordings_dir()
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{key}.json"
    text = json.dumps(dict(response), ensure_ascii=False, indent=2, sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")  # may become a fixture in Git
    return path
