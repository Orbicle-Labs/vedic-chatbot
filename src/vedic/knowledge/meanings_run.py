"""Building `kb.word_meanings` from the parser profiles (task A2.2), and the sample sheets for
the person who checks them.

A run replaces the rows of each profile it builds, in one transaction per profile, so a second
run over the same library leaves the same rows. Every entry is placed in its record's text, and
the meaning is always `record.text[meaning_start:meaning_end]`.

The sample sheets go to ../vedic-local/reports/a/dictionary/, outside Git: they quote the
commentaries. A person marks each entry right or wrong; at least 95 % right accepts a profile.
When the rules change, a recut sheet puts the new cut beside each row of a profile's old sheet,
so that only the rows that changed need reading again (#105).
"""

from __future__ import annotations

import csv
import hashlib
import unicodedata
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
from vedic.knowledge.dictionary import (
    PROFILES,
    Entry,
    Profile,
    entry_key,
    is_pada_word,
    parse,
)
from vedic.library.lists import pada_forms, word_key

BATCH = 5000
SAMPLE_SIZE = 300
SAMPLE_SEED = "a2.2"
RECUT_SUFFIX = "-recut"
MARKER_GAP = 12  # the most characters a word's marker puts between the word and its meaning
RECUT_HEADER = (
    "row",
    "mantra_id",
    "record_id",
    "position",
    "word",
    "meaning",
    "pada_word",
    "new_word",
    "new_meaning",
    "state",
    "right",
)


def cut_cell(cell: str, pada: str | None, profile: Profile) -> tuple[list[Entry], frozenset[str]]:
    """The entries of one cell under the profile's rules, and the keys of the mantra's pada
    forms, which those rules read."""
    keys = frozenset(word_key(form) for form in pada_forms(pada or ""))
    entries = parse(
        cell,
        profile.format,
        profile.rules,
        pada_keys=keys,
        full_stop=profile.full_stop,
        bracket_notes=profile.bracket_notes,
    )
    return entries, keys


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
            entries, keys = cut_cell(cell, found.pada, profile)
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


def has_marks(path: Path) -> bool:
    """True when a sheet exists and a person has marked at least one of its rows."""
    if not path.is_file():
        return False
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return any((row.get("right") or "").strip() for row in csv.DictReader(handle))


def write_samples(
    engine: Engine, profiles: Sequence[Profile] = PROFILES, size: int = SAMPLE_SIZE
) -> tuple[list[Path], list[Path]]:
    """One sheet per profile: `size` entries in a fixed random order, with blank columns for
    the person's mark. A sheet that already holds marks is kept as it is, never overwritten.
    Returns the files written and the marked sheets kept."""
    w, r = kb.word_meanings, lib.records
    folder = sample_dir()
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    kept: list[Path] = []
    with engine.connect() as conn:
        for profile in profiles:
            if has_marks(folder / f"{profile.name}.csv"):
                kept.append(folder / f"{profile.name}.csv")
                continue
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
    return written, kept


def old_places(text: str, word: str, meaning: str, lo: int, hi: int) -> list[int]:
    """Every place inside the cell `text[lo:hi]` where an old sheet's word stands followed,
    after no more than its marker, by the old meaning."""
    places: list[int] = []
    at = text.find(word, lo, hi) if word and meaning else -1
    while at != -1:
        after = at + len(word)
        found = text.find(meaning, after, min(hi, after + MARKER_GAP + len(meaning)))
        if found != -1 and not any(unicodedata.category(c)[0] == "L" for c in text[after:found]):
            places.append(at)
        at = text.find(word, at + 1, hi)
    return places


def recut(
    text: str,
    cells: Sequence[tuple[int, int]],
    pada: str | None,
    profile: Profile,
    word: str,
    meaning: str,
    position: int | None = None,
) -> tuple[str, str, str]:
    """The new cut of an old sheet's row: the word and meaning of the entry that now holds the
    old word, which for a comma word or a dash group is the whole group, and its state. The
    state is `same`, `changed`, `gone` where no entry holds the old word any more, or
    `not found` where the record's text no longer holds the old pair.

    The same word and meaning may stand in more than one place of a record, once as a pair and
    once in a meaning's prose. So every place is tried, an entry must hold it, and of those the
    entry whose number in the record is nearest the old row's `position` is taken."""
    held: list[tuple[int, int, Entry, int]] = []  # distance, place, entry, its cell's start
    places: list[int] = []
    number = 0
    for lo, hi in cells:
        entries, _ = cut_cell(text[lo:hi], pada, profile)
        found = old_places(text, word, meaning, lo, hi)
        places += found
        for entry in entries:
            number += 1
            for place in found:
                if lo + entry.word_start <= place < lo + entry.word_end:
                    distance = abs(number - position) if position is not None else 0
                    held.append((distance, place, entry, lo))
    if not places:
        return "", "", "not found"
    if not held:
        return "", "", "gone"
    _, _, entry, lo = min(held, key=lambda found: found[:2])
    new_meaning = text[lo + entry.meaning_start : lo + entry.meaning_end]
    same = entry.word == word and new_meaning == meaning
    return entry.word, new_meaning, "same" if same else "changed"


def write_recut(
    engine: Engine, profiles: Sequence[Profile] = PROFILES, folder: Path | None = None
) -> list[tuple[Path, Counter[str]]]:
    """For each profile with an old sheet in `folder`, a recut sheet beside it: the old rows in
    their old order, with their row number, and beside each the new cut of the same place
    (#105). The old sheets are read, never written. Returns the files written, each with the
    count of its rows in each state."""
    folder = folder or sample_dir()
    r, s, m = lib.records, lib.sections, lib.mantras
    written = []
    for profile in profiles:
        old = folder / f"{profile.name}.csv"
        if not old.is_file():
            continue
        with old.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        stmt = (
            select(r.c.record_id, r.c.text, s.c.start_pos, s.c.end_pos, m.c.pada)
            .join(s, s.c.record_id == r.c.record_id)
            .join(m, m.c.mantra_id == r.c.mantra_id)
            .where(
                r.c.record_id.in_(sorted({row["record_id"] for row in rows})),
                s.c.column_name == profile.column,
            )
            .order_by(r.c.record_id, s.c.start_pos)
        )
        found: dict[str, tuple[str, str | None, list[tuple[int, int]]]] = {}
        with engine.connect() as conn:
            for cell in conn.execute(stmt):
                found.setdefault(cell.record_id, (cell.text, cell.pada, []))[2].append(
                    (cell.start_pos, cell.end_pos)
                )
        path = folder / f"{profile.name}{RECUT_SUFFIX}.csv"
        states: Counter[str] = Counter()
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            sheet = csv.writer(handle)
            sheet.writerow(RECUT_HEADER)
            for number, row in enumerate(rows, start=1):
                text, pada, cells = found.get(row["record_id"], ("", None, []))
                position = int(row["position"]) if row.get("position", "").isdigit() else None
                new = recut(text, cells, pada, profile, row["word"], row["meaning"], position)
                states[new[2]] += 1
                sheet.writerow(
                    [
                        number,
                        row["mantra_id"],
                        row["record_id"],
                        row["position"],
                        row["word"],
                        row["meaning"],
                        row.get("pada_word", ""),
                        *new,
                        row.get("right", ""),
                    ]
                )
        written.append((path, states))
    return written
