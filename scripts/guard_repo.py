"""Stop library data, large files and keys from entering Git.

Runs in `uv run poe check` and in CI. It looks at every file that is tracked, or that is new
and not ignored. It exits with 1 and lists the problems if it finds any. The pre-commit hook
runs the same checks on the files of one commit, through `check_file`.

    uv run python scripts/guard_repo.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BLOCKED_SUFFIXES = {
    ".xlsx",
    ".xls",
    ".parquet",
    ".npy",
    ".npz",
    ".dump",
    ".snapshot",
    ".sqlite",
    ".db",
    ".pkl",
}
MAX_BYTES = 1_000_000

# Library text is mostly in Indic scripts. A file with a lot of it is probably library text.
INDIC_LIMIT = 3000
INDIC = re.compile(r"[؀-ۿऀ-෿]")
# AI-written test questions, our own topic labels and the old benchmark's column map may hold more.
INDIC_ALLOWED_PREFIXES = ("evals/sets/", "config/taxonomy/", "legacy/c2/")

KEY_PATTERNS = (
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("Google key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("Hugging Face token", re.compile(r"hf_[A-Za-z0-9]{30,}")),
    ("filled secret", re.compile(r"^VEDIC_[A-Z_]*(KEY|TOKEN|PASSWORD)=\S{20,}", re.MULTILINE)),
)

SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache"}


def candidate_files() -> list[Path]:
    """Tracked files plus new files that are not ignored. Falls back to a walk outside Git."""
    try:
        output = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8")
        names = [name for name in output.split("\0") if name]
        return [ROOT / name for name in names if (ROOT / name).is_file()]
    except (subprocess.CalledProcessError, FileNotFoundError):
        return [
            path
            for path in ROOT.rglob("*")
            if path.is_file() and not SKIP_DIRS.intersection(path.relative_to(ROOT).parts)
        ]


def check_file(path: Path, relative: str) -> list[str]:
    problems: list[str] = []
    if path.suffix.lower() in BLOCKED_SUFFIXES:
        problems.append(f"{relative}: data files of type {path.suffix} must stay out of Git")
        return problems
    if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
        problems.append(f"{relative}: env files must stay out of Git")
        return problems

    size = path.stat().st_size
    if size > MAX_BYTES:
        problems.append(f"{relative}: {size:,} bytes is over the {MAX_BYTES:,} byte limit")

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return problems  # binary file: only the type and size checks apply

    for label, pattern in KEY_PATTERNS:
        if pattern.search(text):
            problems.append(f"{relative}: looks like it holds a secret ({label})")

    if not relative.startswith(INDIC_ALLOWED_PREFIXES):
        letters = len(INDIC.findall(text))
        if letters > INDIC_LIMIT:
            problems.append(
                f"{relative}: {letters:,} Indic letters. Library text must stay in ../vedic-local"
            )
    return problems


def main() -> int:
    problems: list[str] = []
    files = candidate_files()
    for path in files:
        problems += check_file(path, path.relative_to(ROOT).as_posix())
    if problems:
        print("Repo guard failed:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"Repo guard passed ({len(files)} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
