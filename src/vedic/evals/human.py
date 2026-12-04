"""`human-v0` (task D2.8, decision D-55): questions that people write without reading the
passages first.

The team writes the questions on a sheet. The loader checks every row and writes the set, and
code holds one question in five out: the held-out part runs once, before the freeze. A run of
the open part leaves it out, and only a run that names the set with `--held-out` uses it. Each
such use is logged.

    uv run vedic eval human-pack --max-usd 0     the blank sheet and the instructions
    uv run vedic eval human-load --max-usd 0     reads the filled sheet and writes the set
    uv run vedic eval run --set human-v0 --max-usd <dollars>
    uv run vedic eval run --set human-v0 --held-out human-v0 --max-usd <dollars>

The sheet, the set and the log live in ../vedic-local/evalsets/human-v0, never in Git: people
may quote a mantra in a question, and the held-out part must stay unseen. The instructions are
`evals/human/INSTRUCTIONS.md`, which holds no library text; the pack carries a copy.

The sheet's columns:

    qid         filled in already: h001, h002, ... Never change it
    writer      who wrote the row
    question    the question, as a visitor would type it
    language    hi, en, hi_roman or sa
    route       the route the writer means, one of ROUTES: session C's Route values, as
                agreed with C for its route measure (#61). Loaded as `HumanQuestion.group`.
                A sheet that still says `group` loads the same way
    answerable  yes, no or unsure: can the library answer it?
    mantras     the mantras the answer needs, when the writer knows them, as references
                such as "RV 1.1.1; Rigveda 10.129", read by session B's reference parser
    note        anything else
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import record_id
from vedic.search.references import parse_references

SET_NAME = "human-v0"
LANGUAGES = ("hi", "en", "hi_roman", "sa")
# Session C's routes that the understand step can give (unsafe is the guard's).
ROUTES = (
    "reference",
    "list",
    "mantra_quote",
    "word_meaning",
    "specific",
    "theme",
    "compare",
    "coverage",
    "clarify",
    "out_of_scope",
)
ANSWERABLE: dict[str, bool | None] = {"yes": True, "no": False, "unsure": None}
SHEET_COLUMNS = (
    "qid",
    "writer",
    "question",
    "language",
    "route",
    "answerable",
    "mantras",
    "note",
)
BLANK_ROWS = 200
HELD_OUT_EVERY = 5  # one question in five, chosen by a hash of its ID
MAX_QUESTION = 1000  # the API's limit on a question
SHEET_FILE = "sheet.csv"
QUESTIONS_FILE = "questions.jsonl"
USES_FILE = "held_out_uses.jsonl"
INSTRUCTIONS = REPO_ROOT / "evals" / "human" / "INSTRUCTIONS.md"

Part = Literal["open", "held_out"]


class HumanQuestion(BaseModel):
    """One question of `human-v0`. It may quote a mantra, so it stays in ../vedic-local."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    qid: str
    question: str
    language: str
    group: str
    answerable: bool | None  # None: the writer was not sure
    references: str = ""  # the writer's own words in the `mantras` column
    mantra_keys: tuple[str, ...] = ()  # rig/1/1/1, or rig/10/129/* for every mantra of a hymn
    part: Part
    writer: str = ""
    note: str = ""
    # The works whose commentary answers it, from an optional `works` column, as for
    # `sanskrit100`. With them, the record measures apply.
    work_ids: tuple[str, ...] = ()
    # The twin works of `work_ids` (session A's works.twin_work_id, either way), filled when a
    # run loads the set and never written back: the same author's other-language record on the
    # same mantra answers the question too (#148).
    twin_work_ids: tuple[str, ...] = Field(default=(), exclude=True)
    # The stored records of those works on those mantras, as (work_id, mantra_id, record_id),
    # filled when a run loads the set and never written back. A record that session A linked
    # by its own text keeps its row ID (`<work>|row/<excel row>|1`, #315), which an ID built
    # from the work and the mantra does not name (A on #283).
    stored_records: tuple[tuple[str, str, str], ...] = Field(default=(), exclude=True)

    def expected_records(self) -> set[str]:
        """The records that answer it: each named work on each mantra the writer named."""
        return self._records(self.work_ids)

    def twin_records(self) -> set[str]:
        """The records of the twin works on the same mantras."""
        return self._records(self.twin_work_ids)

    def _records(self, works: Sequence[str]) -> set[str]:
        mantras = [k for k in self.mantra_keys if not k.endswith("/*")]
        built = {record_id(work, mantra) for work in works for mantra in mantras}
        stored = {
            record
            for work, mantra, record in self.stored_records
            if work in works and mantra in mantras
        }
        return built | stored


class SheetError(ValueError):
    """A sheet with rows that cannot be loaded. Each problem names its row and column only."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__(f"{len(problems)} problems in the sheet")
        self.problems = list(problems)


def set_dir() -> Path:
    return get_settings().local_dir / "evalsets" / SET_NAME


def questions_path() -> Path:
    return set_dir() / QUESTIONS_FILE


def part_of(qid: str) -> Part:
    """Held out or open, from the question's ID only, so adding rows never moves a question."""
    digest = hashlib.sha256(f"held-out|{qid}".encode()).hexdigest()
    return "held_out" if int(digest[:8], 16) % HELD_OUT_EVERY == 0 else "open"


def blank_qids(rows: int = BLANK_ROWS) -> list[str]:
    width = max(3, len(str(rows)))
    return [f"h{number:0{width}d}" for number in range(1, rows + 1)]


def write_pack(folder: Path | None = None, rows: int = BLANK_ROWS) -> list[Path]:
    """The blank sheet, with its IDs filled in, and the instructions. A sheet already there is
    never written over, because people may have filled it."""
    target = folder or set_dir()
    target.mkdir(parents=True, exist_ok=True)
    sheet = target / SHEET_FILE
    if sheet.exists():
        raise FileExistsError(sheet)
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(SHEET_COLUMNS)
        for qid in blank_qids(rows):
            writer.writerow([qid, *([""] * (len(SHEET_COLUMNS) - 1))])
    page = target / INSTRUCTIONS.name
    shutil.copyfile(INSTRUCTIONS, page)
    return [sheet, page]


def parse_mantras(cell: str) -> tuple[str, ...] | None:
    """The references in the `mantras` column, as keys. None when a piece holds no reference.

    Pieces are separated by ";". Each must name its Veda, as session B's parser asks."""
    keys: list[str] = []
    for piece in cell.split(";"):
        if not piece.strip():
            continue
        found = parse_references(piece)
        if not found:
            return None
        keys.extend(ref.key for ref in found if ref.key not in keys)
    return tuple(keys)


def _row_problems(number: int, row: Mapping[str, str]) -> list[str]:
    where = f"row {number} ({row.get('qid', '').strip() or 'no qid'})"
    problems: list[str] = []
    if not row.get("qid", "").strip():
        problems.append(f"{where}: qid is empty")
    if len(row.get("question", "").strip()) > MAX_QUESTION:
        problems.append(f"{where}: question is longer than {MAX_QUESTION} characters")
    for column, allowed in (
        ("language", LANGUAGES),
        ("route", ROUTES),
        ("answerable", tuple(ANSWERABLE)),
    ):
        value = row.get(column, "").strip().lower()
        if value not in allowed:
            problems.append(f"{where}: {column} must be one of {', '.join(allowed)}")
    mantras = row.get("mantras", "").strip()
    if mantras and parse_mantras(mantras) is None:
        problems.append(f"{where}: mantras holds a piece with no reference that names its Veda")
    if mantras and row.get("answerable", "").strip().lower() == "no":
        problems.append(f"{where}: mantras must be empty when answerable is no")
    return problems


def _works(cell: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(w.strip() for w in cell.split(";") if w.strip()))


def read_sheet(paths: Sequence[Path], *, held_out: bool = True) -> list[HumanQuestion]:
    """Every filled row of one or more sheets. A row with no question is skipped. Raises
    `SheetError` with every problem at once, so the writers can fix them in one go.

    `held_out=False` for a set that keeps no held-out part, such as `sanskrit100`: every
    question is then open. A sheet may add a `works` column: work IDs separated by ";"."""
    problems: list[str] = []
    questions: list[HumanQuestion] = []
    seen_qids: set[str] = set()
    seen_text: dict[str, str] = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            names = set(reader.fieldnames or ())
            if "group" in names:  # a sheet from before the column was named route (#61)
                names.add("route")
            missing = [c for c in SHEET_COLUMNS if c not in names]
            if missing:
                raise SheetError([f"{path.name}: missing columns {', '.join(missing)}"])
            for number, row in enumerate(reader, start=2):
                cells = {k: (v or "") for k, v in row.items() if k is not None}
                cells.setdefault("route", cells.get("group", ""))
                text = cells["question"].strip()
                if not text:
                    continue
                found = _row_problems(number, cells)
                qid = cells["qid"].strip()
                if qid in seen_qids:
                    found.append(f"row {number} ({qid}): the qid is used twice")
                key = " ".join(text.casefold().split())
                if key in seen_text:
                    found.append(f"row {number} ({qid}): the same question as {seen_text[key]}")
                seen_qids.add(qid)
                seen_text.setdefault(key, qid)
                if found:
                    problems.extend(f"{path.name} {p}" for p in found)
                    continue
                questions.append(
                    HumanQuestion(
                        qid=qid,
                        question=text,
                        language=cells["language"].strip().lower(),
                        group=cells["route"].strip().lower(),
                        answerable=ANSWERABLE[cells["answerable"].strip().lower()],
                        references=cells["mantras"].strip(),
                        mantra_keys=parse_mantras(cells["mantras"].strip()) or (),
                        part=part_of(qid) if held_out else "open",
                        writer=cells["writer"].strip(),
                        note=cells["note"].strip(),
                        work_ids=_works(cells.get("works", "")),
                    )
                )
    if problems:
        raise SheetError(problems)
    return questions


def write_set(questions: Sequence[HumanQuestion], path: Path | None = None) -> Path:
    target = path or questions_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [q.model_dump_json() for q in questions]
    # "\n" on every system: a set such as sanskrit100 may be written into Git (#86)
    target.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")
    return target


def is_human_set(path: Path) -> bool:
    """True for a file of `HumanQuestion` rows: its first row has a `part`."""
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                return "part" in json.loads(line)
    return False


def load_set(path: Path | None = None, part: Part | None = "open") -> list[HumanQuestion]:
    """The open part by default. `held_out` only for the run that names it; None for both,
    to look questions up for a run that is already done."""
    with (path or questions_path()).open(encoding="utf-8") as handle:
        rows = [HumanQuestion.model_validate_json(line) for line in handle if line.strip()]
    return [q for q in rows if part is None or q.part == part]


def log_use(folder: Path, record: Mapping[str, Any]) -> Path:
    """One line per run of the held-out part, kept beside the set."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / USES_FILE
    line = {"logged": datetime.now(UTC).isoformat(), **record}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def uses(folder: Path) -> list[dict[str, Any]]:
    path = folder / USES_FILE
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def key_matches(key: str, mantra_id: str) -> bool:
    """Whether a mantra in a run's results is the one a key names.

    A hymn key (`rig/10/129/*`) takes every mantra under it. A three-number Atharvaveda key also
    takes the mantra with a paryaya of 0, as session B's exact index reads it."""
    if key.endswith("/*"):
        return mantra_id.startswith(key[:-1])
    if mantra_id == key:
        return True
    pieces = key.split("/")
    if pieces[0] == "atharva" and len(pieces) == 4:
        return mantra_id == f"atharva/{pieces[1]}/{pieces[2]}/0/{pieces[3]}"
    return False


def expected_hit(
    question: HumanQuestion,
    mantra_id: str,
    same_text: Mapping[str, Sequence[str]] | None = None,
) -> bool:
    """Whether a result is a mantra the writer expected, or the same text in another place."""
    for key in question.mantra_keys:
        if key_matches(key, mantra_id):
            return True
        if same_text and mantra_id in same_text.get(key, ()):
            return True
    return False


def full_keys(questions: Sequence[HumanQuestion]) -> list[str]:
    """The expected keys that name one mantra each, for the same-text lookup."""
    return sorted({k for q in questions for k in q.mantra_keys if not k.endswith("/*")})


def counts(questions: Sequence[HumanQuestion]) -> dict[str, dict[str, int]]:
    """How the set divides, for the loader's report. Counts only, never text."""
    result: dict[str, dict[str, int]] = {}
    for name in ("language", "group", "answerable", "part"):
        shown = "route" if name == "group" else name
        tally: dict[str, int] = {}
        for q in questions:
            value = getattr(q, name)
            label = (
                {True: "yes", False: "no", None: "unsure"}[value] if name == "answerable" else value
            )
            tally[str(label)] = tally.get(str(label), 0) + 1
        result[shown] = dict(sorted(tally.items()))
    result["with_mantras"] = {"yes": sum(bool(q.mantra_keys) for q in questions)}
    return result
