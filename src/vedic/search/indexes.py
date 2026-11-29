"""Read-only indexes built from the library, loaded once per worker.

    uv run vedic index build

Built from the ``lib`` tables into ``vedic-local/work/index/<fingerprint>/``; the file
``CURRENT`` names the folder in use, so a new build replaces the old one in one step and a
running worker keeps the folder it loaded.

- ``mantra_docs``: one keyword document per mantra: its text, its pada text and all its
  searched commentary. The keyword arm of the fused search.
- ``mantra_text``: one document per mantra with only its text and pada text. Finds pasted
  mantra text.
- ``mantras.json``: id, text, pada, deity, seer, metre per mantra, for exact matching and cards.
- ``names.json``: deities, seers and metres with their loose keys and mantras.
- ``words.json``: pada words (exact forms, accents removed) and the mantras they occur in.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from vedic.core.ids import mantra_sort_key
from vedic.core.text import strip_accents, words
from vedic.core.translit import name_key
from vedic.search.keyword import KeywordIndex

INDEX_FORMAT_VERSION = 1
NAME_KINDS = ("devata", "rishi", "chhanda")

_NAME_SPLIT = re.compile(r"\s*(?:[,;|/।]|\band\b|\bतथा\b)\s*")
_NAME_SUFFIXES = ("देवताः", "देवता", "ऋषिः", "ऋषि", "छन्दः", "छन्द")


@dataclass(frozen=True, slots=True)
class MantraInfo:
    mantra_id: str
    text: str
    pada: str
    devata: str
    rishi: str
    chhanda: str
    group: str  # the first mantra with the same text (lib.mantras.same_text_group)


@dataclass(frozen=True, slots=True)
class NameEntry:
    kind: str  # devata, rishi or chhanda
    name: str  # the most frequent spelling
    key: str  # loose cross-script key
    mantra_ids: tuple[str, ...]


@dataclass(frozen=True)
class Indexes:
    fingerprint: str
    mantra_docs: KeywordIndex
    mantra_text: KeywordIndex
    mantras: dict[str, MantraInfo]
    names: list[NameEntry]
    words: dict[str, list[str]]

    def has_mantra(self, mantra_id: str) -> bool:
        return mantra_id in self.mantras


def split_names(value: str) -> list[str]:
    """Separate names in one deity, seer or metre cell, without trailing role words."""
    names = []
    for piece in _NAME_SPLIT.split(value or ""):
        name = piece.strip(" .-:")
        for suffix in _NAME_SUFFIXES:
            if name.endswith(suffix) and len(name) > len(suffix):
                name = name[: -len(suffix)].strip(" .-:")
        if name:
            names.append(name)
    return names


def collect_names(mantras: Iterable[MantraInfo]) -> list[NameEntry]:
    spellings: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    members: dict[tuple[str, str], set[str]] = defaultdict(set)
    for mantra in mantras:
        for kind in NAME_KINDS:
            for name in split_names(getattr(mantra, kind)):
                key = name_key(name)
                if not key:
                    continue
                spellings[(kind, key)][name] += 1
                members[(kind, key)].add(mantra.mantra_id)
    entries = []
    for (kind, key), counts in spellings.items():
        name = max(counts, key=lambda spelling: (counts[spelling], spelling))
        ids = tuple(sorted(members[(kind, key)], key=mantra_sort_key))
        entries.append(NameEntry(kind, name, key, ids))
    return sorted(entries, key=lambda entry: (entry.kind, entry.key))


def collect_words(mantras: Iterable[MantraInfo]) -> dict[str, list[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for mantra in mantras:
        for word in words(strip_accents(mantra.pada)):
            found[word].add(mantra.mantra_id)
    return {word: sorted(ids, key=mantra_sort_key) for word, ids in sorted(found.items())}


# ---------------------------------------------------------------- build and load

_MANTRAS = text(
    """
    SELECT mantra_id, text, coalesce(pada, ''), coalesce(devata, ''), coalesce(rishi, ''),
           coalesce(chhanda, ''), same_text_group
    FROM lib.mantras ORDER BY sort_key
    """
)
_COMMENTARY = text(
    """
    SELECT r.mantra_id, f.text
    FROM lib.fields f JOIN lib.records r ON r.record_id = f.record_id
    WHERE r.searched
    """
)
_FINGERPRINT = text(
    "SELECT fingerprint FROM lib.builds WHERE finished_at IS NOT NULL"
    " ORDER BY build_id DESC LIMIT 1"
)


def build_indexes(
    engine: Engine, root: Path, progress: Callable[[str], None] | None = None
) -> Path:
    """Build every index from the database into a new folder and make it current."""
    say = progress or (lambda _message: None)
    with engine.connect() as connection:
        fingerprint = connection.execute(_FINGERPRINT).scalar_one_or_none()
        if fingerprint is None:
            raise RuntimeError("no finished library build; run `vedic lib build` first")
        mantras = [MantraInfo(*row) for row in connection.execute(_MANTRAS)]
        say(f"mantras: {len(mantras):,}")
        commentary: dict[str, list[str]] = defaultdict(list)
        result = connection.execution_options(yield_per=5_000).execute(_COMMENTARY)
        for mantra_id, field_text in result:
            commentary[mantra_id].append(field_text)
        say(f"mantras with searched commentary: {len(commentary):,}")

    folder = root / f"{fingerprint}-v{INDEX_FORMAT_VERSION}"
    ids = [mantra.mantra_id for mantra in mantras]
    KeywordIndex.build(
        ids,
        [
            "\n".join([mantra.text, mantra.pada, *commentary.get(mantra.mantra_id, [])])
            for mantra in mantras
        ],
    ).save(folder / "mantra_docs")
    say("keyword index over mantra documents: done")
    KeywordIndex.build(ids, [f"{m.text}\n{m.pada}" for m in mantras]).save(folder / "mantra_text")
    say("keyword index over mantra text: done")

    _write_json(folder / "mantras.json", [asdict(mantra) for mantra in mantras])
    _write_json(folder / "names.json", [asdict(entry) for entry in collect_names(mantras)])
    _write_json(folder / "words.json", collect_words(mantras))
    _write_json(
        folder / "manifest.json",
        {
            "fingerprint": fingerprint,
            "format": INDEX_FORMAT_VERSION,
            "built_at": datetime.now(UTC).isoformat(),
            "mantras": len(mantras),
        },
    )
    (root / "CURRENT").write_text(folder.name, encoding="utf-8")
    return folder


def load_indexes(root: Path) -> Indexes:
    current = root / "CURRENT"
    if not current.exists():
        raise FileNotFoundError(f"no indexes in {root}; run `vedic index build`")
    folder = root / current.read_text(encoding="utf-8").strip()
    manifest = _read_json(folder / "manifest.json")
    mantras = {row["mantra_id"]: MantraInfo(**row) for row in _read_json(folder / "mantras.json")}
    names = [
        NameEntry(row["kind"], row["name"], row["key"], tuple(row["mantra_ids"]))
        for row in _read_json(folder / "names.json")
    ]
    return Indexes(
        fingerprint=str(manifest["fingerprint"]),
        mantra_docs=KeywordIndex.load(folder / "mantra_docs"),
        mantra_text=KeywordIndex.load(folder / "mantra_text"),
        mantras=mantras,
        names=names,
        words=_read_json(folder / "words.json"),
    )


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
