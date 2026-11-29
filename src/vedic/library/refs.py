"""Mantra references as written in the export: digits joined by ``/``."""

from __future__ import annotations

import re

from vedic.core.ids import REF_PARTS

_SPACES = re.compile(r"\s+")
_TRAILING_NUMBER = re.compile(r"॥\d*॥$")
_REF = re.compile(r"\d+(?:/\d+){0,3}")


def norm_ref(value: str) -> str:
    """The canonical form, such as ``1/2/3``, or ``""`` if the value is not a reference."""
    ref = _TRAILING_NUMBER.sub("", _SPACES.sub("", value))
    if not _REF.fullmatch(ref):
        return ""
    return "/".join(str(int(part)) for part in ref.split("/"))


def vedas_for_shape(ref: str) -> list[str]:
    """The Vedas whose references have this many numbers."""
    if not ref:
        return []
    count = ref.count("/") + 1
    return [veda for veda, allowed in REF_PARTS.items() if count in allowed]
