"""Prompts are files: prompts/<name>/v<N>.md. The whole file is the fixed part of a call."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from vedic.core.config import REPO_ROOT
from vedic.core.ids import content_hash
from vedic.llm.errors import GatewayError

PROMPTS_ENV = "VEDIC_PROMPTS_DIR"  # tests point this at tests/fixtures/prompts
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


class PromptRef(BaseModel):
    """Which prompt a call uses. The version is always explicit."""

    model_config = ConfigDict(frozen=True)

    name: str
    version: int

    @property
    def label(self) -> str:
        return f"{self.name}/v{self.version}"


class Prompt(BaseModel):
    model_config = ConfigDict(frozen=True)

    ref: PromptRef
    text: str
    sha: str  # a hash of the text, recorded with every call


def prompts_dir() -> Path:
    override = os.environ.get(PROMPTS_ENV)
    return Path(override) if override else REPO_ROOT / "prompts"


def as_ref(prompt: PromptRef | tuple[str, int]) -> PromptRef:
    if isinstance(prompt, PromptRef):
        return prompt
    name, version = prompt
    return PromptRef(name=name, version=version)


def load_prompt(prompt: PromptRef | tuple[str, int], root: Path | None = None) -> Prompt:
    ref = as_ref(prompt)
    if not _NAME.match(ref.name) or ref.version < 1:
        raise GatewayError(f"bad prompt reference {ref.label!r}")
    path = (root or prompts_dir()) / ref.name / f"v{ref.version}.md"
    if not path.is_file():
        raise GatewayError(f"prompt file not found: {ref.label}")
    text = unicodedata.normalize("NFC", path.read_text(encoding="utf-8"))
    if not text.strip():
        raise GatewayError(f"prompt file is empty: {ref.label}")
    return Prompt(ref=ref, text=text, sha=content_hash(text, length=12))
