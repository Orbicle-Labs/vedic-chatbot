"""Which session owns which path.

Two or three Claude Code sessions work as tabs in one folder on each laptop, so the folder
cannot keep them apart. This map does. The Git hooks use it to refuse a commit that holds
another session's files, and `uv run poe status` uses it to show whose changes are waiting.

Session L is the lead's own tab, on the Answer laptop. It owns the guard files: the rules,
the hooks and the checks. So the same hook that keeps two sessions apart also refuses a guard
file from every working session, on both laptops.

The longest matching prefix wins. A path that matches nothing is shared.
"""

from __future__ import annotations

from pathlib import Path

SHARED = "shared"
LEAD = "L"

SESSIONS: dict[str, str] = {
    "A": "Library and knowledge",
    "B": "Search",
    "C": "Answer",
    "D": "Quality and platform",
    "X": "Extra packages",
    LEAD: "The lead's tab, named Brain",
}

# laptop name, which is also its branch name: the sessions that run there
LAPTOPS: dict[str, tuple[str, ...]] = {
    "data": ("A", "B", "X"),
    "answer": ("C", "D", LEAD),
    "extra": ("X",),
}

# A Python area is three folders that go together: the package, its unit tests and its
# integration tests. tests/unit/search/ belongs to the session that owns src/vedic/search/.
AREAS: dict[str, str] = {
    "library": "A",
    "knowledge": "A",
    "db": "A",
    "search": "B",
    "answer": "C",
    "llm": "D",
    "api": "D",
    "guard": "D",
    "ops": "D",
    "evals": "D",
}
AREA_ROOTS = ("src/vedic", "tests/unit", "tests/integration")

OTHER: tuple[tuple[str, str], ...] = (
    # A. Library and knowledge
    ("config/tables.yaml", "A"),
    ("config/taxonomy/", "A"),
    ("prompts/sets/", "A"),
    ("prompts/cards/", "A"),
    ("prompts/topic_list/", "A"),
    ("docs/tracks/A-library.md", "A"),
    # B. Search
    ("config/pipeline.yaml", "B"),
    ("prompts/select/", "B"),
    ("docs/tracks/B-search.md", "B"),
    # C. Answer. Every prompt that is not named above or below is C's
    ("prompts/", "C"),
    ("docs/tracks/C-answer.md", "C"),
    # D. Quality and platform
    ("evals/", "D"),
    ("infra/", "D"),
    ("config/models.yaml", "D"),
    ("config/app.yaml", "D"),
    ("prompts/judge/", "D"),
    ("docs/tracks/D-quality-platform.md", "D"),
    # X. Extra packages
    ("web/", "X"),
    ("docs/tracks/E-extras.md", "X"),
    # L. The lead's tab. These are the guard files. Only session L saves them
    ("CLAUDE.md", LEAD),
    (".claude/", LEAD),
    (".githooks/", LEAD),
    (".github/", LEAD),
    ("scripts/", LEAD),
    ("docs/WORKFLOW.md", LEAD),
    ("docs/PHASE_PROMPT.md", LEAD),
    ("docs/tracks/L-lead.md", LEAD),
    # The tests that guard the hooks, the settings, the checks and the spend cap
    ("tests/unit/test_one_folder.py", LEAD),
    ("tests/unit/test_shared_files.py", LEAD),
    ("tests/unit/test_budget.py", LEAD),
)

# Claude Code reads its rules from these names in any folder, so they are guard files anywhere.
GUARD_NAMES: tuple[str, ...] = ("claude.md", "claude.local.md")
GUARD_FOLDER = "/.claude/"

OWNED: tuple[tuple[str, str], ...] = (
    tuple((f"{base}/{area}/", letter) for area, letter in AREAS.items() for base in AREA_ROOTS)
    + OTHER
)

# Shared paths that any session may change without the other developer's approval.
FREE_SHARED: tuple[str, ...] = ("docs/experiments/", "tests/")
# Session C reviews every prompt. A and B sit at the other laptop, so their prompts need a yes.
PROMPT_WRITERS_ON_THE_OTHER_LAPTOP = ("A", "B")


def clean(path: str) -> str:
    return path.replace("\\", "/")


def owner_of(path: str) -> str:
    """The session letter that owns this repo-relative path, or "shared".

    Letter case is ignored, because Windows treats Scripts/ and scripts/ as one folder.
    """
    name = clean(path).lower()
    if name.rsplit("/", 1)[-1] in GUARD_NAMES or GUARD_FOLDER in f"/{name}":
        return LEAD
    best = ""
    owner = SHARED
    for prefix, letter in OWNED:
        if name.startswith(prefix.lower()) and len(prefix) > len(best):
            best, owner = prefix, letter
    return owner


def is_guard(path: str) -> bool:
    """True for a guard file. Only the lead's tab, session L, saves one."""
    return owner_of(path) == LEAD


def needs_approval(path: str) -> bool:
    """True when the developer at the other laptop must approve a change to this path."""
    name = clean(path)
    owner = owner_of(name)
    if name.startswith("config/"):
        return True
    if name.startswith("prompts/"):
        return owner in PROMPT_WRITERS_ON_THE_OTHER_LAPTOP
    return owner == SHARED and not name.startswith(FREE_SHARED)


def owned_paths(letter: str, root: Path, under: str) -> list[str]:
    """This session's folders below `under` ("src/" or "tests/") that exist on disk."""
    found = [prefix for prefix, owner in OWNED if owner == letter and prefix.startswith(under)]
    return [prefix.rstrip("/") for prefix in found if (root / prefix).is_dir()]
