"""Which session owns which path.

Two or three Claude Code sessions work as tabs in one folder on each laptop, so the folder
cannot keep them apart. This map does. The Git hooks use it to refuse a commit that holds
another session's files, and `uv run poe status` uses it to show whose changes are waiting.

The longest matching prefix wins. A path that matches nothing is shared.
"""

from __future__ import annotations

from pathlib import Path

SHARED = "shared"

SESSIONS: dict[str, str] = {
    "A": "Library and knowledge",
    "B": "Search",
    "C": "Answer",
    "D": "Quality and platform",
    "X": "Extra packages",
}

# laptop name, which is also its branch name: the sessions that run there
LAPTOPS: dict[str, tuple[str, ...]] = {
    "data": ("A", "B", "X"),
    "answer": ("C", "D"),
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
)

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
    """The session letter that owns this repo-relative path, or "shared"."""
    name = clean(path)
    best = ""
    owner = SHARED
    for prefix, letter in OWNED:
        if name.startswith(prefix) and len(prefix) > len(best):
            best, owner = prefix, letter
    return owner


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
