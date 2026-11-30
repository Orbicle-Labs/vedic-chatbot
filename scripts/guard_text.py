"""Stop library text from entering Git in small pieces (CLAUDE.md rule 1).

The repo guard counts the Indic letters of a file. That stops a pasted passage, but a phrase
of a commentary or a few words of a mantra pass it. This check reads the lines that a commit
adds and looks their Indic words up in the laptop's own library:

    five words in a row that stand in a passage or a mantra      the commit is refused
    three words in a row that stand in a mantra's text or pada   the commit is refused

It needs an index of the library, built once on each laptop and again after a library rebuild:

    uv run python scripts/guard_text.py build      from the local Postgres, about two minutes
    uv run python scripts/guard_text.py status     is there an index, and of what
    uv run python scripts/guard_text.py scan       every tracked file, not only a commit

The index lies in ../vedic-local/work/guard, outside Git. It holds hashes of word runs and no
text. Where there is no index, as in CI or on a fresh clone, the check says so and lets the
commit through: the count of Indic letters and the cross-check still stand.

What it cannot see: one or two words of a mantra, four words of a commentary, and text in Roman
letters or in English. A refusal never prints the words it found, only the file and the line.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from array import array
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
INDEX_DIR = ROOT.parent / "vedic-local" / "work" / "guard"
PASSAGE_FILE = "passages_5.npy"
MANTRA_FILE = "mantras_3.npy"
META_FILE = "meta.json"
# Four words in a row of plain Hindi stand somewhere in 100 million characters of commentary
# by chance: 23 lines of our own fixed texts and tests did, and none did at five.
PASSAGE_WORDS = 5  # this many words in a row from a passage or a mantra are a quote
MANTRA_WORDS = 3  # a mantra is short, so three in a row are a quote already
# Not checked: the old benchmark's files. Its questions were written by AI from the passages
# and its quote questions hold mantra words on purpose. They are in Git since the starter
# kit (docs/EVALUATION.md section 2). Every other question set is checked like any file.
SKIP_PREFIXES = (
    "legacy/c2/",
    "evals/sets/regression360.c2.jsonl",
    "evals/sets/regression360.jsonl",
    "evals/sets/smoke.jsonl",
)

# A word in an Indic script: Arabic for Urdu, and Devanagari to Sinhala. The danda, the double
# danda and the Devanagari digits (U+0964 to U+096F) separate words and are no part of one.
_WORD = re.compile("[؀-ۿऀ-ॣ॰-෿]+")
# Vedic accents and joiners differ between copies of the same text, so they are left out.
_STRIP = re.compile("[॑-॔᳐-᳿꣠-ꣿ‌‍]")
_OTHER_SCRIPT = re.compile(r"[^\W_]")  # a letter or digit between two Indic words ends the run
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def runs(text: str) -> list[list[str]]:
    """The runs of Indic words in a text. Punctuation does not end a run. Another script does."""
    text = _STRIP.sub("", unicodedata.normalize("NFC", text))
    found: list[list[str]] = []
    current: list[str] = []
    end = 0
    for match in _WORD.finditer(text):
        if current and _OTHER_SCRIPT.search(text[end : match.start()]):
            found.append(current)
            current = []
        current.append(match.group())
        end = match.end()
    if current:
        found.append(current)
    return found


def key(words: Sequence[str]) -> int:
    digest = hashlib.blake2b(" ".join(words).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "little")


def grams(text: str, size: int) -> Iterator[int]:
    """The key of every `size` words in a row."""
    for run in runs(text):
        for start in range(len(run) - size + 1):
            yield key(run[start : start + size])


class Index:
    """Sorted keys of the library's word runs. It holds no text."""

    def __init__(self, passages: Any, mantras: Any) -> None:
        import numpy

        self._np = numpy
        self.passages = passages
        self.mantras = mantras

    @classmethod
    def from_texts(cls, passages: Sequence[str], mantras: Sequence[str]) -> Index:
        import numpy

        four, three = array("Q"), array("Q")
        for text in passages:
            four.extend(grams(text, PASSAGE_WORDS))
        for text in mantras:
            four.extend(grams(text, PASSAGE_WORDS))
            three.extend(grams(text, MANTRA_WORDS))
        return cls(
            numpy.unique(numpy.frombuffer(four, dtype=numpy.uint64)),
            numpy.unique(numpy.frombuffer(three, dtype=numpy.uint64)),
        )

    def _holds(self, table: Any, value: int) -> bool:
        place = int(self._np.searchsorted(table, self._np.uint64(value)))
        return place < len(table) and int(table[place]) == value

    def longest(self, run: Sequence[str]) -> tuple[int, str]:
        """(how many words in a row of this run the library holds, where). 0 when none."""
        best, where = 0, ""
        for size, table, name in (
            (MANTRA_WORDS, self.mantras, "a mantra"),
            (PASSAGE_WORDS, self.passages, "the library"),
        ):
            streak = 0
            for start in range(len(run) - size + 1):
                if self._holds(table, key(run[start : start + size])):
                    streak += 1
                    if size + streak - 1 > best:
                        best, where = size + streak - 1, name
                else:
                    streak = 0
        return best, where


def load_index(folder: Path = INDEX_DIR) -> Index | None:
    files = (folder / PASSAGE_FILE, folder / MANTRA_FILE)
    if not all(path.is_file() for path in files):
        return None
    try:
        import numpy

        return Index(numpy.load(files[0], mmap_mode="r"), numpy.load(files[1], mmap_mode="r"))
    except (ImportError, OSError, ValueError, EOFError):
        return None  # no numpy, or a damaged or empty index: off until it is built again


@dataclass(frozen=True)
class Added:
    name: str
    line: int
    text: str


def added_lines(root: Path, name: str) -> list[Added]:
    """The lines that the commit adds to one file, with their line numbers in the new file."""
    done = subprocess.run(
        ["git", "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", name],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    found: list[Added] = []
    number = 0
    for row in done.stdout.splitlines():
        hunk = _HUNK.match(row)
        if hunk:
            number = int(hunk.group(1))
        elif row.startswith("+") and not row.startswith("+++"):
            found.append(Added(name, number, row[1:]))
            number += 1
    return found


def problems_in(lines: Sequence[Added], index: Index) -> list[str]:
    problems: list[str] = []
    for added in lines:
        worst, where = 0, ""
        for run in runs(added.text):
            words, place = index.longest(run)
            if words > worst:
                worst, where = words, place
        if worst:
            problems.append(
                f"{added.name}: line {added.line} holds {worst} words in a row that stand in "
                f"{where}. Library text must stay in ../vedic-local. Use invented text."
            )
    return problems


def has_indic_run(lines: Sequence[Added]) -> bool:
    return any(len(run) >= MANTRA_WORDS for added in lines for run in runs(added.text))


def commit_problems(root: Path, names: Sequence[str], index: Index | None = None) -> list[str]:
    """What the commit adds that the library holds word for word. Called by the commit hook."""
    lines: list[Added] = []
    for name in names:
        if not name.startswith(SKIP_PREFIXES):
            lines += added_lines(root, name)
    if not has_indic_run(lines):
        return []
    index = index or load_index()
    if index is None:
        print(
            "Note: this commit adds Indic text, and the library text check is off on this "
            "machine: its index is missing or damaged. Build it with: "
            "uv run python scripts/guard_text.py build",
            file=sys.stderr,
        )
        return []
    return problems_in(lines, index)


# ----------------------------------------------------------------------------- the commands


def build(folder: Path = INDEX_DIR) -> int:
    import importlib

    import numpy
    from sqlalchemy import text as sql

    # The scripts stand apart from the package, so its engine is fetched by name.
    database: Any = importlib.import_module("vedic.core.database")

    four, three = array("Q"), array("Q")
    passages = mantras = 0
    with database.get_engine().connect() as conn:
        rows = conn.execution_options(stream_results=True).execute(
            sql("select text from lib.passages")
        )
        for (body,) in rows:
            four.extend(grams(body or "", PASSAGE_WORDS))
            passages += 1
        for body, pada in conn.execute(sql("select text, pada from lib.mantras")):
            for part in (body, pada):
                four.extend(grams(part or "", PASSAGE_WORDS))
                three.extend(grams(part or "", MANTRA_WORDS))
            mantras += 1
    if not passages or not mantras:
        print("The library tables are empty. Load the library first: uv run vedic lib build")
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    passage_keys = numpy.unique(numpy.frombuffer(four, dtype=numpy.uint64))
    mantra_keys = numpy.unique(numpy.frombuffer(three, dtype=numpy.uint64))
    numpy.save(folder / PASSAGE_FILE, passage_keys)
    numpy.save(folder / MANTRA_FILE, mantra_keys)
    meta = {
        "built": datetime.now(UTC).isoformat(timespec="seconds"),
        "passages": passages,
        "mantras": mantras,
        "passage_keys": len(passage_keys),
        "mantra_keys": len(mantra_keys),
    }
    (folder / META_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"Index built from {passages:,} passages and {mantras:,} mantras: "
        f"{len(passage_keys):,} runs of {PASSAGE_WORDS} words, "
        f"{len(mantra_keys):,} runs of {MANTRA_WORDS} mantra words."
    )
    return 0


def status(folder: Path = INDEX_DIR) -> int:
    try:
        raw: Any = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    if load_index(folder) is None or not isinstance(raw, dict):
        print("The index is missing or damaged. The library text check is off for commits here.")
        print("Build it with: uv run python scripts/guard_text.py build")
        return 1
    print(
        f"Index built {raw.get('built')}: {raw.get('passages'):,} passages, "
        f"{raw.get('mantras'):,} mantras."
    )
    return 0


def scan(root: Path = ROOT) -> int:
    """Every tracked file against the index. For a look at what is in Git already."""
    index = load_index()
    if index is None:
        return status()
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, capture_output=True, encoding="utf-8", check=False
    )
    problems: list[str] = []
    for name in filter(None, listed.stdout.split("\0")):
        if name.startswith(SKIP_PREFIXES) or not (root / name).is_file():
            continue
        try:
            rows = (root / name).read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        lines = [Added(name, number, row) for number, row in enumerate(rows, 1)]
        problems += problems_in(lines, index)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} lines hold library text." if problems else "No library text found.")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles are not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="guard_text", description="Library text and Git.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="build the index from the local library")
    commands.add_parser("status", help="is there an index on this machine")
    commands.add_parser("scan", help="check every tracked file")
    args = parser.parse_args(argv[1:])
    if args.command == "build":
        return build()
    if args.command == "scan":
        return scan()
    return status()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
