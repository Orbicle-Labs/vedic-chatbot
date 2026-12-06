"""Theme drafts from the Answer laptop to the server (#402, D-60): a free copy.

Theme drafts are made where the money is spent, on the Answer laptop (D-60), and the committee
reviews them on the server. `export_drafts` writes the drafts whose source request starts with a
prefix into one file, after a first line that names the library they cite. On the server,
`import_drafts` adds each one as a draft, unless the server already holds its source request
(rule 10) or it cannot be served whole. A file made from another library is refused whole,
before any write: its passage IDs and reference numbers would point at other passages.

The file holds library text (the answers and their quotes). It lies under ../vedic-local, never
in Git, and the output names counts and IDs only. Neither step calls a model or pays anything:
the server gives a draft its question's vector when the committee approves it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from vedic.core.database import get_engine
from vedic.ops import approved

FORMAT = "vedic-drafts/1"
FIELDS = ("source_request_id", "question", "question_key", "language", "answer")


class DraftFileError(Exception):
    """A file that is not a whole drafts file, or one made from another library."""


@dataclass(frozen=True)
class Imported:
    """What an import did, by source request ID."""

    added: tuple[str, ...]
    present: tuple[str, ...]  # the server held it already: kept as it is, in any status
    unservable: tuple[tuple[str, str], ...]  # (ID, why): the committee could not approve it


def export_lines(rows: Sequence[Mapping[str, Any]], library: str) -> list[str]:
    """The file's lines: a head naming the format, the library and the count, then one draft
    a line."""
    head = {"format": FORMAT, "library": library, "drafts": len(rows)}
    return [
        json.dumps(head, ensure_ascii=False),
        *(
            json.dumps({key: row[key] for key in FIELDS}, ensure_ascii=False, sort_keys=True)
            for row in rows
        ),
    ]


def read_file(path: Path) -> tuple[str, list[dict[str, Any]]]:
    """The library line and the drafts of a drafts file. A file cut short, or one with a line
    that is not a draft, is refused whole."""
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    try:
        head = json.loads(lines[0]) if lines else {}
        drafts = [json.loads(line) for line in lines[1:]]
    except json.JSONDecodeError as error:
        raise DraftFileError("a line is not JSON") from error
    if not isinstance(head, dict) or head.get("format") != FORMAT:
        raise DraftFileError(f"not a drafts file of format {FORMAT}")
    if head.get("drafts") != len(drafts):
        raise DraftFileError(
            f"the head says {head.get('drafts')} drafts, the file holds {len(drafts)}"
        )
    for number, draft in enumerate(drafts, start=2):
        if (
            not isinstance(draft, dict)
            or any(key not in draft for key in FIELDS)
            or not draft["source_request_id"]
            or not isinstance(draft["answer"], dict)
        ):
            raise DraftFileError(f"line {number} is not a whole draft")
    return str(head.get("library") or ""), drafts


def drafts_to_export(prefix: str, *, engine: sa.Engine | None = None) -> list[dict[str, Any]]:
    """The rows still waiting as drafts whose source request starts with `prefix`, oldest first."""
    table = approved.approved_answers
    stmt = (
        sa.select(table)
        .where(
            table.c.status == "draft",
            table.c.source_request_id.startswith(prefix, autoescape=True),
        )
        .order_by(table.c.created, table.c.approved_answer_id)
    )
    with (engine or get_engine()).connect() as conn:
        return [dict(row._mapping) for row in conn.execute(stmt)]


def export_drafts(path: Path, *, prefix: str, library: str, engine: sa.Engine | None = None) -> int:
    """Write the drafts file. Returns the number of drafts in it."""
    rows = drafts_to_export(prefix, engine=engine)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(export_lines(rows, library)) + "\n", encoding="utf-8", newline="\n")
    return len(rows)


def import_drafts(path: Path, *, library: str, engine: sa.Engine | None = None) -> Imported:
    """Add the file's drafts here. Refused whole, before any write, when the file was made from
    another library than `library`, this database's own line."""
    made_from, drafts = read_file(path)
    if made_from != library:
        raise DraftFileError(f"the file cites another library: {made_from!r}, here {library!r}")
    added: list[str] = []
    present: list[str] = []
    refused: list[tuple[str, str]] = []
    for draft in drafts:
        source = str(draft["source_request_id"])
        try:
            values = approved.draft_values(
                str(draft["question"]),
                str(draft["language"]),
                draft["answer"],
                question_key=draft["question_key"],
                source_request_id=source,
            )
        except approved.ReviewError as error:
            refused.append((source, error.why))
            continue
        _, new = approved.store_draft(values, engine=engine)
        (added if new else present).append(source)
    return Imported(tuple(added), tuple(present), tuple(refused))
