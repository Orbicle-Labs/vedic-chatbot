"""Readiness: can this process answer a question now? (the lead's audit of 2 Dec, section 5.5)

    GET /healthz    the process is up. Nothing more: it answers the same with no pipeline
                    wired and with its database gone
    GET /readyz     POST /v1/ask can do its work, and what it would do it with

`/readyz` answers 200 when a question can be served and 503 when it cannot. Its body names,
for an operator and for a proxy's health check, each thing a question needs:

    pipeline   wired at start for a scope (VEDIC_API_SCOPE), or not
    database   reached within two seconds, or not: the library, the mode and the audit row
    arms       the search arms wired, and those config/pipeline.yaml enables that were not.
               Without the exact and the keyword arm no question can be searched
    search     dense when a dense arm was wired, or lexical_fallback when a dense arm is
               enabled and none was wired: the service then answers from exact and keyword
               search alone, and says so here. A dense arm missing beside one that was wired
               is named among the problems, and the search stays dense
    mode       the operating mode a question gets now, and whether the daily cap is reached

Ready and degraded are different. A service in lexical fallback, in a restricted mode or
past its cap still answers as that state promises, so it is ready, with status `degraded` and
the reason among `problems`. Only `off` is not ready: every question is refused then.

The body holds names and states only: no path, no address, no key, no text.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import sqlalchemy as sa
import structlog

from vedic import __version__
from vedic.core.config import load_config

log = structlog.get_logger("vedic.api")

# Without these a question cannot be searched at all: the exact arm reads a named or pasted
# mantra, the keyword arm everything else when no vector answers.
REQUIRED_ARMS = ("exact_mantra", "kw_passage")
DB_TIMEOUT_S = 2.0


def database_ok() -> None:
    """One trivial query on the service's own engine. Raises when the database is not there."""
    from vedic.core.database import get_engine

    with get_engine().connect() as conn:
        conn.execute(sa.text("select 1"))


def enabled_arms(pipeline: Mapping[str, Any] | None = None) -> list[str]:
    """The search arms config/pipeline.yaml turns on, in its order."""
    config = load_config("pipeline") if pipeline is None else pipeline
    return [name for name, arm in config["arms"].items() if arm.get("enabled")]


async def _database(ping: Callable[[], None], timeout_s: float) -> str:
    """ok, unreachable or timeout. In a worker thread, so a database that hangs holds up
    neither this answer nor any question being served."""
    try:
        await asyncio.wait_for(asyncio.to_thread(ping), timeout=timeout_s)
    except TimeoutError:
        return "timeout"
    except Exception as error:  # the class goes to the log, never the message
        log.warning("readiness_database", error=type(error).__name__)
        return "unreachable"
    return "ok"


async def _mode(reader: Any) -> tuple[str, bool]:
    """The mode a question gets now and whether the cap is reached. A reader that fails is
    the safe side, as the reader itself would give: approved_only."""
    try:
        mode = str(await asyncio.to_thread(reader))
    except Exception as error:
        log.warning("readiness_mode", error=type(error).__name__)
        return "approved_only", False
    return mode, bool(getattr(reader, "capped", False))


async def check(
    state: Any,
    *,
    enabled: Sequence[str] | None = None,
    timeout_s: float = DB_TIMEOUT_S,
) -> dict[str, Any]:
    """What `/readyz` answers, from the app's own state: its pipeline, what was wired at
    start (`state.wired`), its database check (`state.db_ping`) and its mode reader."""
    wired: Mapping[str, Any] = getattr(state, "wired", None) or {}
    has_pipeline = getattr(state, "pipeline", None) is not None
    arms = list(wired.get("arms") or [])
    turned_on = list(enabled) if enabled is not None else enabled_arms()
    missing = [arm for arm in turned_on if arm not in arms]
    database = await _database(getattr(state, "db_ping", database_ok), timeout_s)
    mode, capped = await _mode(state.mode)

    problems: list[str] = []
    if not has_pipeline:
        problems.append("pipeline_not_wired")
    if database != "ok":
        problems.append(f"database_{database}")
    lacking = [arm for arm in REQUIRED_ARMS if has_pipeline and arm not in arms]
    problems += [f"arm_missing:{arm}" for arm in lacking]
    if mode == "off":
        problems.append("mode_off")
    ready = not problems

    # A dense arm that answers makes the search dense, even when another dense arm is missing:
    # the full library has dense_passage and no sets for dense_question (#38), and its answers
    # use vectors. The missing arm is still named among the problems. Lexical fallback is only
    # when a dense arm is turned on and none was wired, so no vector answers at all.
    dense_off = [arm for arm in missing if arm.startswith("dense")]
    if not has_pipeline or lacking:
        search = "none"
    elif _dense(arms):
        search = "dense"
    else:
        search = "lexical_fallback" if dense_off else "lexical"
    # With no pipeline, no arm is wired: that is one problem, said once, not one line an arm.
    notes = [f"arm_not_wired:{arm}" for arm in missing if has_pipeline and arm not in REQUIRED_ARMS]
    if mode in ("approved_only", "passages_only"):
        notes.append(f"mode_{mode}")
    if capped:
        notes.append("daily_cap_reached")
    status = "not_ready" if not ready else "degraded" if notes else "ready"
    return {
        "ready": ready,
        "status": status,
        "version": __version__,
        "pipeline": has_pipeline,
        "scope": wired.get("scope"),
        "database": database,
        "mode": mode,
        "may_pay": not capped,
        "arms": {"wired": arms, "enabled": turned_on, "missing": missing},
        "search": search,
        "guard": _guard(),
        "problems": [*problems, *notes],
    }


def _guard() -> dict[str, Any]:
    """The content guard's own word on itself (vedic.guard.content, audit 5.1): which guard,
    and whether it can check. Shown, and not yet a reason for "not ready": until the lead
    decides #168 the guard is absent and blocks nothing, and a service that waited for it
    would never be ready."""
    from vedic.guard.content import readiness

    state = readiness()
    return {"ready": state.ready, "guard": state.guard, "detail": state.detail}


def _dense(arms: Sequence[str]) -> bool:
    return any(arm.startswith("dense") for arm in arms)
