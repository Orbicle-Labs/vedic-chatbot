"""Running the topic list draft (task A2.3): the subject lines from the library, the estimate,
the stored draft, and the files for the scholars.

    ../vedic-local/work/knowledge/topics/<key>.json   the model's draft, keyed by its input,
                                                      prompt and model (rule 10)
    config/taxonomy/v1-draft.yaml                     the draft's labels, for Git
    ../vedic-local/reports/a/topics/v1-draft.csv      the sheet the scholars edit
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path

import yaml
from sqlalchemy import Connection, select

from vedic.core.config import REPO_ROOT, get_settings
from vedic.db import lib_tables as lib
from vedic.knowledge.topics import SUBJECT_COLUMNS, TopicListOutput

TAXONOMY_DIR = REPO_ROOT / "config" / "taxonomy"
DEVANAGARI_TOKENS_PER_CHAR = 0.8  # C on #73: Hindi 1.34 and Sanskrit 1.20 characters a token
OTHER_TOKENS_PER_CHAR = 0.36  # English 2.77 characters a token
# Up to 500 topics of 50 to 60 tokens in JSON (C on #108), and the model's thinking. The role
# needs a max_tokens well above this, or a cut-off reply is paid for and gives no list.
OUTPUT_TOKENS = 60_000


def subject_lines(conn: Connection) -> list[str]:
    """Every subject line of a searched work, one per record."""
    r, s, w = lib.records, lib.sections, lib.works
    stmt = (
        select(r.c.text, s.c.start_pos, s.c.end_pos)
        .join(s, s.c.record_id == r.c.record_id)
        .join(w, w.c.work_id == r.c.work_id)
        .where(s.c.column_name.in_(SUBJECT_COLUMNS), w.c.searched)
    )
    return [row.text[row.start_pos : row.end_pos] for row in conn.execute(stmt)]


def tokens_of(text: str) -> int:
    devanagari = sum(1 for char in text if "ऀ" <= char <= "ॿ")
    other = len(text) - devanagari
    return round(devanagari * DEVANAGARI_TOKENS_PER_CHAR + other * OTHER_TOKENS_PER_CHAR)


def draft_path(key: str) -> Path:
    return get_settings().work_dir / "knowledge" / "topics" / f"{key}.json"


def save_draft(key: str, output: TopicListOutput) -> Path:
    path = draft_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(output.model_dump_json(indent=1) + "\n", encoding="utf-8")
    return path


def load_draft(key: str) -> TopicListOutput | None:
    path = draft_path(key)
    if not path.is_file():
        return None
    return TopicListOutput.model_validate_json(path.read_text(encoding="utf-8"))


def write_taxonomy(
    output: TopicListOutput,
    source: str,
    name: str = "v1-draft",
    *,
    based_on: str | None = None,
    removed: Mapping[str, str | None] | None = None,
) -> Path:
    """A list's labels as YAML in config/taxonomy, in the list's order. A reviewed list names
    the list it was `based_on` and the IDs it `removed` from it, each with the kept topic it
    was folded into or none, so the cards written on that list are read through it."""
    TAXONOMY_DIR.mkdir(parents=True, exist_ok=True)
    path = TAXONOMY_DIR / f"{name}.yaml"
    body: dict[str, object] = {"version": name, "source": source}
    if based_on is not None:
        body["based_on"] = based_on
        body["removed"] = dict(removed or {})
    body["topics"] = [topic.model_dump() for topic in output.topics]
    text = yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=100)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def load_taxonomy(name: str) -> TopicListOutput:
    """A list in config/taxonomy as topics, in its order. A missing list fails loudly."""
    path = TAXONOMY_DIR / f"{name}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"no topic list {path.name} in config/taxonomy")
    body = yaml.safe_load(path.read_text(encoding="utf-8"))
    return TopicListOutput.model_validate({"topics": body["topics"]})


def write_sheet(output: TopicListOutput, name: str = "v1-draft") -> Path:
    """The sheet the scholars edit: one row per topic, with empty columns for their changes."""
    folder = get_settings().local_dir / "reports" / "a" / "topics"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        sheet = csv.writer(handle)
        sheet.writerow(
            ["id", "parent", "label_hi", "label_en", "label_roman", "keep", "new_label", "note"]
        )
        for t in output.topics:
            sheet.writerow(
                [t.id, t.parent or "", t.label_hi, t.label_en, t.label_roman, "", "", ""]
            )
    return path
