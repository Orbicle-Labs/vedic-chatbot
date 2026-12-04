"""Building `kb.word_meanings` from the parser profiles (task A2.2), and the sample sheets for
the person who checks them.

A run replaces the rows of each profile it builds, in one transaction per profile, so a second
run over the same library leaves the same rows. Every entry is placed in its record's text, and
the meaning is always `record.text[meaning_start:meaning_end]`.

The sample sheets go to ../vedic-local/reports/a/dictionary/, outside Git: they quote the
commentaries. A person marks each entry right or wrong; at least 95 % right accepts a profile.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, delete, insert, select

from vedic.core.config import get_settings
from vedic.core.text import search_key
from vedic.db import kb_tables as kb
from vedic.db import lib_tables as lib
from vedic.knowledge.dictionary import PROFILES, Profile, entry_key, is_pada_word, parse
from vedic.library.lists import pada_forms, word_key

BATCH = 5000
SAMPLE_SIZE = 300
SAMPLE_SEED = "a2.2"


@dataclass(frozen=True)
class ProfileCounts:
    profile: str
    cells: int
    cells_with_entries: int
    entries: int
    pada_words: int  # entries whose every word is a pada form of the mantra

    def line(self) -> str:
        share = self.pada_words / self.entries if self.entries else 0.0
        return (
            f"{self.profile}: {self.entries:,} entries from {self.cells_with_entries:,} of "
            f"{self.cells:,} cells; {share:.3f} of the words are pada forms of their mantra"
        )


def profile_rows(engine: Engine, profile: Profile) -> tuple[list[dict[str, Any]], ProfileCounts]:
    """The rows of one profile, and its counts."""
    r, s, m = lib.records, lib.sections, lib.mantras
    stmt = (
        select(r.c.record_id, r.c.mantra_id, r.c.text, s.c.start_pos, s.c.end_pos, m.c.pada)
        .join(s, s.c.record_id == r.c.record_id)
        .join(m, m.c.mantra_id == r.c.mantra_id)
        .where(r.c.work_id == profile.work_id, s.c.column_name == profile.column)
        .order_by(r.c.record_id, s.c.start_pos)
    )
    rows: list[dict[str, Any]] = []
    positions: Counter[str] = Counter()  # entries so far in each record
    cells = with_entries = pada = 0
    with engine.connect() as conn:
        for found in conn.execute(stmt):
            cells += 1
            cell = found.text[found.start_pos : found.end_pos]
            keys = frozenset(word_key(form) for form in pada_forms(found.pada or ""))
            entries = parse(
                cell, profile.format, profile.rules, pada_keys=keys, full_stop=profile.full_stop
            )
            with_entries += bool(entries)
            for entry in entries:
                positions[found.record_id] += 1
                position = positions[found.record_id]
                on_pada = is_pada_word(entry.word, keys)
                pada += on_pada
                rows.append(
                    {
                        "record_id": found.record_id,
                        "position": position,
                        "mantra_id": found.mantra_id,
                        "work_id": profile.work_id,
                        "profile": profile.name,
                        "word": entry.word,
                        "search_key": search_key(entry_key(entry.word)),
                        "word_start": found.start_pos + entry.word_start,
                        "word_end": found.start_pos + entry.word_end,
                        "meaning_start": found.start_pos + entry.meaning_start,
                        "meaning_end": found.start_pos + entry.meaning_end,
                        "is_pada_word": on_pada,
                    }
                )
    return rows, ProfileCounts(profile.name, cells, with_entries, len(rows), pada)


def run_meanings(engine: Engine, profiles: Sequence[Profile] = PROFILES) -> list[ProfileCounts]:
    """Build every given profile's rows in kb.word_meanings, replacing its old ones."""
    counts = []
    for profile in profiles:
        rows, found = profile_rows(engine, profile)
        with engine.begin() as conn:
            conn.execute(delete(kb.word_meanings).where(kb.word_meanings.c.profile == profile.name))
            for start in range(0, len(rows), BATCH):
                conn.execute(insert(kb.word_meanings), rows[start : start + BATCH])
        counts.append(found)
    return counts


def sample_rank(record_id: str, position: int) -> str:
    """A fixed order for the sample, the same on every laptop."""
    return hashlib.sha256(f"{SAMPLE_SEED}|{record_id}|{position}".encode()).hexdigest()


def sample_dir() -> Path:
    return get_settings().local_dir / "reports" / "a" / "dictionary"


def write_samples(
    engine: Engine, profiles: Sequence[Profile] = PROFILES, size: int = SAMPLE_SIZE
) -> list[Path]:
    """One sheet per profile: `size` entries in a fixed random order, with blank columns for
    the person's mark. Returns the files written."""
    w, r = kb.word_meanings, lib.records
    folder = sample_dir()
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    with engine.connect() as conn:
        for profile in profiles:
            found = conn.execute(
                select(w.c.record_id, w.c.position, w.c.mantra_id, w.c.word, w.c.is_pada_word)
                .add_columns(w.c.meaning_start, w.c.meaning_end, r.c.text)
                .join(r, r.c.record_id == w.c.record_id)
                .where(w.c.profile == profile.name)
            ).all()
            chosen = sorted(found, key=lambda row: sample_rank(row.record_id, row.position))
            path = folder / f"{profile.name}.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                sheet = csv.writer(handle)
                sheet.writerow(
                    ["mantra_id", "record_id", "position", "word", "meaning", "pada_word", "right"]
                )
                for row in chosen[:size]:
                    meaning = row.text[row.meaning_start : row.meaning_end]
                    sheet.writerow(
                        [
                            row.mantra_id,
                            row.record_id,
                            row.position,
                            row.word,
                            meaning,
                            "yes" if row.is_pada_word else "no",
                            "",
                        ]
                    )
            written.append(path)
    return written
