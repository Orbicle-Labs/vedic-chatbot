"""The reviewed topic sheet into version 1 of the topic list (task A2.3, #109).

The draft's sheet (`v1-draft.csv`) went to the reviewer and came back in the same columns, with
`keep`, `new_label` and `note` filled. The lead's tab wrote down how (#109, comment 7420815940):

- `keep`: yes or no.
- `new_label`: a new Hindi label, or empty.
- `note`: parts separated by ";", each starting with one of these openings:
  - `duplicate of t123` (on a removed row);
  - `move under t045`;
  - `label_en: ...` and `label_roman: ...`, a corrected English or Roman label;
  - `too narrow`, `too broad`, `not a theme`, `not neutral`, `unclear`, the reason for a removal;
  - `UNSURE: ...`, a row the reviewer could not settle without the passages.
  A part with none of these openings is kept as a comment.

IDs never change: a kept topic means what it meant in the draft, with better labels, and a
removed one is gone, or folded into the topic it duplicates. An UNSURE row stays as the draft
had it until someone settles it from the subject lines (`settled`), or the lead does. Missing
themes the reviewer proposed come in as `added`, with IDs after the draft's.

Everything here is labels and IDs. Nothing reads or prints library text.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from vedic.core.text import search_key
from vedic.knowledge.topics import Topic, TopicListOutput, problems

COLUMNS = ("id", "parent", "label_hi", "label_en", "label_roman", "keep", "new_label", "note")
# A's files beside the sheet, outside Git: the UNSURE rows settled from the subject lines, and
# the missing themes that hold. `why` says on what, for the lead.
SETTLED_COLUMNS = ("id", "take", "why")
ADDED_COLUMNS = ("id", "parent", "label_hi", "label_en", "label_roman", "why")
REWORDED_COLUMNS = ("id", "label_hi", "label_roman", "why")
REASONS = ("too narrow", "too broad", "not a theme", "not neutral", "unclear")
_DUPLICATE = re.compile(r"duplicate of (t\d{3})", re.IGNORECASE)
_MOVE = re.compile(r"move under (t\d{3})", re.IGNORECASE)
_LABEL = re.compile(r"(label_en|label_roman)\s*:\s*(.+)", re.IGNORECASE)
_UNSURE = re.compile(r"UNSURE\s*:\s*(.*)")


@dataclass(frozen=True)
class RowEdits:
    """What the reviewer asked for one row."""

    id: str
    keep: bool
    new_label: str = ""
    duplicate_of: str | None = None
    move_under: str | None = None
    label_en: str | None = None
    label_roman: str | None = None
    reasons: tuple[str, ...] = ()
    unsure: str | None = None
    comments: tuple[str, ...] = ()


def read_edits(row: Mapping[str, str]) -> RowEdits:
    """One sheet row's edits. A `keep` other than yes or no fails loudly."""
    keep = row["keep"].strip().lower()
    if keep not in ("yes", "no"):
        raise ValueError(f"{row['id']}: keep is {row['keep']!r}, not yes or no")
    found: dict[str, str] = {}
    reasons: list[str] = []
    comments: list[str] = []
    unsure: str | None = None
    for part in (p.strip() for p in row["note"].split(";")):
        if not part:
            continue
        if match := _DUPLICATE.fullmatch(part):
            found["duplicate_of"] = match.group(1)
        elif match := _MOVE.fullmatch(part):
            found["move_under"] = match.group(1)
        elif match := _LABEL.fullmatch(part):
            found[match.group(1).lower()] = _nfc(match.group(2))
        elif match := _UNSURE.match(part):
            unsure = match.group(1).strip() or "UNSURE"
        elif part.lower() in REASONS:
            reasons.append(part.lower())
        else:
            comments.append(part)
    return RowEdits(
        id=row["id"],
        keep=keep == "yes",
        new_label=_nfc(row["new_label"]),
        duplicate_of=found.get("duplicate_of"),
        move_under=found.get("move_under"),
        label_en=found.get("label_en"),
        label_roman=found.get("label_roman"),
        reasons=tuple(reasons),
        unsure=unsure,
        comments=tuple(comments),
    )


@dataclass(frozen=True)
class Imported:
    """Version 1 of the list, with what a reader of the import needs to know."""

    output: TopicListOutput
    removed: dict[str, str | None]  # a removed draft ID, and the kept topic it duplicates
    unsure: tuple[str, ...]  # UNSURE rows still as the draft had them, for the lead
    changed: dict[str, tuple[str, ...]] = field(default_factory=dict)  # ID: what changed
    noted: tuple[str, ...] = ()  # rows whose note has a part kept as a comment, to be read
    reworded: tuple[str, ...] = ()  # labels reworded for the commit check, after the review

    def card_topic(self, draft_id: str) -> str | None:
        """What a card's draft topic is in version 1: itself while kept, the topic it
        duplicates when it was folded, None when it was removed."""
        if draft_id in self.removed:
            return self.removed[draft_id]
        return draft_id if any(t.id == draft_id for t in self.output.topics) else None


def apply_review(
    draft: TopicListOutput,
    rows: Sequence[Mapping[str, str]],
    *,
    settled: Mapping[str, bool] | None = None,
    added: Sequence[Topic] = (),
    reworded: Mapping[str, tuple[str, str]] | None = None,
) -> Imported:
    """Version 1 from the draft and the reviewed sheet. `settled` names the UNSURE rows that
    have been settled: True takes the reviewer's edits, False keeps the draft's row. `added`
    are the missing themes that hold, with IDs after the draft's, in order. `reworded` gives
    a topic of version 1 a new Hindi and Roman label last, where the commit check met its
    label as five words in a row of the library (rule 1); a reworded ID that version 1 does
    not hold fails.

    The sheet must hold the draft's rows in the draft's order with the draft's fields: anything
    else fails loudly, before any edit."""
    settled = settled or {}
    _same_rows(draft, rows)
    all_edits = [read_edits(row) for row in rows]
    stray = sorted(set(settled) - {e.id for e in all_edits if e.unsure is not None})
    if stray:
        raise ValueError(f"settled names {stray}, which the sheet does not mark UNSURE")
    topics: list[Topic] = []
    removed: dict[str, str | None] = {}
    unsure: list[str] = []
    for topic, edits in zip(draft.topics, all_edits, strict=True):
        if edits.unsure is not None and not settled.get(edits.id, False):
            if edits.id not in settled:
                unsure.append(edits.id)
            topics.append(topic)
            continue
        if not edits.keep:
            removed[edits.id] = edits.duplicate_of
            continue
        topics.append(
            topic.model_copy(
                update={
                    "parent": edits.move_under or topic.parent,
                    "label_hi": edits.new_label or topic.label_hi,
                    "label_en": edits.label_en or topic.label_en,
                    "label_roman": edits.label_roman or topic.label_roman,
                }
            )
        )
    topics.extend(Topic(**{**t.model_dump(), **_nfc_labels(t)}) for t in added)
    reworded = reworded or {}
    missing = sorted(set(reworded) - {t.id for t in topics})
    if missing:
        raise ValueError(f"reworded names {missing}, which version 1 does not hold")
    topics = [_reworded(t, reworded[t.id]) if t.id in reworded else t for t in topics]
    return Imported(
        output=TopicListOutput(topics=topics),
        removed=removed,
        unsure=tuple(unsure),
        changed=_changed(draft, topics),
        noted=tuple(e.id for e in all_edits if e.comments),
        reworded=tuple(t.id for t in topics if t.id in reworded),
    )


def _reworded(topic: Topic, labels: tuple[str, str]) -> Topic:
    return topic.model_copy(update={"label_hi": _nfc(labels[0]), "label_roman": _nfc(labels[1])})


def _changed(draft: TopicListOutput, topics: Sequence[Topic]) -> dict[str, tuple[str, ...]]:
    """Each draft topic that version 1 holds with another parent or label: what changed."""
    before = {t.id: t for t in draft.topics}
    changed: dict[str, tuple[str, ...]] = {}
    for topic in topics:
        if topic.id in before:
            old = before[topic.id]
            what = tuple(n for n in ("parent", *_LABELS) if getattr(topic, n) != getattr(old, n))
            if what:
                changed[topic.id] = what
    return changed


def import_problems(draft: TopicListOutput, imported: Imported) -> list[str]:
    """What is wrong with version 1: `topics.problems`, and for an import also every label NFC,
    no label twice in one language, every duplicate folded into a kept topic, and the added
    topics numbered on from the draft's."""
    found = problems(imported.output)
    kept = {t.id for t in imported.output.topics}
    for removed, target in imported.removed.items():
        if target is not None and target not in kept:
            found.append(f"{removed}: a duplicate of {target}, which is not kept")
    for name in ("label_hi", "label_en", "label_roman"):
        seen: dict[str, str] = {}
        for t in imported.output.topics:
            label = getattr(t, name)
            if unicodedata.normalize("NFC", label) != label:
                found.append(f"{t.id}: {name} is not NFC")
            key = search_key(label)
            if key in seen:
                found.append(f"{t.id}: {name} repeats that of {seen[key]}")
            seen.setdefault(key, t.id)
    last = max(int(t.id[1:]) for t in draft.topics)
    new_ids = [t.id for t in imported.output.topics if t.id not in {d.id for d in draft.topics}]
    expected = [f"t{n:03d}" for n in range(last + 1, last + 1 + len(new_ids))]
    if new_ids != expected:
        found.append(f"the added topics are {new_ids}, not {expected}")
    return found


def summary(draft: TopicListOutput, imported: Imported) -> list[str]:
    """What the import did, in IDs and counts: no label is printed."""
    folded = {d: t for d, t in imported.removed.items() if t is not None}
    whats = Counter(name for what in imported.changed.values() for name in what)
    added = [t.id for t in imported.output.topics if t.id not in {d.id for d in draft.topics}]
    return [
        f"Draft {len(draft.topics)} topics, version 1 {len(imported.output.topics)}.",
        f"Removed {len(imported.removed)}: {_ids(imported.removed)}; of them folded "
        f"{len(folded)}: {', '.join(f'{d} into {t}' for d, t in folded.items()) or 'none'}.",
        f"Changed {len(imported.changed)}: "
        + ", ".join(f"{name} {whats[name]}" for name in ("parent", *_LABELS)),
        f"UNSURE, kept as the draft had them: {_ids(imported.unsure)}.",
        f"Added {len(added)}: {_ids(added)}.",
        f"Notes with a comment to read: {_ids(imported.noted)}.",
        f"Reworded for the commit check: {_ids(imported.reworded)}.",
    ]


def read_sheet(path: Path) -> list[dict[str, str]]:
    """The reviewed sheet's rows, in its order. A sheet without the draft's columns fails."""
    return _rows(path, COLUMNS)


def read_settled(path: Path) -> dict[str, bool]:
    """A's settled UNSURE rows: `take` yes takes the reviewer's edits, no keeps the draft's."""
    settled: dict[str, bool] = {}
    for row in _rows(path, SETTLED_COLUMNS):
        take = row["take"].strip().lower()
        if take not in ("yes", "no"):
            raise ValueError(f"{path.name}, {row['id']}: take is {row['take']!r}, not yes or no")
        settled[row["id"].strip()] = take == "yes"
    return settled


def read_added(path: Path) -> list[Topic]:
    """A's missing themes that hold, in their order, as topics."""
    return [
        Topic(
            id=row["id"].strip(),
            parent=row["parent"].strip() or None,
            label_hi=row["label_hi"],
            label_en=row["label_en"],
            label_roman=row["label_roman"],
        )
        for row in _rows(path, ADDED_COLUMNS)
    ]


def read_reworded(path: Path) -> dict[str, tuple[str, str]]:
    """A's labels reworded for the commit check: ID to the Hindi and the Roman label."""
    return {
        row["id"].strip(): (row["label_hi"], row["label_roman"])
        for row in _rows(path, REWORDED_COLUMNS)
    }


def _rows(path: Path, columns: Sequence[str]) -> list[dict[str, str]]:
    """A CSV file's rows, with or without a byte order mark. A missing column fails loudly."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in columns if c not in (reader.fieldnames or ())]
        if missing:
            raise ValueError(f"{path.name} has no column {', '.join(missing)}")
        return [{c: row.get(c) or "" for c in columns} for row in reader]


_LABELS = ("label_hi", "label_en", "label_roman")


def _ids(ids: Mapping[str, object] | Sequence[str]) -> str:
    return ", ".join(ids) or "none"


def _same_rows(draft: TopicListOutput, rows: Sequence[Mapping[str, str]]) -> None:
    if len(rows) != len(draft.topics):
        raise ValueError(f"the sheet has {len(rows)} rows, the draft {len(draft.topics)}")
    for topic, row in zip(draft.topics, rows, strict=True):
        sheet = (row["id"], row["parent"] or None, row["label_hi"], row["label_en"])
        mine = (topic.id, topic.parent, topic.label_hi, topic.label_en)
        if _nfc_tuple(sheet) != mine or _nfc(row["label_roman"]) != topic.label_roman:
            raise ValueError(
                f"row {row['id']}: its draft fields differ from the draft's {topic.id}"
            )


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip())


def _nfc_tuple(values: tuple[str | None, ...]) -> tuple[str | None, ...]:
    return tuple(None if v is None else _nfc(v) for v in values)


def _nfc_labels(topic: Topic) -> dict[str, str]:
    return {name: _nfc(getattr(topic, name)) for name in ("label_hi", "label_en", "label_roman")}
