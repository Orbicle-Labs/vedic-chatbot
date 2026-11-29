"""The family settings of D-56, father and children, read from config/pipeline.yaml.

Session C's writer reads the selected passages and their family within a limit. The settings
live in session B's `config/pipeline.yaml`, agreed with session C on #59:

    family:
      scope: record      # or mantra
      max_chars: 16000

- `record`: the other passages of each selected passage's record.
- `mantra`: also every other commentator on the selected passage's mantra.
- `max_chars`: all the writer reads, in characters. The selected passages come first, each
  whole; then their brothers nearest first, ring by ring, as session C fills them.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal, cast

from vedic.contracts.models import Frozen
from vedic.core.config import load_config

FamilyScope = Literal["record", "mantra"]
SCOPES: tuple[FamilyScope, ...] = ("record", "mantra")


class FamilySettings(Frozen):
    scope: FamilyScope
    max_chars: int


def family_settings(pipeline: Mapping[str, Any] | None = None) -> FamilySettings:
    """The `family` section of config/pipeline.yaml, checked. A wrong value fails loudly."""
    config = dict(pipeline) if pipeline is not None else load_config("pipeline")
    section = config["family"]
    scope = section["scope"]
    if scope not in SCOPES:
        raise ValueError(f"family.scope must be one of {', '.join(SCOPES)}, not {scope!r}")
    max_chars = section["max_chars"]
    if not isinstance(max_chars, int) or max_chars <= 0:
        raise ValueError(f"family.max_chars must be a positive whole number, not {max_chars!r}")
    return FamilySettings(scope=cast(FamilyScope, scope), max_chars=max_chars)
