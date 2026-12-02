"""The nightly run and its morning report (task D3.1).

Each night, on this laptop until the server exists (#46), `vedic eval nightly` runs:

    smoke on mini      session C's pipeline, live: the measures and the cost (the paid step)
    exact-v0 on full   the answers by code, no model: each kind against its target
    the gate           twenty invented questions replayed from tests/fixtures/gate, no model

The morning report lists first what needs a look: a step that failed, a gate outcome that
changed, a kind below its target, a wrong reference or an inexact quote, and a measure that is
really lower than the night before. Then each step's numbers, and tonight's smoke run against
the last night's, question by question. It holds numbers and IDs only and is written to
../vedic-local/reports/d/nightly/<date>.md. infra/nightly.ps1 is what a scheduler calls.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from vedic.core.config import get_settings
from vedic.evals.manifest import differences
from vedic.evals.runner import SEARCH_MEASURES, Comparison, RunInfo, run_state

PREFIX = "nightly-"
SMOKE_MEASURES = (
    "n_questions",
    *SEARCH_MEASURES,
    "wrong_references",
    "inexact_quotes",
    "supported_sentences",
    "p50_first_sentence_s",
    "p95_first_sentence_s",
    "usd_per_question",
    "errors",
)
MUST_BE_ZERO = ("wrong_references", "inexact_quotes", "errors")


def report_dir() -> Path:
    return get_settings().local_dir / "reports" / "d" / "nightly"


@contextmanager
def env(values: Mapping[str, str]) -> Iterator[None]:
    """Set environment values for a block and put the old ones back, so the gate's replay
    mode never reaches a step after it."""
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


def previous_run(runs: Path, tonight: str) -> str | None:
    """The newest earlier nightly run that finished, or None on the first night. Finished is
    what `run_state` reads from the run's own state and traces, and a summary must be there to
    compare with: a night that stopped at its ceiling left a summary too, and is no base."""
    earlier = sorted(
        p.name
        for p in runs.glob(f"{PREFIX}*")
        if p.is_dir()
        and p.name < tonight
        and (p / "summary.json").is_file()
        and run_state(p) == "completed"
    )
    return earlier[-1] if earlier else None


def needs_a_look(
    smoke: Mapping[str, Any] | None,
    compared: Sequence[Comparison] | None,
    exact_kinds: Mapping[str, Mapping[str, Any]] | None,
    gate_lines: Sequence[str] | None,
    failed: Sequence[str],
) -> list[str]:
    """What a person should read first. Empty on a quiet night."""
    look = list(failed)
    if gate_lines:
        look.append(f"the gate: {len(gate_lines)} outcomes changed or broke")
    for kind, values in (exact_kinds or {}).items():
        if values.get("met") is False:
            look.append(f"exact-v0 {kind}: {values.get('share')} is below its target")
    for name in MUST_BE_ZERO:
        value = (smoke or {}).get(name)
        if value:
            look.append(f"smoke {name}: {value}")
    for c in compared or ():
        if c.real and c.new_loses > c.new_wins:
            look.append(
                f"smoke {c.measure}: down from {c.base_share} to {c.new_share} "
                f"({c.new_loses} lost, {c.new_wins} gained, p {c.p_value})"
            )
    return look


def morning_report(
    day: str,
    *,
    smoke: Mapping[str, Any] | None,
    compared: Sequence[Comparison] | None,
    previous: str | None,
    exact_kinds: Mapping[str, Mapping[str, Any]] | None,
    gate_lines: Sequence[str] | None,
    notes: Sequence[str] = (),
    failed: Sequence[str] = (),
) -> str:
    """The report as Markdown: numbers and IDs only."""
    look = needs_a_look(smoke, compared, exact_kinds, gate_lines, failed)
    out = [f"# Nightly run, {day}", "", "## Needs a look", ""]
    out += [f"- {line}" for line in look] or ["Nothing: a quiet night."]
    if notes:
        out += ["", "## Notes", ""]
        out += [f"- {note}" for note in notes]
    out += ["", "## smoke on mini, live", ""]
    if smoke is None:
        out.append("Not run.")
    else:
        arms = smoke.get("arms")
        out += [f"Search arms wired: {', '.join(arms) if arms else 'none reported'}", ""]
        out += ["| measure | tonight |", "|---|---|"]
        out += [f"| {name} | {smoke.get(name)} |" for name in SMOKE_MEASURES]
        if compared:
            out += ["", f"Against {previous}, question by question:", ""]
            out += [
                "| measure | before | tonight | gained | lost | p |",
                "|---|---|---|---|---|---|",
            ]
            out += [
                f"| {c.measure} | {c.base_share} | {c.new_share} | {c.new_wins} | "
                f"{c.new_loses} | {c.p_value}{' real' if c.real else ''} |"
                for c in compared
            ]
        elif previous is None:
            out += ["", "The first nightly run: nothing to compare with yet."]
    out += ["", "## exact-v0 on full, no model", ""]
    if not exact_kinds:
        out.append("Not run.")
    else:
        out += ["| kind | checked | share | target | met |", "|---|---|---|---|---|"]
        out += [
            f"| {kind} | {v.get('checked')} of {v.get('n')} | {v.get('share')} | "
            f"{v.get('target')} | {v.get('met')} |"
            for kind, v in exact_kinds.items()
        ]
    out += ["", "## The gate, replayed, no model", ""]
    if gate_lines is None:
        out.append("Not run.")
    elif not gate_lines:
        out.append("Passed: every outcome as kept.")
    else:
        out += [f"- {line}" for line in gate_lines]
    return "\n".join(out) + "\n"


def run_notes(base: RunInfo, new: RunInfo) -> list[str]:
    """What changed between two nights' runs besides the answers: the code, the settings and
    the arms."""
    notes = [f"git {base.git} then {new.git}"]
    if base.config_sha != new.config_sha:
        notes.append("the settings changed between the two nights (config_sha)")
    if base.arms != new.arms:
        notes.append(f"the arms changed: {base.arms} then {new.arms}")
    for name in ("attribution", "gap_rule", "selector_doubt", "select_prompt"):
        before, after = getattr(base, name), getattr(new, name)
        if before != after:
            notes.append(f"session C's or B's {name} changed: {before} then {after}")
    # The manifests name everything else that decides what a night measured: the prompts, the
    # models, the library, the keyword builds and the vector collections.
    if base.manifest is not None and new.manifest is not None:
        notes += [
            f"changed between the two nights: {line}"
            for line in differences(base.manifest, new.manifest)
        ]
    elif new.manifest is not None:
        notes.append("the night before kept no manifest: what it ran on cannot be compared")
    return notes
