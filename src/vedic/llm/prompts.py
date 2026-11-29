"""Prompt files: ``prompts/<name>/v<N>.md``, with ``schema.json`` beside structured ones.

Prompts are provider-neutral text. A version used in a recorded evaluation run is never
edited; the next version is added instead. The id ``<name>/v<N>`` is logged with each call.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from vedic.core.config import PROMPTS_DIR

_VERSION = re.compile(r"^v(\d+)\.md$")


@dataclass(frozen=True, slots=True)
class Prompt:
    name: str
    version: int
    text: str
    schema: dict[str, Any] | None

    @property
    def id(self) -> str:
        return f"{self.name}/v{self.version}"


def latest_version(name: str, prompts_dir: Path = PROMPTS_DIR) -> int:
    folder = prompts_dir / name
    versions = [
        int(match.group(1)) for path in folder.glob("v*.md") if (match := _VERSION.match(path.name))
    ]
    if not versions:
        raise FileNotFoundError(f"no prompt versions in {folder}")
    return max(versions)


@lru_cache(maxsize=64)
def load_prompt(name: str, version: int | None = None, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    """Load one prompt. Without a version, the newest one."""
    number = version if version is not None else latest_version(name, prompts_dir)
    folder = prompts_dir / name
    text = (folder / f"v{number}.md").read_text(encoding="utf-8").strip()
    schema_path = folder / "schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8")) if schema_path.exists() else None
    return Prompt(name=name, version=number, text=text, schema=schema)
