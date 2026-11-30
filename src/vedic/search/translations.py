"""Search-only translations (task B2.6, experiment E7): the `dense_translation` arm.

Session A's A2.7 made a Hindi copy of each English passage, an English copy of each Hindi
passage, and both of each Sanskrit passage, for the mini library (#138). They lie outside Git
in `../vedic-local/work/knowledge/translations/translations.jsonl`, as rows of
`{passage_id, lang, english, hindi, complete}`.

Each copy is embedded like a passage (`doc-v1`, with the original passage's title) and loaded
into its own collection, `translations_<scope>`. A copy's point carries the original passage's
ID, mantra and work, so a hit on a copy is a hit on the original passage. Rule 7 holds: a copy
is never shown and never cited. The pool and the writer only ever see the original passage.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from vedic.core.config import get_settings
from vedic.db import lib_read
from vedic.db.lib_read import Scope
from vedic.search.qdrant import DensePassage, DensePassageArm

COLLECTION = "translations"
COPY_FIELDS = {"english": "en", "hindi": "hi"}  # the row's field, and the copy's language
_POINT_MARK = {"en": "e", "hi": "f"}  # hex letters, so each copy gets its own point ID


def translations_file() -> Path:
    return get_settings().work_dir / "knowledge" / "translations" / "translations.jsonl"


def copy_point_id(passage_id: str, lang: str) -> str:
    """The passage ID with a mark for the copy's language, padded into a UUID."""
    return str(uuid.UUID(hex=(passage_id + _POINT_MARK[lang]).ljust(32, "0")))


def read_copies(scope: Scope, path: Path | None = None) -> list[DensePassage]:
    """Every copy of the scope's searched passages, in passage order. A copy is a
    `DensePassage` with the original passage's IDs and the copy's language and text. A passage
    found twice in the file keeps its last row. Empty copies are left out."""
    source = path or translations_file()
    if not source.exists():
        return []
    rows: dict[str, dict[str, str]] = {}
    # Rows end at a line feed only: splitlines() would also cut a row at U+2028, U+2029 or U+0085,
    # which json.dumps(ensure_ascii=False) leaves raw inside a string (D on #193).
    for line in source.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            row = json.loads(line)
            rows[row["passage_id"]] = row
    copies: list[DensePassage] = []
    for batch in lib_read.searched_passages(scope):
        for passage in batch:
            row = rows.get(passage.passage_id)
            if row is None:
                continue
            for field, lang in COPY_FIELDS.items():
                text = (row.get(field) or "").strip()
                if text:
                    copies.append(
                        DensePassage(
                            passage.passage_id, passage.mantra_id, passage.work_id, lang,
                            passage.veda, text,
                        )
                    )  # fmt: skip
    return copies


class DenseTranslationArm(DensePassageArm):
    """The `dense_translation` arm: every question form against the copies. Its hits name the
    original passages."""

    name = "dense_translation"
