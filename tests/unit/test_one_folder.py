"""Two or three sessions share one folder and one branch. These rules keep their work apart."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import laptop
import owners
import pytest

from vedic.cli import check_folder
from vedic.core import config

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"

A_FILE = "src/vedic/library/ingest.py"
A_TEST = "tests/unit/library/test_ingest.py"
B_FILE = "src/vedic/search/fusion.py"
C_FILE = "src/vedic/answer/writer.py"
X_FILE = "web/src/App.tsx"
SHARED_FILE = "pyproject.toml"
UNFINISHED = "def  half_written( :\n"  # a file the other session is in the middle of editing


def _git(cwd: Path, *args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=ok)


def _write(root: Path, name: str, text: str = "VALUE = 1\n") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _last_commit(root: Path) -> tuple[str, list[str]]:
    subject = _git(root, "log", "-1", "--format=%s").stdout.strip()
    files = _git(root, "show", "--name-only", "--format=", "HEAD").stdout.split()
    return subject, sorted(files)


def _not_saved(root: Path) -> str:
    return _git(root, "status", "--porcelain", "--untracked-files=all").stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone with one commit on main, a remote, and real hooks that call the kit's code."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    root = tmp_path / "vedic" / "vedic-chatbot"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "tester@example.com")
    _git(root, "config", "user.name", "Tester")
    _write(root, "README.md", "invented\n")
    _write(root, SHARED_FILE, "[project]\nname = 'invented'\n")

    hooks = root / ".githooks"
    hooks.mkdir()
    python = Path(sys.executable).as_posix()
    script = (SCRIPTS / "laptop.py").as_posix()
    for name in laptop.HOOK_NAMES:
        hook = hooks / name
        # Plain line ends, also on Windows: Git runs hooks with sh, and sh trips over "\r".
        hook.write_text(
            f'#!/bin/sh\nexec "{python}" "{script}" hook {name} "$@"\n',
            encoding="utf-8",
            newline="\n",
        )
        hook.chmod(0o755)

    # The first commit is made before the hooks are turned on, as on the lead's laptop.
    _git(root, "add", "README.md", SHARED_FILE, ".githooks")
    _git(root, "commit", "-q", "-m", "first")
    _git(root, "remote", "add", "origin", str(remote))
    _git(root, "push", "-q", "-u", "origin", "main")
    return root


def _other_laptop(tmp_path: Path, name: str = "other-laptop") -> Path:
    other = tmp_path / name
    _git(tmp_path, "clone", "-q", str(tmp_path / "remote.git"), str(other))
    _git(other, "config", "user.email", "other@example.com")
    _git(other, "config", "user.name", "Other")
    return other


# ----------------------------------------------------------------------------- who owns what


def test_every_path_has_one_owner() -> None:
    assert owners.owner_of(A_FILE) == "A"
    assert owners.owner_of(A_TEST) == "A"  # a test belongs to the session that owns the area
    assert owners.owner_of("tests/integration/search/test_arms.py") == "B"
    assert owners.owner_of(B_FILE) == "B"
    assert owners.owner_of(C_FILE) == "C"
    assert owners.owner_of("src/vedic/llm/gateway.py") == "D"
    assert owners.owner_of(X_FILE) == "X"
    assert owners.owner_of("prompts/understand/v1.md") == "C"
    assert owners.owner_of("prompts/select/v1.md") == "B"  # the longest prefix wins
    assert owners.owner_of("prompts/sets/v1.md") == "A"
    assert owners.owner_of("prompts/judge/v1.md") == "D"
    assert owners.owner_of("docs/tracks/B-search.md") == "B"
    assert owners.owner_of("src\\vedic\\search\\fusion.py") == "B"  # Windows separators
    for shared in (SHARED_FILE, "src/vedic/contracts/models.py", "migrations/versions/2.py"):
        assert owners.owner_of(shared) == owners.SHARED


def test_every_session_and_every_area_is_in_the_map() -> None:
    assert {letter for _, letter in owners.OWNED} == set(owners.SESSIONS)
    packages = {path.name for path in (SCRIPTS.parent / "src" / "vedic").iterdir() if path.is_dir()}
    shared_packages = {"contracts", "core"}
    assert packages - shared_packages - {"__pycache__"} == set(owners.AREAS)
    for sessions in owners.LAPTOPS.values():
        assert set(sessions) <= set(owners.SESSIONS)


def test_shared_config_and_far_prompts_need_the_other_developer() -> None:
    assert owners.needs_approval(SHARED_FILE)
    assert owners.needs_approval("src/vedic/contracts/models.py")
    assert owners.needs_approval("config/pipeline.yaml")  # B edits it, the other developer approves
    assert owners.needs_approval("prompts/sets/v1.md")  # session C reviews every prompt
    assert not owners.needs_approval("prompts/understand/v1.md")  # C's own
    assert not owners.needs_approval("prompts/judge/v1.md")  # D sits beside C
    assert not owners.needs_approval(B_FILE)
    assert not owners.needs_approval("docs/experiments/E03-cards.md")
    assert not owners.needs_approval("tests/unit/test_core.py")


# ----------------------------------------------------------------------------- the laptop


def test_laptop_init_names_the_laptop_and_moves_to_its_branch(repo: Path) -> None:
    assert laptop.init(repo, "data") == 0
    assert _git(repo, "branch", "--show-current").stdout.strip() == "data"
    assert laptop.laptop_of(repo) == "data"
    assert _git(repo, "config", "--get", "core.hooksPath").stdout.strip() == ".githooks"
    assert laptop.init(repo, "data") == 0  # safe to run again
    assert laptop.init(repo, "kitchen") == 2


def test_a_second_setup_of_the_same_laptop_takes_its_branch_from_github(
    repo: Path, tmp_path: Path
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    assert laptop.save(repo, "A1.2 ingest", [], push=True) == 0

    replacement = _other_laptop(tmp_path, "replacement")  # the laptop failed and was set up again
    assert laptop.init(replacement, "data") == 0
    assert (replacement / A_FILE).exists()


def test_doctor_reports_the_laptop_its_branch_and_the_hooks(repo: Path) -> None:
    assert check_folder(repo)[0][0] == "WARN"  # no name yet
    laptop.init(repo, "data")
    checks = check_folder(repo)
    assert checks[0][:2] == ("PASS", "Folder")
    assert checks[1] == ("PASS", "Git hooks", "on")
    _git(repo, "switch", "-q", "main")
    assert check_folder(repo)[0][0] == "FAIL"


# ----------------------------------------------------------------------------- the commit rules


def test_commit_message_must_name_a_session_that_runs_here(repo: Path) -> None:
    laptop.init(repo, "data")
    assert laptop.message_problems(repo, "A1.2 ingest: load files", [A_FILE]) == []
    assert laptop.message_problems(repo, "b1.1: embedder", [B_FILE]) == []
    moved = laptop.message_problems(repo, "X: tidy the page", [X_FILE])
    assert moved and "does not run on the data laptop" in moved[0]  # X is on the Answer laptop
    assert laptop.message_problems(repo, "load files", [A_FILE])  # no session letter
    assert laptop.message_problems(repo, "A small fix", [A_FILE])  # a sentence, not a session
    assert laptop.message_problems(repo, "Add the loader", [A_FILE])
    assert laptop.message_problems(repo, "Merge branch main", [A_FILE])  # not a real merge
    assert laptop.message_problems(repo, 'Revert "A1.2 ingest: load files"', [A_FILE]) == []
    assert laptop.message_problems(repo, 'Revert "A1.2 ingest: load files"', [B_FILE])
    wrong_laptop = laptop.message_problems(repo, "C1.1 understand", [C_FILE])
    assert wrong_laptop and "does not run on the data laptop" in wrong_laptop[0]


def test_a_commit_may_hold_only_its_own_sessions_files(repo: Path) -> None:
    laptop.init(repo, "data")
    assert laptop.message_problems(repo, "A1.2 ingest", [A_FILE, SHARED_FILE]) == []
    problems = laptop.message_problems(repo, "A1.2 ingest", [A_FILE, B_FILE])
    assert any("session B" in line and B_FILE in line for line in problems)


def test_guest_work_in_another_sessions_folder_must_say_so(repo: Path) -> None:
    laptop.init(repo, "answer")  # session X runs on the Answer laptop
    profile = "src/vedic/knowledge/profiles/work7.py"
    assert laptop.message_problems(repo, "X5.1 profiles for work 7", [profile])
    assert laptop.message_problems(repo, "X5.1 for A: profiles for work 7", [profile]) == []
    assert laptop.message_problems(repo, "X5.1 for A: profiles", [profile, B_FILE])  # not B's
    assert laptop.message_problems(repo, "B1.3 for a faster index", [A_FILE])  # a sentence
    assert (
        laptop.message_problems(repo, "X3.1 for D: red-team questions", ["evals/sets/x.jsonl"])
        == []
    )


def test_guard_files_belong_to_the_leads_tab() -> None:
    guard_files = (
        "CLAUDE.md",
        ".claude/settings.json",
        ".githooks/pre-commit",
        ".github/workflows/ci.yml",
        "scripts/laptop.py",
        "docs/WORKFLOW.md",
        "docs/PHASE_PROMPT.md",
        # the tests that guard the hooks, the settings, the checks and the spend cap
        "tests/unit/test_one_folder.py",
        "tests/unit/test_shared_files.py",
        "tests/unit/test_budget.py",
        # Claude Code reads its rules from these names in any folder
        "src/vedic/answer/CLAUDE.md",
        "CLAUDE.local.md",
        "web/.claude/settings.json",
        # Windows treats these as the same files
        "Scripts/laptop.py",
        "claude.md",
        "docs\\workflow.md",
    )
    for guard in guard_files:
        assert owners.owner_of(guard) == owners.LEAD
        assert owners.is_guard(guard)
        assert not owners.needs_approval(guard)  # the lead decides, and tells the other laptop
    not_guard = (SHARED_FILE, "docs/DECISIONS.md", "config/app.yaml", "SETUP.md", C_FILE)
    for other in (*not_guard, "tests/unit/test_core.py", "docs/CLAUDE.md.notes/x.md"):
        assert not owners.is_guard(other)
    assert owners.LEAD in owners.LAPTOPS["answer"]  # the lead sits at the Answer laptop
    assert owners.LEAD not in owners.LAPTOPS["data"]


def test_only_the_leads_tab_saves_a_guard_file(repo: Path) -> None:
    laptop.init(repo, "answer")
    assert laptop.message_problems(repo, "L: phase rules", ["CLAUDE.md", SHARED_FILE]) == []
    refused = laptop.message_problems(repo, "D0.2 hooks", ["scripts/laptop.py"])
    assert any("guard files" in line for line in refused)
    assert any("scripts/laptop.py" in line for line in refused)
    assert laptop.message_problems(repo, "D: for L: hooks", ["scripts/laptop.py"])  # no guest work
    assert laptop.message_problems(repo, "Landing notes", ["CLAUDE.md"])  # a sentence
    both = laptop.message_problems(repo, "C1.1 understand", ["docs/WORKFLOW.md", "infra/x.yml"])
    assert any("guard files" in line for line in both)
    assert any("session D" in line for line in both)  # and the other session's file is named too
    assert laptop.message_problems(repo, "L: tidy", [C_FILE])  # session L leaves C's files alone


def test_the_data_laptop_cannot_save_a_guard_file(repo: Path) -> None:
    laptop.init(repo, "data")
    refused = laptop.message_problems(repo, "A1.1 schema", [A_FILE, ".claude/settings.json"])
    assert any("guard files" in line for line in refused)
    wrong_laptop = laptop.message_problems(repo, "L: rules", ["CLAUDE.md"])
    assert wrong_laptop and "does not run on the data laptop" in wrong_laptop[0]


def test_git_refuses_a_guard_file_from_a_working_session(repo: Path) -> None:
    laptop.init(repo, "answer")
    _write(repo, "CLAUDE.md", "invented rules\n")
    _write(repo, "docs/WORKFLOW.md", "invented workflow\n")
    _write(repo, C_FILE)
    _git(repo, "add", "CLAUDE.md")
    refused = _git(repo, "commit", "-m", "C1.1 understand", "--", "CLAUDE.md", ok=False)
    assert refused.returncode != 0
    assert "guard files" in refused.stdout + refused.stderr

    assert laptop.save(repo, "L: rules for the phase", [], push=False) == 0  # picks L's files
    assert _last_commit(repo) == ("L: rules for the phase", ["CLAUDE.md", "docs/WORKFLOW.md"])
    assert C_FILE in _not_saved(repo)  # session C's work is untouched


def test_a_merge_carries_a_guard_file_only_as_main_brought_it(repo: Path, tmp_path: Path) -> None:
    laptop.init(repo, "answer")
    _write(repo, "README.md", "the answer laptop's line\n")
    laptop.save(repo, "C: readme", ["README.md"], push=False)
    other = _other_laptop(tmp_path)  # main moves on, and brings a guard file
    _write(other, "README.md", "the other laptop's line\n")
    _write(other, "CLAUDE.md", "the rules on main\n")
    _git(other, "add", "CLAUDE.md")
    _git(other, "commit", "-q", "-m", "L: readme and rules", "--", "README.md", "CLAUDE.md")
    _git(other, "push", "-q", "origin", "main")

    assert laptop.sync(repo) == 1  # README.md is in conflict
    _write(repo, "README.md", "both lines, agreed by the two developers\n")
    _write(repo, "CLAUDE.md", "rules that a tab changed in the middle of the merge\n")
    _git(repo, "add", "README.md", "CLAUDE.md")
    refused = _git(repo, "commit", "--no-edit", ok=False)  # a merge commit names no session
    assert refused.returncode != 0
    assert "guard files" in refused.stdout + refused.stderr

    _write(repo, "CLAUDE.md", "the rules on main\n")
    _git(repo, "add", "CLAUDE.md")
    _git(repo, "commit", "--no-edit")  # unchanged from main, so the merge is accepted
    assert (repo / "CLAUDE.md").read_text(encoding="utf-8") == "the rules on main\n"
    assert laptop.sync(repo) == 0


def test_git_refuses_a_mixed_commit_and_accepts_a_commit_by_name(repo: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    _write(repo, B_FILE)
    _git(repo, "add", A_FILE, B_FILE)  # both sessions have staged their work

    mixed = _git(repo, "commit", "-m", "A1.2 ingest", ok=False)
    assert mixed.returncode != 0
    assert "session B" in mixed.stdout + mixed.stderr

    _git(repo, "commit", "-m", "A1.2 ingest", "--", A_FILE)  # session A commits its own file
    assert _last_commit(repo) == ("A1.2 ingest", [A_FILE])
    assert f"A  {B_FILE}" in _not_saved(repo)  # session B's work is untouched and still staged

    no_letter = _git(repo, "commit", "-m", "embedder", "--", B_FILE, ok=False)
    assert no_letter.returncode != 0


def test_commits_only_on_the_laptops_branch_and_never_on_main(repo: Path) -> None:
    assert laptop.branch_problems(repo)  # the laptop has no name yet
    laptop.init(repo, "data")
    assert laptop.branch_problems(repo) == []
    _git(repo, "switch", "-q", "main")
    assert "main" in laptop.branch_problems(repo)[0]
    _write(repo, A_FILE)
    assert laptop.save(repo, "A1.2 ingest", [], push=False) == 1  # save refuses too
    _git(repo, "switch", "-q", "-c", "something-else")
    assert laptop.branch_problems(repo)

    _git(repo, "add", A_FILE)
    refused = _git(repo, "commit", "-m", "A1.2 ingest", "--", A_FILE, ok=False)
    assert refused.returncode != 0


def test_nothing_is_pushed_to_main(repo: Path) -> None:
    assert laptop.push_problems(["refs/heads/data aaa refs/heads/main bbb"])
    assert laptop.push_problems(["refs/heads/data aaa refs/heads/data bbb"]) == []
    assert laptop.push_problems([]) == []

    laptop.init(repo, "data")
    _write(repo, A_FILE)
    assert laptop.save(repo, "A1.2 ingest", [], push=False) == 0
    to_main = _git(repo, "push", "origin", "HEAD:main", ok=False)
    assert to_main.returncode != 0
    assert "not allowed" in to_main.stdout + to_main.stderr
    _git(repo, "push", "-q", "-u", "origin", "HEAD")  # the laptop's own branch is fine
    assert _git(repo, "rev-parse", "origin/data").stdout.strip()


# ----------------------------------------------------------------------------- save


def test_save_commits_one_sessions_files_and_leaves_the_rest(repo: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    _write(repo, A_TEST)
    _write(repo, B_FILE, UNFINISHED)
    _git(repo, "add", B_FILE)  # session B even staged its unfinished file
    _write(repo, SHARED_FILE, "[project]\nname = 'changed'\n")

    assert laptop.save(repo, "A1.2 ingest: load files", [], push=True) == 0
    assert _last_commit(repo) == ("A1.2 ingest: load files", sorted([A_FILE, A_TEST]))
    left = _not_saved(repo)
    assert f"A  {B_FILE}" in left  # untouched, still staged, and it did not block the commit
    assert f" M {SHARED_FILE}" in left  # a shared file is never picked up on its own
    pushed = _git(repo, "rev-parse", "origin/data").stdout.strip()
    assert pushed == _git(repo, "rev-parse", "HEAD").stdout.strip()

    assert laptop.save(repo, "A1.2 ingest: nothing new", [], push=False) == 0
    assert _last_commit(repo)[0] == "A1.2 ingest: load files"  # nothing to save, nothing made


def test_save_takes_a_shared_file_only_by_name(repo: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, SHARED_FILE, "[project]\nname = 'changed'\n")
    _write(repo, B_FILE)
    assert laptop.save(repo, "B: add a package", [SHARED_FILE], push=False) == 0
    assert _last_commit(repo) == ("B: add a package", [SHARED_FILE])
    assert B_FILE in _not_saved(repo)


def test_save_refuses_a_bad_message_another_laptops_session_and_bad_format(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    assert laptop.save(repo, "load files", [], push=False) == 1
    assert laptop.save(repo, "C1.1 writer", [], push=False) == 1
    assert laptop.save(repo, "B1.1 fusion", [A_FILE], push=False) == 1  # A's file under B's name
    _write(repo, A_FILE, "VALUE   =   1\n")
    capsys.readouterr()
    assert laptop.save(repo, "A1.2 ingest", [], push=False) == 1
    assert "format check failed" in capsys.readouterr().out
    assert _last_commit(repo)[0] == "first"


def test_save_records_a_deleted_and_a_renamed_file(repo: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    _write(repo, A_TEST)
    laptop.save(repo, "A1.2 ingest", [], push=False)
    (repo / A_TEST).unlink()
    _git(repo, "mv", A_FILE, "src/vedic/library/loader.py")
    assert laptop.save(repo, "A1.2 ingest: rename the loader", [], push=False) == 0
    assert _not_saved(repo) == ""
    tracked = _git(repo, "ls-files").stdout.split()
    assert "src/vedic/library/loader.py" in tracked
    assert A_FILE not in tracked and A_TEST not in tracked


def test_save_says_so_when_the_push_fails(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    laptop.save(repo, "A1.2 ingest", [], push=True)
    other = _other_laptop(tmp_path)  # stands in for a change made on GitHub itself
    _git(other, "switch", "-q", "-c", "data", "origin/data")
    _write(other, "docs/experiments/note.md", "invented\n")
    _git(other, "add", "docs/experiments/note.md")
    _git(other, "commit", "-q", "-m", "changed on GitHub")
    _git(other, "push", "-q", "origin", "data")

    _write(repo, A_FILE, "VALUE = 2\n")
    capsys.readouterr()
    assert laptop.save(repo, "A1.2 ingest: second step", [], push=True) == 1
    assert "safe on this laptop" in capsys.readouterr().out
    assert _last_commit(repo)[0] == "A1.2 ingest: second step"
    assert laptop.sync(repo) == 0  # the sync takes what GitHub had
    _git(repo, "push", "-q", "origin", "HEAD")


# ----------------------------------------------------------------------------- status and review


def test_status_shows_whose_changes_are_waiting(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    _write(repo, B_FILE)
    _write(repo, C_FILE)
    _write(repo, SHARED_FILE, "[project]\nname = 'changed'\n")
    capsys.readouterr()
    assert laptop.status(repo) == 0
    shown = capsys.readouterr().out
    assert "session A (1)" in shown and "session B (1)" in shown
    assert "C runs on the other laptop" in shown
    assert f"{SHARED_FILE}    (shared file)" in shown


def test_status_says_what_the_next_pull_request_carries(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    _write(repo, B_FILE)
    _write(repo, SHARED_FILE, "[project]\nname = 'changed'\n")
    capsys.readouterr()
    laptop.status(repo)
    assert "needs the other developer's approval: no" in capsys.readouterr().out

    laptop.save(repo, "A1.2 ingest", [], push=False)
    laptop.save(repo, "A: add a package", [SHARED_FILE], push=False)
    laptop.save(repo, "B1.1 fusion", [], push=False)
    capsys.readouterr()
    assert laptop.status(repo) == 0
    shown = capsys.readouterr().out
    assert "commits by session: A 2, B 1" in shown
    assert f"{SHARED_FILE}    (shared file)" in shown
    assert "Not saved yet\n  nothing" in shown


def test_review_shows_one_sessions_commits_for_the_other_tab(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE, "LOADED = 155\n")
    _write(repo, B_FILE, "WEIGHT = 60\n")
    laptop.save(repo, "A1.2 ingest: load files", [], push=False)
    laptop.save(repo, "B1.1 fusion", [], push=False)
    capsys.readouterr()
    assert laptop.review(repo, "a") == 0
    shown = capsys.readouterr().out
    assert "Session A: 1 commits since main" in shown
    assert "A1.2 ingest: load files" in shown and "+LOADED = 155" in shown
    assert "WEIGHT" not in shown  # session B's work is not part of A's review
    assert laptop.review(repo, "x") == 0
    assert "no commits since main" in capsys.readouterr().out
    assert laptop.review(repo, "q") == 2


# ----------------------------------------------------------------------------- sync


def test_sync_waits_until_every_tab_has_saved(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    other = _other_laptop(tmp_path)  # the other laptop's work reaches main
    _write(other, C_FILE)
    _git(other, "add", C_FILE)
    _git(other, "commit", "-q", "-m", "C1.1 writer")
    _git(other, "push", "-q", "origin", "main")

    _write(repo, "README.md", "session B is still editing this\n")
    capsys.readouterr()
    assert laptop.sync(repo) == 1
    assert "README.md" in capsys.readouterr().out
    assert not (repo / C_FILE).exists()  # nothing was merged

    _git(repo, "checkout", "-q", "--", "README.md")
    _write(repo, A_FILE)  # a new file that Git does not track yet does not block
    assert laptop.sync(repo) == 0
    assert (repo / C_FILE).exists()
    assert laptop.sync(repo) == 0  # and running it again changes nothing


def test_sync_makes_a_real_merge_and_the_hooks_accept_it(repo: Path, tmp_path: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, A_FILE)
    laptop.save(repo, "A1.2 ingest", [], push=False)  # this laptop has its own work

    other = _other_laptop(tmp_path)
    _write(other, C_FILE)
    _git(other, "add", C_FILE)
    _git(other, "commit", "-q", "-m", "C1.1 writer")
    _git(other, "push", "-q", "origin", "main")  # and main has moved on

    assert laptop.sync(repo) == 0
    assert (repo / C_FILE).exists() and (repo / A_FILE).exists()
    parents = _git(repo, "rev-list", "--parents", "-n", "1", "HEAD").stdout.split()
    assert len(parents) == 3  # a merge commit: itself and two parents
    assert _last_commit(repo)[0].startswith("Merge ")


def test_sync_stops_on_a_conflict_and_can_be_undone(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    laptop.init(repo, "data")
    _write(repo, "README.md", "the data laptop's line\n")
    laptop.save(repo, "A: readme", ["README.md"], push=False)
    other = _other_laptop(tmp_path)
    _write(other, "README.md", "the answer laptop's line\n")
    _git(other, "commit", "-q", "-m", "C: readme", "--", "README.md")
    _git(other, "push", "-q", "origin", "main")

    assert laptop.undo_sync(repo) == 0  # nothing to take back yet
    capsys.readouterr()
    assert laptop.sync(repo) == 1
    assert "stopped on a conflict" in capsys.readouterr().out
    _write(repo, A_FILE)  # a new file that a tab made in the meantime
    assert laptop.undo_sync(repo) == 0
    assert "taken back" in capsys.readouterr().out
    assert (repo / "README.md").read_text(encoding="utf-8") == "the data laptop's line\n"
    assert (repo / A_FILE).exists()
    assert laptop.save(repo, "A1.2 ingest", [], push=False) == 0  # and the work goes on


def test_a_resolved_conflict_is_committed_through_the_hooks(repo: Path, tmp_path: Path) -> None:
    laptop.init(repo, "data")
    _write(repo, "README.md", "the data laptop's line\n")
    laptop.save(repo, "A: readme", ["README.md"], push=False)
    other = _other_laptop(tmp_path)
    _write(other, "README.md", "the answer laptop's line\n")
    _write(other, C_FILE)
    _git(other, "add", C_FILE)
    _git(other, "commit", "-q", "-m", "C: readme and writer", "--", "README.md", C_FILE)
    _git(other, "push", "-q", "origin", "main")

    assert laptop.sync(repo) == 1
    _write(repo, A_FILE)
    assert laptop.save(repo, "A1.2 ingest", [], push=False) == 1  # nothing is saved mid-merge
    assert laptop.sync(repo) == 1  # and a second sync waits as well
    _write(repo, "README.md", "both lines, agreed by the two developers\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "--no-edit")  # the merge commit carries session C's file too
    assert (repo / C_FILE).exists()
    assert laptop.sync(repo) == 0


# ----------------------------------------------------------------------------- checks and folders


def test_each_session_checks_only_its_own_folders(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(repo, A_FILE)
    _write(repo, A_TEST)
    _write(repo, B_FILE)
    assert owners.owned_paths("A", repo, "src/") == ["src/vedic/library"]
    assert owners.owned_paths("A", repo, "tests/") == ["tests/unit/library"]
    assert owners.owned_paths("B", repo, "tests/") == []
    assert laptop.mine(repo, "X", fix=False) == 0  # no Python folders for the web page
    assert laptop.mine(repo, "Q", fix=False) == 2
    assert "npm" in capsys.readouterr().out
    assert laptop.mine(repo, "L", fix=False) == 0  # the lead's tab runs the full check
    assert "uv run poe check" in capsys.readouterr().out


def test_local_and_secrets_folders_are_found_beside_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VEDIC_HOME", raising=False)
    root = tmp_path / "vedic" / "vedic-chatbot"
    nested = root / "web" / "deep"
    nested.mkdir(parents=True)
    (tmp_path / "vedic" / "vedic-secrets").mkdir()
    assert config.workspace_dir(root) == tmp_path / "vedic"
    assert config.workspace_dir(nested) == tmp_path / "vedic"
    monkeypatch.setenv("VEDIC_HOME", str(root))
    assert config.workspace_dir(nested) == root
