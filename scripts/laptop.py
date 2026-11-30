"""One folder, one branch, several Claude Code tabs: the commands and Git hooks that keep it tidy.

Each laptop has one checkout and works on one branch named after the laptop. The sessions on
that laptop are tabs in the same folder. They share the files, the branch and Git's staging
area, so these rules are enforced here and not left to memory:

    uv run poe laptop data          once per laptop: name it, move to its branch, hooks on
    uv run poe status               whose changes are waiting, and what the next pull request holds
    uv run poe mine a               check only session A's files (add --fix to format them first)
    uv run poe save "A1.2 ..."      commit session A's changed files, and only those, then push
    uv run poe review b             session B's commits since main, for the cross-check
    uv run poe sync                 bring main into this laptop's branch. Every tab must have saved
    uv run poe sync --abort         take back a sync that stopped on a conflict

The hooks in .githooks call `laptop.py hook ...`:

    pre-commit    right branch, and format, lint and repo guard on the files in this commit only
    commit-msg    the message names a session, and every file in the commit is that session's.
                  A guard file is session L's, so no working session can save one
    pre-push      nothing is pushed to main
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path

import guard_repo
import guard_text
from owners import LAPTOPS, LEAD, SESSIONS, SHARED, clean, needs_approval, owned_paths, owner_of

MAIN = "main"
HOOKS_DIR = ".githooks"
HOOK_NAMES = ("pre-commit", "commit-msg", "pre-push")
NETWORK_SECONDS = 180  # a fetch or a push that takes longer is waiting for something
TIMED_OUT = 124
PYTEST_FOUND_NO_TESTS = 5

# "A1.2 ingest: ..." or "A: ...". Guest work in another session's folder: "X5.1 for A: ...".
# The lead's tab writes "L: ...". Nobody does guest work in its files, the guard files.
LETTERS = "".join(SESSIONS)
HOSTS = LETTERS.replace(LEAD, "")
MESSAGE = re.compile(
    rf"^([{LETTERS}{LETTERS.lower()}])(?:\d+\.\d+[: ]|:)\s*(?:for ([{HOSTS}]):\s*)?\S"
)
REVERT = re.compile(r'^Revert "(.+)"')
MESSAGE_HELP = (
    "Start the message with your session letter and task, for example:",
    '  uv run poe save "A1.2 ingest: load all 155 files"',
    'For work outside a numbered task, use the letter and a colon: "D: fix a typo".',
    'For files you add to another session\'s folder at its request: "X5.1 for A: ...".',
)
GUARD_HELP = (
    'Leave them out of the commit. Write the change you want under "Needs the lead" in your',
    "phase log, and open an issue with the label to-l.",
)


# ----------------------------------------------------------------------------- git helpers


def run_git(
    root: Path, *args: str, timeout: float | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    command = ["git", "-c", "core.quotepath=false", *args]
    try:
        return subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        why = f"git {args[0]} did not finish in {timeout:.0f} seconds and was stopped."
        return subprocess.CompletedProcess(command, TIMED_OUT, "", why)


def online(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """A fetch or a push. It never waits for a typed password, and it gives up after a while."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return run_git(root, *args, timeout=NETWORK_SECONDS, env=env)


def push_branch(root: Path) -> subprocess.CompletedProcess[str]:
    done = online(root, "push", "-u", "origin", "HEAD")
    if done.returncode not in (0, TIMED_OUT):  # the other tab may have pushed in the same second
        time.sleep(2)
        done = online(root, "push", "-u", "origin", "HEAD")
    return done


def git(root: Path, *args: str) -> str:
    return run_git(root, *args).stdout.strip()


def git_ok(root: Path, *args: str) -> bool:
    return run_git(root, *args).returncode == 0


def git_write(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """A Git command that writes. Another tab may hold Git's lock for a moment, so try again."""
    done = run_git(root, *args)
    for wait in (1, 2, 3, 4):
        if done.returncode == 0 or "index.lock" not in done.stderr:
            break
        time.sleep(wait)
        done = run_git(root, *args)
    return done


def has(root: Path, ref: str) -> bool:
    return git_ok(root, "rev-parse", "-q", "--verify", ref)


def repo_root(start: Path) -> Path:
    top = git(start, "rev-parse", "--show-toplevel")
    if not top:
        raise SystemExit("This folder is not a Git checkout.")
    return Path(top)


def laptop_of(root: Path) -> str | None:
    name = git(root, "config", "--get", "vedic.laptop")
    return name if name in LAPTOPS else None


def uncommitted(root: Path) -> list[tuple[str, str]]:
    """(status, path) for every changed or new file. A rename gives both of its names."""
    out = run_git(root, "status", "--porcelain", "-z", "--untracked-files=all").stdout
    entries = [entry for entry in out.split("\0") if entry]
    found: list[tuple[str, str]] = []
    old_name_of = ""
    for entry in entries:
        if old_name_of:  # the old name of a rename follows its entry, without a status
            found.append((old_name_of, entry))
            old_name_of = ""
            continue
        state, path = entry[:2], entry[3:]
        found.append((state, path))
        if "R" in state or "C" in state:
            old_name_of = state
    return found


def staged(root: Path) -> list[str]:
    """Files in the commit being made. Git points the index at a partial commit when asked."""
    out = run_git(root, "diff", "--cached", "--name-only", "--no-renames", "-z").stdout
    return [name for name in out.split("\0") if name]


def by_owner(paths: Iterable[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for path in paths:
        groups.setdefault(owner_of(path), []).append(path)
    return groups


def parse_message(first_line: str) -> tuple[str, str | None] | None:
    """(session letter, the session it does guest work for) or None when the shape is wrong."""
    found = MESSAGE.match(first_line)
    if not found:
        return None
    return found.group(1).upper(), found.group(2)


def approval_note(path: str, here: tuple[str, ...]) -> str:
    """Why the developer at the other laptop must approve a change to this path, or ""."""
    owner = owner_of(path)
    if here and owner != SHARED and owner not in here:
        return f"session {owner}'s file, and {owner} runs on the other laptop"
    if needs_approval(path):
        if owner == SHARED:
            return "shared file"
        return "session C reviews every prompt" if clean(path).startswith("prompts/") else "config"
    return ""


def label_of(owner: str) -> str:
    return "shared" if owner == SHARED else f"session {owner}"


def merge_in_progress(root: Path) -> bool:
    """True, with advice printed, when a sync stopped on a conflict and is not finished yet."""
    if not has(root, "MERGE_HEAD"):
        return False
    print("A merge is in progress in this folder, from a sync that stopped on a conflict.")
    print("Every tab waits until it is finished. Resolve the files that Git names, then:")
    print("  git add <those files>   and   git commit --no-edit")
    print("Or go back to where you were with: uv run poe sync --abort")
    print("Do not git add your own work until the merge is finished: going back would lose it.")
    return True


# ----------------------------------------------------------------------------- hooks


def branch_problems(root: Path) -> list[str]:
    laptop = laptop_of(root)
    branch = git(root, "branch", "--show-current")
    if laptop is None:
        return ["This laptop has no name yet. Run: uv run poe laptop data   (or answer)"]
    if branch == MAIN:
        return [
            "Commits on main are not allowed. main changes only through a merged pull request.",
            f"This laptop works on the branch {laptop}. Run: git switch {laptop}",
        ]
    if branch != laptop:
        return [f"This laptop works on the branch {laptop}. You are on {branch or 'no branch'}."]
    return []


def file_problems(root: Path, names: list[str]) -> list[str]:
    """Format, lint and repo guard for the files in this commit, and for nothing else."""
    problems: list[str] = []
    present = [name for name in names if (root / name).is_file()]
    for name in present:
        problems += guard_repo.check_file(root / name, name)
    problems += guard_text.commit_problems(root, present)
    python = [name for name in present if name.endswith(".py")]
    if python:
        for label, command in (
            ("format", ["ruff", "format", "--check", "--force-exclude", *python]),
            ("lint", ["ruff", "check", "--force-exclude", "--quiet", *python]),
        ):
            done = subprocess.run(
                [sys.executable, "-m", *command],
                cwd=root,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if done.returncode != 0:
                detail = (done.stdout + done.stderr).strip()
                problems.append(f"{label} check failed:\n{detail}")
    return problems


def merge_problems(root: Path, names: list[str]) -> list[str]:
    """A merge commit names no session. So it may carry a guard file only as main brought it."""
    changed = [
        name
        for name in names
        if owner_of(name) == LEAD
        and git(root, "rev-parse", "-q", "--verify", f":{name}")
        != git(root, "rev-parse", "-q", "--verify", f"MERGE_HEAD:{name}")
    ]
    if not changed:
        return []
    return [
        "This merge holds guard files that are not as the incoming branch has them:",
        *[f"  {name}" for name in changed],
        "A merge may bring a guard file in only unchanged. Take your own change out of it,",
        "or go back with: uv run poe sync --abort",
    ]


def message_problems(root: Path, message: str, names: list[str]) -> list[str]:
    first = next((line for line in message.splitlines() if line and not line.startswith("#")), "")
    if first.startswith("Merge ") and has(root, "MERGE_HEAD"):
        return merge_problems(root, names)
    undone = REVERT.match(first)
    parsed = parse_message(undone.group(1) if undone else first)
    if parsed is None:
        return list(MESSAGE_HELP)
    letter, host = parsed
    laptop = laptop_of(root)
    if laptop and letter not in LAPTOPS[laptop]:
        here = ", ".join(LAPTOPS[laptop])
        return [f"Session {letter} does not run on the {laptop} laptop. Sessions here: {here}."]
    allowed = {letter, host, SHARED}
    foreign = {owner: paths for owner, paths in by_owner(names).items() if owner not in allowed}
    if not foreign:
        return []
    problems: list[str] = []
    guard = foreign.pop(LEAD, [])
    if guard:
        problems.append("This commit holds guard files. Only the lead's tab, session L, saves one:")
        problems += [f"  {path}" for path in guard]
        problems += GUARD_HELP
    if not foreign:
        return problems
    whose = f"session {letter}'s"
    problems.append(f"This commit says it is {whose}, but it holds other sessions' files:")
    for owner, paths in sorted(foreign.items()):
        problems += [f"  session {owner}: {path}" for path in paths]
    asked = sorted(foreign)[0]
    problems += [
        "Save only your own files. This command picks them for you:",
        f'  uv run poe save "{letter}<task> <what changed>"',
        "The other session's files stay as they are.",
        f"Did session {asked} ask you to add this file? Then say so in the message:",
        f'  uv run poe save "{letter}<task> for {asked}: <what changed>" <the files>',
    ]
    return problems


def push_problems(lines: Iterable[str]) -> list[str]:
    for line in lines:
        parts = line.split()
        if len(parts) >= 3 and parts[2] == f"refs/heads/{MAIN}":
            return [
                "Pushes to main are not allowed. main changes only through a merged pull request.",
                "Push this laptop's branch: git push -u origin HEAD",
            ]
    return []


def hook(root: Path, kind: str, args: list[str]) -> int:
    if kind == "pre-commit":
        problems = branch_problems(root) or file_problems(root, staged(root))
    elif kind == "commit-msg":
        message = Path(args[0]).read_text(encoding="utf-8", errors="replace") if args else ""
        problems = message_problems(root, message, staged(root))
    elif kind == "pre-push":
        problems = push_problems(sys.stdin.read().splitlines())
    else:
        print(f"unknown hook: {kind}")
        return 2
    if problems:
        print(f"The {kind} hook refused this:")
        for line in problems:
            print(f"  {line}")
        return 1
    return 0


# ----------------------------------------------------------------------------- commands


def init(root: Path, name: str) -> int:
    if name not in LAPTOPS:
        print(f"Choose the laptop's name from: {', '.join(LAPTOPS)}")
        return 2
    git(root, "config", "vedic.laptop", name)
    git(root, "config", "core.hooksPath", HOOKS_DIR)
    for hook_name in HOOK_NAMES:
        path = root / HOOKS_DIR / hook_name
        if path.exists() and os.name == "posix":
            path.chmod(0o755)

    if git_ok(root, "remote", "get-url", "origin"):
        fetched = online(root, "fetch", "origin")
        if fetched.returncode != 0:
            print("Could not reach GitHub, so the branch is made from what this laptop has:")
            print(f"  {fetched.stderr.strip()}")
    branch = git(root, "branch", "--show-current")
    error = ""
    if branch == name:
        how = "already on it"
    elif has(root, f"refs/heads/{name}"):
        error = run_git(root, "switch", name).stderr
        how = "switched to it"
    elif has(root, f"refs/remotes/origin/{name}"):
        error = run_git(root, "switch", "-c", name, "--track", f"origin/{name}").stderr
        how = "created from the branch on GitHub"
    else:
        base = "origin/main" if has(root, "origin/main") else MAIN
        error = run_git(root, "switch", "-c", name, "--no-track", base).stderr
        how = f"created from {base}"
    if git(root, "branch", "--show-current") != name:
        print(f"Could not switch to the branch {name}:\n{error.strip()}")
        return 1

    sessions = ", ".join(f"{letter} ({SESSIONS[letter]})" for letter in LAPTOPS[name])
    print(f"This is the {name} laptop. Its branch is {name}: {how}.")
    print(f"Sessions here: {sessions}.")
    print("The Git hooks are on.")
    print("\nNext: open this folder in VS Code, open one Claude Code tab per session,")
    print("name each tab with its session letter, and paste the phase prompt from")
    print("docs/PHASE_PROMPT.md into the laptop's lead tab.")
    return 0


def status(root: Path) -> int:
    laptop = laptop_of(root)
    branch = git(root, "branch", "--show-current") or "(no branch)"
    here = LAPTOPS.get(laptop or "", ())
    print(f"Laptop: {laptop or 'not named yet'}    Branch: {branch}")
    print(f"Sessions here: {', '.join(here) or 'unknown until the laptop has a name'}")

    if has(root, "origin/main"):
        counts = git(root, "rev-list", "--left-right", "--count", "origin/main...HEAD").split()
        if len(counts) == 2:
            print(f"Against origin/main: {counts[0]} behind, {counts[1]} ahead")
    if has(root, f"origin/{branch}"):
        ahead = git(root, "rev-list", "--count", f"origin/{branch}..HEAD")
        print(f"Not yet pushed: {ahead} commits")
    else:
        print("Not yet pushed: this branch is not on GitHub yet")

    if has(root, "origin/main"):
        subjects = git(root, "log", "--no-merges", "--format=%s", "origin/main..HEAD").splitlines()
        letters = [parsed[0] for parsed in map(parse_message, subjects) if parsed]
        counts_by = ", ".join(
            f"{letter} {letters.count(letter)}" for letter in sorted(set(letters))
        )
        changed = git(root, "diff", "--name-only", "origin/main...HEAD").splitlines()
        approval = [(name, approval_note(name, here)) for name in changed]
        approval = [(name, note) for name, note in approval if note]
        print("\nSince main (what the next pull request will carry)")
        print(f"  commits by session: {counts_by or 'none'}")
        if approval:
            print("  needs the other developer's approval, because of these files:")
            for name, note in approval:
                print(f"      {name}    ({note})")
        else:
            print("  needs the other developer's approval: no")

    groups = by_owner(path for _, path in uncommitted(root))
    print("\nNot saved yet")
    if not groups:
        print("  nothing")
    for owner in sorted(groups, key=lambda item: (item == SHARED, item)):
        paths = sorted(set(groups[owner]))
        print(f"  {label_of(owner)} ({len(paths)})")
        for path in paths:
            note = approval_note(path, here)
            print(f"      {path}" + (f"    ({note})" if note else ""))

    notes: list[str] = []
    if laptop is None:
        notes.append("Name this laptop first: uv run poe laptop data   (or answer)")
    elif branch != laptop:
        notes.append(f"This laptop should be on the branch {laptop}.")
    if git(root, "config", "--get", "core.hooksPath") != HOOKS_DIR:
        notes.append("The Git hooks are off. Run: uv run poe laptop <name>")
    if notes:
        print("\nNotes")
        for note in notes:
            print(f"  - {note}")
    return 0


def save(root: Path, message: str, files: list[str], push: bool) -> int:
    """Commit one session's files, and only those. Then push the laptop's branch."""
    parsed = parse_message(message)
    problems = branch_problems(root)
    if parsed is None:
        problems = problems or list(MESSAGE_HELP)
    if problems or parsed is None:
        for line in problems:
            print(line)
        return 1
    letter = parsed[0]
    here = LAPTOPS.get(laptop_of(root) or "", ())
    if letter not in here:
        print(f"Session {letter} does not run on this laptop. Sessions here: {', '.join(here)}.")
        return 1
    if merge_in_progress(root):
        return 1

    waiting = uncommitted(root)
    if files:
        names = [clean(name) for name in files]
    else:
        names = sorted({path for _, path in waiting if owner_of(path) == letter})
    if not names:
        print(f"Session {letter} has nothing to save.")
        shared = sorted({path for _, path in waiting if owner_of(path) == SHARED})
        if shared:
            print("Shared files are saved by name, by the session that changed them:")
            print(f'  uv run poe save "{message}" {shared[0]}')
        return 0

    on_disk = [name for name in names if (root / name).exists()]  # a deleted file needs no add
    if on_disk:
        added = git_write(root, "add", "--", *on_disk)
        if added.returncode != 0:
            print((added.stdout + added.stderr).strip())
            return 1
    done = git_write(root, "commit", "-m", message, "--", *names)
    if done.returncode != 0:
        print((done.stdout + done.stderr).strip())
        print("\nNothing was committed.")
        return 1
    print(git(root, "log", "-1", "--format=Saved %h  %s"))
    for line in git(root, "show", "--name-status", "--format=", "HEAD").splitlines():
        print(f"    {line}")

    if not push or not git_ok(root, "remote", "get-url", "origin"):
        return 0
    pushed = push_branch(root)
    if pushed.returncode != 0:
        print("\nThe commit is safe on this laptop, but the push did not go through:")
        print(pushed.stderr.strip())
        print("Ask the developer to run this in a terminal: git push -u origin HEAD")
        print("Git may be waiting for a GitHub sign-in there.")
        print("If GitHub has commits this laptop lacks, the fix is a sync.")
        return 1
    print(f"Pushed to origin/{git(root, 'branch', '--show-current')}.")
    return 0


def review(root: Path, letter: str) -> int:
    """One session's commits since main and what they changed, for the other tab's cross-check."""
    letter = letter.upper()
    if letter not in SESSIONS:
        print(f"Choose a session letter from: {', '.join(SESSIONS)}")
        return 2
    if not has(root, "origin/main"):
        print("origin/main was not found. Run: git fetch origin")
        return 1
    here = LAPTOPS.get(laptop_of(root) or "", ())
    log = git(root, "log", "--no-merges", "--format=%H%x09%s", "origin/main..HEAD").splitlines()
    commits = []
    for line in log:
        sha, _, subject = line.partition("\t")
        parsed = parse_message(subject)
        if parsed and parsed[0] == letter:
            commits.append((sha, subject))
    if not commits:
        print(f"Session {letter} has no commits since main.")
        return 0

    files: set[str] = set()
    for sha, _ in commits:
        files.update(git(root, "show", "--name-only", "--format=", sha).splitlines())
    print(f"Session {letter}: {len(commits)} commits since main")
    for sha, subject in reversed(commits):
        print(f"  {sha[:8]}  {subject}")
    print("\nFiles")
    for name in sorted(files):
        note = approval_note(name, here)
        print(f"  {label_of(owner_of(name)):<10} {name}" + (f"    ({note})" if note else ""))
    print("\nWhat changed in these files since main\n")
    print(run_git(root, "diff", "origin/main...HEAD", "--", *sorted(files)).stdout)
    return 0


def sync(root: Path) -> int:
    laptop = laptop_of(root)
    branch = git(root, "branch", "--show-current")
    if laptop is None or branch != laptop:
        print(f"Sync runs on the laptop's own branch. Laptop: {laptop}, branch: {branch}.")
        return 1
    if merge_in_progress(root):
        return 1
    waiting = [(state, path) for state, path in uncommitted(root) if state != "??"]
    if waiting:
        print("Sync needs every tab to have saved its work. These changes are still open:")
        for owner, paths in sorted(by_owner(path for _, path in waiting).items()):
            print(f"  {label_of(owner)}: {', '.join(sorted(set(paths)))}")
        print("Ask each tab to save its own files, then run sync again.")
        return 1

    fetched = online(root, "fetch", "origin")
    if fetched.returncode != 0:
        print("Could not reach GitHub, so nothing was changed:")
        print(f"  {fetched.stderr.strip()}")
        print("Ask the developer to run this in a terminal: git fetch origin")
        return 1
    if not has(root, "origin/main"):
        print("origin/main was not found. Is the remote set?")
        return 1
    before = git(root, "rev-parse", "HEAD")
    sources = ["origin/main"]
    if has(root, f"origin/{branch}"):
        sources.insert(0, f"origin/{branch}")  # something was added to this branch on GitHub
    for source in sources:
        if git_ok(root, "merge-base", "--is-ancestor", source, "HEAD"):
            continue
        done = git_write(root, "merge", "--no-edit", source)
        if done.returncode == 0:
            continue
        print((done.stdout + done.stderr).strip())
        if has(root, "MERGE_HEAD"):
            print(f"\nThe merge of {source} stopped on a conflict. Every tab stops now.")
            print("Resolve the files Git names. The session that owns a file resolves it.")
            print("For a shared file, the two developers decide what it should say.")
            print("Then: git add <those files> and git commit --no-edit")
            print("Or go back to where you were with: uv run poe sync --abort")
            print("Do not git add your own work until then: going back would lose it.")
        else:
            print(f"\nGit did not start the merge of {source}. Fix what it names, then sync again.")
        return 1
    after = git(root, "rev-parse", "HEAD")
    if before == after:
        print("Already up to date with main.")
        return 0
    changed = git(root, "diff", "--name-only", before, after).splitlines()
    if changed:
        print(f"main is in. {len(changed)} files changed.")
    else:
        print("main is in. No file changed: this laptop's merged work is now the tip of main.")
    if "uv.lock" in changed:
        print("uv.lock changed. Installing packages (uv sync).")
        env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
        subprocess.run(["uv", "sync"], cwd=root, env=env, check=False)
    if any(name.startswith("migrations/versions/") for name in changed):
        print("A migration arrived. Apply it with: uv run poe migrate")
    if any(name.startswith("web/package") for name in changed):
        print("The web packages changed. In web/, run: npm install")
    if push_branch(root).returncode == 0:
        print(f"Pushed to origin/{branch}.")
    else:
        print("The push did not go through. Run in a terminal: git push -u origin HEAD")
    if changed:
        print("Tell every tab that main is in.")
    return 0


def undo_sync(root: Path) -> int:
    """Take back a sync that stopped on a conflict. The folder returns to where it was."""
    if not has(root, "MERGE_HEAD"):
        print("No merge is in progress, so there is nothing to take back.")
        return 0
    done = git_write(root, "merge", "--abort")
    if done.returncode != 0:
        print((done.stdout + done.stderr).strip())
        print("\nThe merge is still in progress. Tell the developer.")
        return 1
    print("The merge was taken back. The folder is where it was before the sync.")
    print("main is not in yet. The conflict waits for the owner of the file, or for the lead.")
    return 0


def mine(root: Path, letter: str, fix: bool) -> int:
    letter = letter.upper()
    if letter not in SESSIONS:
        print(f"Choose a session letter from: {', '.join(SESSIONS)}")
        return 2
    sources = owned_paths(letter, root, "src/")
    tests = owned_paths(letter, root, "tests/")
    if not sources and not tests:
        hint = "For the web page, use npm in web/."
        if letter == LEAD:
            hint = "Its guard files are checked by: uv run poe check"
        print(f"Session {letter} has no Python folders yet. {hint}")
        return 0

    steps: list[tuple[str, list[str]]] = []
    if fix:
        steps += [
            ("format", ["ruff", "format", *sources, *tests]),
            ("fix lint", ["ruff", "check", "--fix", *sources, *tests]),
        ]
    steps += [
        ("format check", ["ruff", "format", "--check", *sources, *tests]),
        ("lint", ["ruff", "check", *sources, *tests]),
    ]
    cache = f"session-{letter.lower()}"  # two tabs may check at the same moment
    if sources:
        mypy = ["mypy", "--follow-imports=silent", f"--cache-dir=.mypy_cache/{cache}", *sources]
        steps.append(("types", mypy))
    if tests:
        steps.append(("tests", ["pytest", "-o", f"cache_dir=.pytest_cache/{cache}", *tests]))

    failed: list[str] = []
    no_tests = not tests
    for label, command in steps:
        print(f"--- session {letter}: {label}", flush=True)
        code = subprocess.run([sys.executable, "-m", *command], cwd=root, check=False).returncode
        if label == "tests" and code == PYTEST_FOUND_NO_TESTS:
            no_tests = True
        elif code != 0:
            failed.append(label)
    if no_tests:
        print(f"Session {letter} has no tests yet. A task is done only with its tests.")
    if failed:
        print(f"\nSession {letter}: failed: {', '.join(failed)}")
        return 1
    passed = "format, lint and types pass" if no_tests else "all its own checks pass"
    print(f"\nSession {letter}: {passed}.")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles are not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="laptop", description="One folder, several sessions.")
    commands = parser.add_subparsers(dest="command", required=True)
    init_parser = commands.add_parser("init", help="name this laptop: data, answer or extra")
    init_parser.add_argument("name")
    commands.add_parser("status", help="whose changes are waiting")
    sync_parser = commands.add_parser("sync", help="bring main into this laptop's branch")
    sync_parser.add_argument(
        "--abort", action="store_true", help="take back a sync that stopped on a conflict"
    )
    mine_parser = commands.add_parser("mine", help="check one session's own files")
    mine_parser.add_argument("letter")
    mine_parser.add_argument("--fix", action="store_true", help="format and fix lint first")
    save_parser = commands.add_parser("save", help="commit one session's files, then push")
    save_parser.add_argument("message", help='for example "A1.2 ingest: load all 155 files"')
    save_parser.add_argument("files", nargs="*", help="only these files. Needed for shared files")
    save_parser.add_argument("--no-push", action="store_true", help="commit without pushing")
    review_parser = commands.add_parser("review", help="one session's commits since main")
    review_parser.add_argument("letter")
    hook_parser = commands.add_parser("hook", help="called by the Git hooks")
    hook_parser.add_argument("kind")
    hook_parser.add_argument("args", nargs="*")
    args = parser.parse_args(argv[1:])

    root = repo_root(Path.cwd())
    if args.command == "init":
        return init(root, args.name.lower())
    if args.command == "status":
        return status(root)
    if args.command == "sync":
        return undo_sync(root) if args.abort else sync(root)
    if args.command == "mine":
        return mine(root, args.letter, args.fix)
    if args.command == "save":
        return save(root, args.message, args.files, push=not args.no_push)
    if args.command == "review":
        return review(root, args.letter)
    return hook(root, args.kind, args.args)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
