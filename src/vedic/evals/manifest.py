"""A run's manifest: what it ran on (the lead's audit of 2 Dec, section 1).

A version number in config/pipeline.yaml cannot identify a run. What a run measures is decided
by the code, the packages, every settings file, every prompt, the model of each role, the
library, the keyword builds, the vector collections behind each alias, the search arms that
were really wired, and the settings the services ended up with. A manifest records all of
them, so that:

- two runs can be told apart part by part (`differences`), and
- a stopped run goes on only with what it began with (`vedic eval run --resume`).

It holds names, numbers and hashes only: never library text, never a question, never a key.
It lives in the run's `run.json` under ../vedic-local, outside Git.

    manifest = await build(question_set=..., scope="mini", services=wired, ...)
    changed = differences(earlier, manifest)      # [] when the run may go on
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import platform
import subprocess
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from vedic.core.config import CONFIG_DIR, REPO_ROOT, get_settings
from vedic.core.ids import content_hash

SOURCE_DIR = REPO_ROOT / "src" / "vedic"
LOCK_FILE = REPO_ROOT / "uv.lock"
# The packages a reader looks for first. uv.lock's hash covers every package.
PACKAGES = (
    "anthropic",
    "google-genai",
    "qdrant-client",
    "bm25s",
    "sqlalchemy",
    "pydantic",
    "fastapi",
)
# What Git must hold unchanged for a commit to name what ran.
TRACKED = ("src", "prompts", "config", "uv.lock")
DIRTY_SHOWN = 20
# The parts that decide what a run measures, in the order they are reported. `made`, `git`,
# `dirty`, `python` and `packages` say when and where: the commit of a notes-only change differs
# while the code is the same, and `code` and `packages_lock` cover what they name.
IDENTITY = (
    "code",
    "packages_lock",
    "config",
    "prompts",
    "models",
    "embedding",
    "question_set",
    "scope",
    "corpus",
    "keyword",
    "dense",
    "arms_enabled",
    "arms_wired",
    "settings",
    "approved",
    "mode",
    "may_pay",
    "llm_mode",
)
# A prompt file added or removed between two runs is no difference by itself: the version a
# stage uses is named in the code or in the settings, and those are compared.
ONLY_SHARED_KEYS = frozenset({"prompts"})


class Manifest(BaseModel):
    """What one run ran on. Every field is a name, a number or a hash."""

    model_config = ConfigDict(frozen=True)

    made: str
    git: str
    # Files under src, prompts, config and uv.lock that differ from the commit. With any, the
    # commit alone does not name what ran; `code`, `config` and `prompts` still do.
    dirty: list[str] = Field(default_factory=list)
    code: str  # the code a question passes through (`RUN_CODE`), as on disk
    code_all: str = ""  # every file under src/vedic, as on disk: to read, never compared
    packages_lock: str  # uv.lock: every package and its version
    packages: dict[str, str] = Field(default_factory=dict)
    python: str = ""
    config: dict[str, str] = Field(default_factory=dict)  # settings file -> hash
    prompts: dict[str, str] = Field(default_factory=dict)  # "name/vN" -> hash of its text
    # role -> its model ID, effort, thinking and output limit, as this run had them
    models: dict[str, dict[str, Any]] = Field(default_factory=dict)
    embedding: dict[str, Any] = Field(default_factory=dict)
    question_set: dict[str, Any] = Field(default_factory=dict)  # name, part, n, sha
    scope: str = "none"
    corpus: str | None = None  # session A's fingerprint line of the scope's library
    keyword: dict[str, dict[str, Any]] = Field(default_factory=dict)  # index -> build in use
    dense: dict[str, dict[str, Any]] = Field(default_factory=dict)  # alias -> its collection
    arms_enabled: list[str] = Field(default_factory=list)
    arms_wired: list[str] | None = None
    settings: dict[str, Any] = Field(default_factory=dict)  # what the services ended up with
    approved: dict[str, Any] = Field(default_factory=dict)  # the approved-answer store
    mode: str = "normal"  # the operating mode every question was asked in
    may_pay: bool = True
    llm_mode: str = "live"  # live, record or replay

    def identity(self) -> str:
        """One short hash of everything that decides what the run measures."""
        body = {name: getattr(self, name) for name in IDENTITY}
        return content_hash(json.dumps(body, sort_keys=True, default=str), length=16)


def differences(old: Manifest, new: Manifest) -> list[str]:
    """What differs between two manifests, one plain line per part, with the keys that changed.
    Empty when both runs measured the same thing."""
    lines: list[str] = []
    for name in IDENTITY:
        before, after = getattr(old, name), getattr(new, name)
        if before == after:
            continue
        if isinstance(before, Mapping) and isinstance(after, Mapping):
            keys = (
                set(before) & set(after) if name in ONLY_SHARED_KEYS else set(before) | set(after)
            )
            changed = sorted(key for key in keys if before.get(key) != after.get(key))
            if changed:
                lines.append(f"{name}: {', '.join(str(key) for key in changed)}")
            continue
        lines.append(f"{name}: {_short(before)} then {_short(after)}")
    return lines


def _short(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 60 else text[:57] + "..."


# ---------------------------------------------------------------- the parts


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


# The code a question passes through, under src/vedic: the answer path, search, the gateway,
# the contracts and core, the library's readers and tables, the knowledge readers, the store of
# approved answers, and the two files that build and ask the pipeline for a run. A change in
# any of them changes what a run measures. A change anywhere else (the API's routes, the
# guards, the ops tools, the other eval commands) does not, and must not make a stopped run be
# paid again (the lead, 2 Dec, on session D's read of 0919040).
RUN_CODE = (
    "answer",
    "search",
    "llm",
    "contracts",
    "core",
    "db",
    "library",
    "knowledge",
    "ops/approved.py",
    "api/wiring.py",
    "evals/runner.py",
)


def code_hash(root: Path | None = None, parts: Sequence[str] | None = None) -> str:
    """Python files under src/vedic as they are on disk, with their paths: what runs, whether
    or not it was committed. With `parts`, only those folders and files; else every file."""
    base = root or SOURCE_DIR
    if parts is None:
        files = sorted(base.rglob("*.py"))
    else:
        found: set[Path] = set()
        for part in parts:
            target = base / part
            found.update(target.rglob("*.py") if target.is_dir() else [target])
        files = sorted(path for path in found if path.is_file())
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(base).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def lock_hash(path: Path | None = None) -> str:
    target = path or LOCK_FILE
    return _file_hash(target) if target.is_file() else "none"


def installed(names: Sequence[str] = PACKAGES) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in names:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "not installed"
    return found


# Parts of config/app.yaml that cannot change a run's answer: the daily cap, the rate limits (of
# questions and of reports), the
# logging and retention settings, and the injection filter, which only the API and the index
# loads use (no eval run wires it). They stay out of a run's identity, so a run stopped by the
# cap can go on after the lead has raised it, and the filter's threshold (0.7 since 5 Dec, #168)
# does not read as a change between two runs on the same code (#45's two arms of 5 Dec did).
NOT_AN_ANSWERS = {
    "app.yaml": ("spend", "rate_limits", "report_limits", "logging", "injection_filter")
}


def config_hashes(root: Path | None = None) -> dict[str, str]:
    """Each settings file's hash. Of config/app.yaml only the parts that can change an answer
    count (`NOT_AN_ANSWERS` names the rest); every other file counts whole."""
    found: dict[str, str] = {}
    for path in sorted((root or CONFIG_DIR).glob("*.yaml")):
        left_out = NOT_AN_ANSWERS.get(path.name)
        if not left_out:
            found[path.name] = _file_hash(path)
            continue
        try:
            body = yaml.safe_load(path.read_text(encoding="utf-8"))
            kept = {key: value for key, value in body.items() if key not in left_out}
            text = json.dumps(kept, sort_keys=True, default=str)
            found[path.name] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        except (yaml.YAMLError, AttributeError):  # not a mapping: count the file as it is
            found[path.name] = _file_hash(path)
    return found


def prompt_hashes(root: Path | None = None) -> dict[str, str]:
    """Every prompt file, "name/vN" -> the hash the call log keeps for it."""
    from vedic.llm.prompts import load_prompt, prompts_dir

    base = root or prompts_dir()
    found: dict[str, str] = {}
    for path in sorted(base.glob("*/v*.md")):
        version = path.stem[1:]
        if version.isdigit():
            found[f"{path.parent.name}/{path.stem}"] = load_prompt(
                (path.parent.name, int(version)), base
            ).sha
    return found


@lru_cache(maxsize=4)
def git_state(root: Path | None = None) -> tuple[str, list[str]]:
    """The commit, and the tracked files of `TRACKED` that differ from it. Asked once in a
    process: a run reads it when it starts."""
    base = root or REPO_ROOT

    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", "-c", "core.quotepath=false", *args],
                cwd=base,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout if done.returncode == 0 else None

    commit = (git("rev-parse", "--short=12", "HEAD") or "").strip() or "unknown"
    status = git("status", "--porcelain", "--", *TRACKED)
    if status is None:
        return commit, ["unknown"]
    changed = sorted(line[3:].strip() for line in status.splitlines() if line.strip())
    more = len(changed) - DIRTY_SHOWN
    return commit, changed[:DIRTY_SHOWN] + ([f"and {more} more"] if more > 0 else [])


def roles() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Each role as this process has it, a run's own output limits included, and the embedding
    model. Model IDs come from config/models.yaml and go only into the run's file."""
    from vedic.llm.config import model_book

    book = model_book()
    out: dict[str, dict[str, Any]] = {}
    for name in sorted(book.roles):
        role = book.role(name)
        out[name] = {
            "model": book.claude_model(role).id,
            "effort": role.effort,
            "no_thinking": role.no_thinking,
            "max_tokens": role.max_tokens,
            "batch": role.batch,
        }
    return out, {"model": book.embedding.id, "full_dim": book.embedding.full_dim}


def set_identity(name: str, part: str, questions: Sequence[Any]) -> dict[str, Any]:
    """The set's part a run draws from: how many questions it holds, and one hash of their IDs
    and texts in order. It is the whole part, before any --limit, so a run of the first 80 can
    grow into the run of all of them. The hash names the set without holding a question."""
    digest = hashlib.sha256()
    for question in questions:
        digest.update(f"{question.qid}\x1f{question.question}\x1e".encode())
    return {"name": name, "part": part, "n": len(questions), "sha": digest.hexdigest()[:16]}


def corpus_line(scope: str) -> str:
    """Session A's fingerprint of the scope's library: the passage count and one hash of every
    passage ID. The IDs are hashes of the text, so the same line means the same library."""
    from vedic.core.database import get_engine
    from vedic.library.build import fingerprint

    return fingerprint(get_engine(), "mini" if scope == "mini" else "full")


def keyword_identity(root: Path) -> dict[str, dict[str, Any]]:
    """Each keyword index under `root`, and under its cards folder: the build `current.json`
    names, with that build's own fingerprint and document count (session B's layout,
    `vedic.search.keyword.build_indexes`)."""
    found: dict[str, dict[str, Any]] = {}
    for pointer in sorted(root.glob("kw_*/current.json")) + sorted(
        root.glob("*/kw_*/current.json")
    ):
        home = pointer.parent
        entry: dict[str, Any] = {}
        try:
            entry["build"] = json.loads(pointer.read_text(encoding="utf-8"))["build"]
            kept = json.loads((home / entry["build"] / "manifest.json").read_text(encoding="utf-8"))
            for key in ("fingerprint", "documents", "tokenizer"):
                entry[key] = kept.get(key)
        except (OSError, ValueError, KeyError, TypeError) as error:
            entry["error"] = type(error).__name__
        found[home.relative_to(root).as_posix()] = entry
    return found


def dense_aliases(scope: str) -> list[str]:
    """The aliases session B's build looks for in this scope."""
    from vedic.search.build import dense_alias
    from vedic.search.sets_cards import CARDS, QUESTIONS
    from vedic.search.translations import COLLECTION as TRANSLATIONS

    library: Literal["mini", "full"] = "mini" if scope == "mini" else "full"
    return [
        dense_alias(library),
        *(dense_alias(library, name) for name in (TRANSLATIONS, QUESTIONS, CARDS)),
    ]


async def dense_identity(aliases: Sequence[str], client: Any) -> dict[str, dict[str, Any]]:
    """Each alias that exists -> the collection behind it, its points and its vector size. An
    alias can be moved to another build without any file changing, so the collection's own name
    is what identifies the vectors. A Qdrant that cannot be reached is recorded as such."""
    try:
        behind = {a.alias_name: a.collection_name for a in (await client.get_aliases()).aliases}
        found: dict[str, dict[str, Any]] = {}
        for alias in aliases:
            name = behind.get(alias)
            if name is None:
                if not await client.collection_exists(alias):
                    continue
                name = alias  # a plain collection of that name, with no alias
            info = await client.get_collection(name)
            vectors = info.config.params.vectors
            found[alias] = {
                "collection": name,
                "points": info.points_count,
                "dim": getattr(vectors, "size", None),
            }
        return found
    except Exception as error:  # any failure to reach Qdrant: recorded, never raised
        return {"unreachable": {"error": type(error).__name__}}


def _plain(value: Any) -> Any:
    """A setting as JSON can hold it: models and dataclasses as mappings, the rest by name."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_plain(item) for item in value]
        return sorted(items, key=str) if isinstance(value, (set, frozenset)) else items
    return type(value).__name__


# The switches of session C's `Services` that decide what a visitor sees.
SERVICE_SETTINGS = (
    "support_check",
    "attribution",
    "gap_rule",
    "selector_doubt",
    "selector_failure",
    "unchecked_sentence",
    "deadline_s",
    "named_allocation",
    "family",
    "deep",
    "understand_prompt",
)


def wired_settings(services: Any) -> dict[str, Any]:
    """The settings the wired services ended up with, whatever file or option gave them: the
    support check, the family, the attribution, gap and doubt rules, the deep path, the
    understand and select prompts, the pool settings, and whether a library is wired."""
    out: dict[str, Any] = {
        name: _plain(getattr(services, name))
        for name in SERVICE_SETTINGS
        if hasattr(services, name)
    }
    selector = getattr(services, "selector", None)
    out["select_prompt"] = _plain(getattr(selector, "prompt", None))
    retriever = getattr(services, "retriever", None)
    out["pool"] = _plain(getattr(retriever, "settings", None))
    out["library"] = getattr(services, "library", None) is not None
    if getattr(services, "dictionary", None) is not None:  # C2.5's word lookup, when a run sets it
        out["dictionary"] = True
    if getattr(services, "write_prompt", None) is not None:  # C4.2's writer, when a run sets it
        out["write_prompt"] = _plain(services.write_prompt)
    if getattr(services, "summary", None) is not None:  # D-78's summary on top, when it is on
        out["summary"] = _plain(services.summary)
    if getattr(services, "request_check", None) is not None:  # #222's check, when a run sets it
        from vedic.answer import request_check as checking

        name, version = checking.PROMPT
        out["request_check"] = f"{name}/v{version} x{getattr(checking, 'CALLS', 1)}"
    topic_list = getattr(getattr(services, "topics", None), "topic_list", None)
    if topic_list is not None:  # #361's shortlist, when a run sets it: every topic, every question
        out["topics"] = f"whole_list {topic_list}"
    finder = getattr(services, "find_quoted", None)
    if finder is not None:  # #382's route guard, when a run sets it; C's no_quotes is off
        from vedic.answer.quoted import no_quotes

        if finder is not no_quotes:
            out["find_quoted"] = True
    if getattr(services, "unquote_unfound", False) is True:  # D-77, on in build_services (64a5893)
        out["unquote_unfound"] = True
    return out


def approved_identity(store: Any) -> dict[str, Any]:
    """The approved-answer store a run served from. None: no approved answer is served, as in
    every measured run so far. A store says what it holds through `identity()` when it has
    one: how many answers, and one hash of which."""
    if store is None:
        return {"store": "none"}
    out: dict[str, Any] = {"store": type(store).__name__}
    identity = getattr(store, "identity", None)
    if callable(identity):
        try:
            out.update(_plain(identity()))
        except Exception as error:  # the store is down: recorded, never raised
            out["error"] = type(error).__name__
    return out


async def build(
    *,
    question_set: Mapping[str, Any],
    scope: str,
    invented: bool,
    services: Any = None,
    arms_enabled: Sequence[str] = (),
    arms_wired: Sequence[str] | None = None,
    approved: Any = None,
    mode: str = "normal",
    may_pay: bool = True,
    llm_mode: str = "live",
    qdrant: Any = None,
) -> Manifest:
    """The manifest of a run that is about to start. An invented run has no library, no index
    and no wired service, so those parts stay empty. A part that cannot be read, such as a
    library that is not there, is recorded with the error's class: an unknown part never
    equals a known one, so such a run cannot be mistaken for a like-for-like one."""
    commit, dirty = git_state()
    models, embedding = roles()
    corpus: str | None = None
    keyword: dict[str, dict[str, Any]] = {}
    dense: dict[str, dict[str, Any]] = {}
    if not invented:
        corpus, keyword, dense = await environment(scope, qdrant)
    return Manifest(
        made=datetime.now(UTC).isoformat(timespec="seconds"),
        git=commit,
        dirty=dirty,
        code=code_hash(parts=RUN_CODE),
        code_all=code_hash(),
        packages_lock=lock_hash(),
        packages=installed(),
        python=platform.python_version(),
        config=config_hashes(),
        prompts=prompt_hashes(),
        models=models,
        embedding=embedding,
        question_set=dict(question_set),
        scope="none" if invented else scope,
        corpus=corpus,
        keyword=keyword,
        dense=dense,
        arms_enabled=list(arms_enabled),
        arms_wired=None if arms_wired is None else list(arms_wired),
        settings={} if services is None else wired_settings(services),
        approved=approved_identity(approved),
        mode=mode,
        may_pay=may_pay,
        llm_mode=llm_mode,
    )


async def environment(
    scope: str, qdrant: Any = None
) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """What this laptop holds for a scope: the library's fingerprint line, the keyword builds
    in use, and the vector collection behind each alias. It reads the database, the index
    folder under ../vedic-local and Qdrant's list of collections, and asks no model."""
    try:
        corpus = corpus_line(scope)
    except Exception as error:  # the library is not there
        corpus = f"unknown ({type(error).__name__})"
    keyword = keyword_identity(get_settings().work_dir / "indexes" / scope)
    return corpus, keyword, await _dense(scope, qdrant)


async def _dense(scope: str, qdrant: Any) -> dict[str, dict[str, Any]]:
    """With no client given, one is opened for the question and closed again."""
    aliases = dense_aliases(scope)
    if qdrant is not None:
        return await dense_identity(aliases, qdrant)
    from qdrant_client import AsyncQdrantClient

    client = AsyncQdrantClient(url=get_settings().qdrant_url)
    try:
        return await dense_identity(aliases, client)
    finally:
        await client.close()
