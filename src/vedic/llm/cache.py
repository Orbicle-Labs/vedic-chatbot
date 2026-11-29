"""A disk cache of model replies, keyed by everything that shapes the reply.

Used by evaluation runs: a rerun pays only for stages whose input, prompt or model changed.
The cache holds model output derived from library text, so it lives in
``vedic-local/work/cache/llm``, never in the repo.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vedic.core.ids import content_hash


class ResponseCache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    @staticmethod
    def key(kind: str, model_id: str, payload: Mapping[str, Any]) -> str:
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        return content_hash(kind, model_id, body, length=32)

    def _path(self, key: str) -> Path:
        return self.folder / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.exists():
            return None
        value: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return value

    def put(self, key: str, value: Mapping[str, Any]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
