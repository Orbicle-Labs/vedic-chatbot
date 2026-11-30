"""The library text check: a commit must not add words that the library holds in a row.

Every Indic word here is an invented syllable group. None is taken from the library.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import guard_text
import laptop
import pytest

# An invented "library": one passage of eight words and one mantra of five.
PASSAGE = "कटप गमल नसद रवज तबय पचन लहक दफस"
MANTRA = "झठड ढणथ धफभ ञङष ळक्षज्ञ"
OTHER = "छखघ जझञ टठड डढण तथद दधन"  # six invented words that are in no library


@pytest.fixture
def index() -> guard_text.Index:
    return guard_text.Index.from_texts([PASSAGE], [MANTRA])


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "tab@example.invalid")
    _git(tmp_path, "config", "user.name", "A tab")
    return tmp_path


def _stage(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    _git(root, "add", "--", name)


def test_punctuation_does_not_end_a_run_and_another_script_does() -> None:
    assert guard_text.runs("कटप, गमल। नसद (रवज)") == [["कटप", "गमल", "नसद", "रवज"]]
    assert guard_text.runs("कटप गमल and नसद रवज") == [["कटप", "गमल"], ["नसद", "रवज"]]
    assert guard_text.runs('value = "कटप गमल"  # a comment') == [["कटप", "गमल"]]
    assert guard_text.runs("no Indic word at all, 123") == []


def test_accents_and_joiners_are_left_out_so_two_copies_of_a_text_agree() -> None:
    plain = "कटप गमल नसद"
    accented = "क॑टप ग॒मल न‍सद"
    assert guard_text.runs(accented) == guard_text.runs(plain)
    assert list(guard_text.grams(accented, 3)) == list(guard_text.grams(plain, 3))


def test_five_words_of_a_passage_are_found_and_four_are_not(index: guard_text.Index) -> None:
    assert index.longest(["गमल", "नसद", "रवज", "तबय", "पचन"]) == (5, "the library")
    assert index.longest(["गमल", "नसद", "रवज", "तबय"]) == (0, "")
    assert index.longest(["कटप", "गमल", "नसद", "रवज", "तबय", "पचन"]) == (6, "the library")
    assert index.longest(OTHER.split()) == (0, "")
    # the same five words in another order are not a quote
    assert index.longest(["नसद", "गमल", "तबय", "रवज", "पचन"]) == (0, "")


def test_three_words_of_a_mantra_are_found_already(index: guard_text.Index) -> None:
    assert index.longest(["ढणथ", "धफभ", "ञङष"]) == (3, "a mantra")
    assert index.longest(["ढणथ", "धफभ"]) == (0, "")
    assert index.longest(MANTRA.split())[0] == 5


def test_a_commit_that_quotes_the_library_is_refused_without_printing_the_words(
    repo: Path, index: guard_text.Index
) -> None:
    quoted = f'first = 1\nexample = "{" ".join(PASSAGE.split()[2:7])}"\nlast = 3\n'
    _stage(repo, "tests/unit/x/test_a.py", quoted)
    _stage(repo, "docs/note.md", f"An invented line: {OTHER}\n")
    problems = guard_text.commit_problems(repo, ["tests/unit/x/test_a.py", "docs/note.md"], index)
    assert len(problems) == 1
    assert problems[0].startswith("tests/unit/x/test_a.py: line 2 holds 5 words in a row")
    assert "vedic-local" in problems[0]
    assert not guard_text._WORD.search(problems[0])  # the found words are never printed


def test_only_added_lines_count_and_the_old_benchmark_folder_is_skipped(
    repo: Path, index: guard_text.Index
) -> None:
    _stage(repo, "notes.md", f"{PASSAGE}\n")
    _git(repo, "commit", "-q", "-m", "an old commit")
    _stage(repo, "notes.md", f"{PASSAGE}\nA new line with no Indic word.\n")
    assert guard_text.commit_problems(repo, ["notes.md"], index) == []  # the old line stays

    _stage(repo, "legacy/c2/columns.md", f"{PASSAGE}\n")
    assert guard_text.commit_problems(repo, ["legacy/c2/columns.md"], index) == []


def test_added_lines_carry_their_line_numbers_in_the_new_file(repo: Path) -> None:
    _stage(repo, "a.txt", "one\ntwo\nthree\n")
    _git(repo, "commit", "-q", "-m", "base")
    _stage(repo, "a.txt", "one\ntwo\nnew after two\nthree\nnew at the end\n")
    assert [(row.line, row.text) for row in guard_text.added_lines(repo, "a.txt")] == [
        (3, "new after two"),
        (5, "new at the end"),
    ]


def test_without_an_index_the_commit_passes_and_the_check_says_it_is_off(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(guard_text, "INDEX_DIR", tmp_path / "no-index")
    monkeypatch.setattr(guard_text, "load_index", lambda folder=None: None)
    _stage(repo, "docs/note.md", f"{PASSAGE}\n")
    assert guard_text.commit_problems(repo, ["docs/note.md"]) == []
    assert "library text check is off" in capsys.readouterr().err

    _stage(repo, "docs/plain.md", "No Indic word here.\n")
    assert guard_text.commit_problems(repo, ["docs/plain.md"]) == []
    assert capsys.readouterr().err == ""  # nothing to check, so nothing to say


def test_the_index_holds_keys_and_no_text(index: guard_text.Index) -> None:
    assert str(index.passages.dtype) == "uint64" and str(index.mantras.dtype) == "uint64"
    assert len(index.passages) == 4 + 1  # the passage's runs of five, and the mantra's
    assert len(index.mantras) == 3


def test_the_commit_hook_asks_the_library_text_check(
    repo: Path, index: guard_text.Index, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard_text, "load_index", lambda folder=None: index)
    _stage(repo, "docs/note.md", "A line.\n" + PASSAGE + "\n")
    problems = laptop.file_problems(repo, ["docs/note.md"])
    assert [p for p in problems if "docs/note.md: line 2 holds 8 words in a row" in p]

    _stage(repo, "docs/fine.md", OTHER + "\n")
    assert laptop.file_problems(repo, ["docs/fine.md"]) == []


def test_the_old_benchmark_files_are_not_checked_and_a_new_set_is(
    repo: Path, index: guard_text.Index
) -> None:
    for name in ("evals/sets/regression360.jsonl", "evals/sets/smoke.jsonl"):
        _stage(repo, name, PASSAGE + "\n")
        assert guard_text.commit_problems(repo, [name], index) == []
    _stage(repo, "evals/sets/another.jsonl", PASSAGE + "\n")
    assert len(guard_text.commit_problems(repo, ["evals/sets/another.jsonl"], index)) == 1


def test_a_damaged_index_counts_as_no_index(tmp_path: Path) -> None:
    for name in (guard_text.PASSAGE_FILE, guard_text.MANTRA_FILE):
        (tmp_path / name).write_bytes(b"not an index")
    assert guard_text.load_index(tmp_path) is None
    for name in (guard_text.PASSAGE_FILE, guard_text.MANTRA_FILE):
        (tmp_path / name).write_bytes(b"")  # an empty file, as a build that was cut off leaves
    assert guard_text.load_index(tmp_path) is None
