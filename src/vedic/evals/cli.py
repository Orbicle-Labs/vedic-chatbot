"""vedic eval: test runs (task D1.4) and the judge (task D1.5). Session D.

    uv run vedic eval run --set smoke --max-usd 1
    uv run vedic eval run --set smoke --invented --max-usd 0
    uv run vedic eval compare --base <run> --new <run> --max-usd 0
    uv run vedic eval judge --run <run> --max-usd 1
    uv run vedic eval sheet --run <run> --max-usd 0
    uv run vedic eval agree --run <run> --sheet <marked sheet> --max-usd 0
    uv run vedic eval human-pack --max-usd 0
    uv run vedic eval human-load --max-usd 0
    uv run vedic eval run --set human-v0 --held-out human-v0 --max-usd 1

`human-pack` and `human-load` make the set that people write (task D2.8, vedic.evals.human).
A run of `human-v0` leaves its held-out part out. Only `--held-out human-v0` runs that part, and
each such run is logged beside the set.

`judge` sends a run's answers to the judge as one batch and keeps its ID in the run folder:
when the batch has not ended within --wait-min, run the same command again later; it resumes
that batch and pays nothing twice. `sheet` writes 50 answers for people to mark, and `agree`
compares their labels with the judge's.

Every command here names its ceiling with --max-usd (CLAUDE.md rule 4). It prints the item
count, a token estimate and a cost estimate first, and refuses to start when the estimate is
above the ceiling. With --max-usd 0 it prints the estimate and stops, unless nothing it does can
spend: `compare` reads files, an invented run calls no model, and a run in replay mode answers
from recordings. Without --max-usd it waits for a typed "yes", never takes an empty line as one,
and refuses where nobody can type. A paid run watches the call log and, before each question,
stops when its spend so far plus one question's estimate would pass the ceiling. The gateway's
daily cap still holds.

Only session D appends to evals/history.csv: `--history`, for the nightly and gate runs. Every
other session puts its numbers in the laptop's pull request.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, NoReturn

import httpx
import typer

from vedic.api.demo import invented_pipeline
from vedic.contracts.models import Sentence, Support
from vedic.core.config import CONFIG_DIR
from vedic.evals import check, exact, human, runner
from vedic.evals import judge as judging
from vedic.evals import load as loading
from vedic.evals import manifest as manifests
from vedic.evals import summary_judge as summary_judging
from vedic.evals.human import HumanQuestion
from vedic.evals.regression import MAPPED_FILE, SMOKE_FILE, load_questions
from vedic.evals.score import Ranked
from vedic.guard import privacy
from vedic.llm import config as llm_config
from vedic.llm import ledger, recording
from vedic.ops.audit import versions

app = typer.Typer(no_args_is_help=True)

SANSKRIT_FILE = MAPPED_FILE.parent / "sanskrit100.jsonl"  # questions only, no library text
SETS = {"smoke": SMOKE_FILE, "regression360": MAPPED_FILE, "sanskrit100": SANSKRIT_FILE}
PIPELINE_CONFIG = CONFIG_DIR / "pipeline.yaml"
PROMPTS_DIR = CONFIG_DIR.parent / "prompts"
# Ceilings per question, from the first live smoke run on the mini library (30 Nov): a
# normal question cost $0.012 with every call, a theme question on the deep path about
# $0.17, and about one question in four was a theme. A run also stops itself before the
# question that could pass its --max-usd. With the dense arm on (#144) the regression runs
# cost $0.058 to $0.060 a question (30 Nov), above the old $0.05, and stopped at 75 of 80.
USD_PER_QUESTION = 0.07
# A question on the deep path: the 20 theme questions of the 80 cost $3.36 and $3.30 in
# p215-219-limits and p174-r80-v2, at most $0.22 each (4 Dec). A run that names a setting of the
# deep path is a measure of that path, so each of its questions is counted at this.
USD_PER_DEEP_QUESTION = 0.22
TOKENS_PER_QUESTION = 40_000
# D-78's summary on top, at most, added to each question of a run with --summary (prompt v3,
# 6 Dec): Sonnet's 1,500 output tokens ($0.015); its input, at most about 5,000 tokens for a
# deep answer of 24 statements ($0.010; the largest of 13 trial calls read 2,043 new tokens
# for 8 Hindi statements), plus the prompt's cache write ($0.003); and Haiku's support check on
# each of up to 6 sentences ($0.002 in all; 19,970 checks cost at most $0.001 each). The
# trial calls of v1 and v2 cost $0.0056 at the median and $0.0093 at most, with 600 out.
USD_PER_SUMMARY = 0.03
# B3.4 (#409) asks for ten visitors at once. More than this is not a visitor load the demo
# expects, and each one in flight is reserved against the ceiling.
MAX_AT_ONCE = 20


def first_of_each_group(questions: Sequence[Any], n: int) -> list[Any]:
    """The first n questions of each group, in the set's file order (#409): a fixed sample
    that every group shares alike, chosen before the run."""
    taken: Counter[str] = Counter()
    out = []
    for question in questions:
        if taken[question.group] < n:
            taken[question.group] += 1
            out.append(question)
    return out


MaxUsd = Annotated[
    float | None,
    typer.Option(
        "--max-usd",
        min=0.0,
        help="The ceiling in US dollars. 0 prints the estimate only. Required by the gate.",
    ),
]


def refuse(message: str) -> NoReturn:
    """End the command with exit code 2 and a plain line. Typer's usage box would wrap the
    message and colour it, so a script or a test could not read it."""
    typer.echo(f"Refused: {message}.")
    raise typer.Exit(2)


def c_default(name: str) -> str:
    """Session C's default for one of its settings, as `Services` holds it. A run records the
    setting it used, so a run from before a default changed (D-65) still reads right."""
    import dataclasses

    from vedic.answer.pipeline import Services

    return str({f.name: f.default for f in dataclasses.fields(Services)}[name])


def _record_into(folder: Path, *, invented: bool, history: bool) -> None:
    """Put this process's gateway in record mode with its recordings in `folder`. A recording
    holds the request and its reply, library text included, so the folder must lie outside the
    repo (rule 1). The run's manifest records the mode as `record`."""
    from vedic.core.config import REPO_ROOT

    if invented:
        refuse("the invented pipeline makes no model call to record")
    if history:
        refuse("a run with --record-to is a paired measure: never in evals/history.csv")
    where = folder.resolve()
    if where == REPO_ROOT or REPO_ROOT in where.parents:
        refuse(f"--record-to must lie outside the repo: {where} would put library text in Git")
    where.mkdir(parents=True, exist_ok=True)
    os.environ[recording.MODE_ENV] = "record"
    os.environ[recording.RECORDINGS_ENV] = str(where)
    typer.echo(f"Record mode: recordings in {where}; a request already there is not paid again.")


def wiring_attributions() -> tuple[str, ...]:
    from vedic.api.wiring import ATTRIBUTIONS  # builds nothing: only the names

    return ATTRIBUTIONS


def wiring_gap_rules() -> tuple[str, ...]:
    from vedic.api.wiring import GAP_RULES  # builds nothing: only the names

    return GAP_RULES


def wiring_selector_doubts() -> tuple[str, ...]:
    from vedic.api.wiring import SELECTOR_DOUBTS  # builds nothing: only the names

    return SELECTOR_DOUBTS


def wiring_named_allocations() -> tuple[str, ...]:
    from vedic.api.wiring import NAMED_ALLOCATIONS  # builds nothing: only the names

    return NAMED_ALLOCATIONS


def wiring_unchecked() -> tuple[str, ...]:
    from vedic.api.wiring import UNCHECKED_POLICIES  # builds nothing: only the names

    return UNCHECKED_POLICIES


def wiring_deep_readings() -> tuple[str, ...]:
    from vedic.api.wiring import DEEP_READINGS  # builds nothing: only the names

    return DEEP_READINGS


def wiring_deep_shows() -> tuple[str, ...]:
    from vedic.api.wiring import DEEP_SHOWS  # builds nothing: only the names

    return DEEP_SHOWS


def wiring_selector_failures() -> tuple[str, ...]:
    from vedic.api.wiring import SELECTOR_FAILURES  # builds nothing: only the names

    return SELECTOR_FAILURES


def wiring_families() -> tuple[str, ...]:
    from vedic.api.wiring import FAMILIES  # builds nothing: only the names

    return FAMILIES


def _check_understand_prompt(version: int) -> None:
    """0, or a version of session C's understand prompt that has a file (#222)."""
    if version and not (PROMPTS_DIR / "understand" / f"v{version}.md").is_file():
        refuse(f"--understand-prompt {version}: there is no prompts/understand/v{version}.md")


def _check_request_check_prompt() -> None:
    """--request-check needs session C's check prompt as a file (#222)."""
    from vedic.answer import request_check as checking

    name, version = checking.PROMPT
    if not (PROMPTS_DIR / name / f"v{version}.md").is_file():
        refuse(f"--request-check: there is no prompts/{name}/v{version}.md")


def _request_check_note() -> str:
    """How the run's estimate line names the check: each call is a short Haiku verdict,
    about $0.00003, so the estimate a question already carries covers it."""
    from vedic.answer import request_check as checking

    name, version = checking.PROMPT
    return f"; {name}/v{version} beside understand, {getattr(checking, 'CALLS', 1)} calls each"


def _refuse_taken(folder: Path, kept: str, other: str = "") -> None:
    """A run name already used is never written over: its traces, its marks or its routes may be
    cited on an issue (1 Dec: a routes draw nearly replaced one that #222 had read)."""
    if (folder / kept).exists():
        more = f", {other}" if other else ""
        refuse(f"--run-id {folder.name}: that run exists; give another name{more}")


def _role_limits(given: Sequence[str]) -> dict[str, int]:
    """--role-limit role=max_tokens, each checked against config/models.yaml (#215, #219)."""
    limits: dict[str, int] = {}
    for item in given:
        role, sep, tokens = item.partition("=")
        if not sep or not role or not tokens.strip().isdigit():
            refuse(f"--role-limit {item!r}: write it as role=max_tokens, such as write_normal=1800")
        limits[role.strip()] = int(tokens)
    try:
        llm_config.check_run_limits(limits)
    except Exception as error:
        refuse(f"--role-limit: {error}")
    return limits


def set_path(name: str) -> Path:
    path = human.questions_path() if name == human.SET_NAME else SETS.get(name) or Path(name)
    if not path.is_file():
        refuse(f"no question set {name!r}: smoke, regression360, {human.SET_NAME} or a file")
    return path


def load_set(path: Path, part: human.Part | None = None) -> list[runner.SetQuestion]:
    """The questions of a set file. For a set with a held-out part, `part` picks one part;
    None gives both, to look up the questions of a run that is already done."""
    if human.is_human_set(path):
        return list(human.load_set(path, part))
    return list(load_questions(path))


def _with_twins(
    questions: Sequence[runner.SetQuestion], invented: bool
) -> list[runner.SetQuestion]:
    """Questions that name their works get the twin works, for record_or_twin_in_selected,
    and the stored records of those works. Each lookup stands alone: a failed twin lookup
    still reads the stored records of the named works (C on #336)."""
    if invented or not any(isinstance(q, HumanQuestion) and q.work_ids for q in questions):
        return list(questions)
    try:
        questions = runner.with_twin_works(questions, runner.library_twin_works())
    except Exception as error:  # session A's table is not there: no twins
        typer.echo(f"Twin works lookup failed ({type(error).__name__}): twins count as misses.")
    try:  # a record A linked by its text keeps its row ID (#315), so read the stored IDs
        return runner.with_stored_records(questions, runner.library_records(questions))
    except Exception as error:
        typer.echo(
            f"Stored records lookup failed ({type(error).__name__}): only IDs built from the "
            "work and the mantra count."
        )
        return list(questions)


def _same_text(questions: Sequence[runner.SetQuestion], invented: bool) -> runner.SameText:
    """The same-text mantras of what people expected. Without them a twin is a miss."""
    if invented or not any(isinstance(q, HumanQuestion) for q in questions):
        return {}
    try:
        return runner.same_text_for(questions)
    except Exception as error:  # session A's table is not there: score without twins
        typer.echo(f"Same-text lookup failed ({type(error).__name__}): twins count as misses.")
        return {}


def _pick_part(path: Path, set_name: str, held_out: str) -> tuple[list[runner.SetQuestion], str]:
    """The questions a run may use, and the part. The held-out part runs only when --held-out
    names the set; every other run of the set leaves it out."""
    if not human.is_human_set(path):
        if held_out:
            refuse(f"{set_name} has no held-out part")
        return load_set(path), "all"
    if held_out:
        if held_out != set_name:
            refuse(f"--held-out must name the set itself: --held-out {set_name}")
        return load_set(path, "held_out"), "held_out"
    left_out = len(human.load_set(path, "held_out"))
    if left_out:
        typer.echo(
            f"{left_out} held-out questions left out. They run once, before the freeze, "
            f"with --held-out {set_name}."
        )
    return load_set(path, "open"), "open"


def _can_type() -> bool:
    return sys.stdin.isatty()


def approve(estimate_usd: float, max_usd: float | None, *, cannot_spend: bool) -> None:
    """Return when the command may start. Otherwise end it with a message."""
    if max_usd is None:
        if not _can_type():
            typer.echo('No --max-usd, and nobody can type "yes" here: not started.')
            raise typer.Exit(2)
        answer = typer.prompt('Type "yes" to start', default="", show_default=False)
        if answer.strip().lower() != "yes":
            typer.echo("Not started.")
            raise typer.Exit(1)
        return
    if max_usd == 0 and not cannot_spend:
        typer.echo("--max-usd 0: the estimate only. Nothing was started.")
        raise typer.Exit(0)
    if estimate_usd > max_usd:
        typer.echo(f"The estimate ${estimate_usd:.2f} is above --max-usd {max_usd:g}: not started.")
        raise typer.Exit(2)


def cents_up(usd: float) -> float:
    """An estimate in whole cents, never below the true amount. The floating-point noise goes
    first (100 x $0.07 is 7.000000000000001, which would read as above --max-usd 7), then a
    real fraction of a cent rounds up, so a price with a third decimal cannot round a dearer
    run under its ceiling (#177, session C's cross-check)."""
    return math.ceil(round(usd * 100, 6)) / 100


def _estimate(n: int, tokens: int, usd: float, how: str, unit: str = "questions") -> None:
    """The estimate in whole cents rounded up, so the printed figure always passes as the
    ceiling: $1.2345 printed as $1.23 was refused at --max-usd 1.23 (4 Dec, a judge)."""
    typer.echo(f"Items: {n} {unit}    Tokens (estimate): {tokens:,}")
    typer.echo(f"Cost (estimate): ${cents_up(usd):.2f}")
    typer.echo(f"How: {how}")


def run_spend(traces: Sequence[runner.Trace]) -> float:
    """What this run's own questions cost: each trace holds every call of its question,
    tagged in the call log (#144: counting every tab's calls stopped runs that a batch
    fetch had crossed)."""
    return sum(trace.cost_usd for trace in traces)


def _arms_note(info: runner.RunInfo) -> str:
    """The arms for the history row's notes, which has no column of its own for them."""
    if info.invented:
        return ""
    arms = "arms " + ("+".join(info.arms) if info.arms else "unknown")
    return arms + (f", left out {'+'.join(info.left_out)}" if info.left_out else "")


def _resumable(
    name: str,
    path: Path,
    part: str,
    scope: str,
    invented: bool,
    left_out: Sequence[str],
    n_now: int,
) -> runner.RunInfo:
    """The stopped run's info, when going on with it measures the same thing. `n_now` is how
    many questions this command gives: a run that closed on a part of its set (--limit) may go
    on when it is given more, so a pilot grows into its full run and is not paid twice."""
    try:
        info = runner.load_info(name)
    except FileNotFoundError:
        refuse(f"there is no run {name} to resume")
    same = {
        "set": Path(info.set_path).name == path.name,
        "part": info.part == part,
        "scope": info.scope == ("none" if invented else scope),
        "invented": info.invented == invented,
        "left out": sorted(info.left_out) == sorted(left_out),
    }
    if info.manifest is None:
        # A run from before 2 Dec has no manifest to compare: the whole of config must be
        # as it was. A run with one is compared part by part (`_same_manifest`), and there the
        # cap and the rate limits do not count.
        same["config"] = info.config_sha == versions()["config_sha"]
    differ = [what for what, equal in same.items() if not equal]
    if differ:
        refuse(f"run {name} began with another {', '.join(differ)}: start a new run instead")
    state = runner.run_state(runner.runs_dir() / name)
    grows = state == "partial" and n_now > info.n_questions
    if state not in runner.STOPPED and not grows:
        refuse(f"run {name} is {state}: there is nothing to go on with; start a new run instead")
    return info


GAP_ROUND = 4 / 3  # the deep path's gap round may read a third of the limit again


def _extra_deep_read_usd(deep_read_tokens: int) -> float:
    """What a read limit above config/pipeline.yaml's can add to one question, at the deep
    writer's input price and with the gap round's share: an upper bound, counted for every
    question as if each took the deep path, so the printed estimate is never too low (rule 4).
    A limit at or below the configured one adds nothing."""
    if not deep_read_tokens:
        return 0.0
    from vedic.answer.collect import DeepSettings

    extra = max(0, deep_read_tokens - DeepSettings.from_pipeline().max_read_tokens)
    book = llm_config.model_book()
    return extra * GAP_ROUND * book.claude_model(book.role("write_deep")).usd_in / 1e6


def _same_manifest(name: str, earlier: runner.RunInfo, now: manifests.Manifest) -> None:
    """Refuse to go on with a stopped run on anything other than what it began with: its two
    parts would measure two things and be reported as one. A run from before 2 Dec kept no
    manifest; it goes on after the older checks only, and says so."""
    if earlier.manifest is None:
        typer.echo(
            f"Run {name} began before manifests were kept: only its set, scope and settings "
            "files were compared. Its prompts, models, library and indexes were not."
        )
        return
    changed = manifests.differences(earlier.manifest, now)
    if changed:
        typer.echo(f"Run {name} began on something else. What differs now:")
        for line in changed:
            typer.echo(f"  {line}")
        refuse(f"run {name} cannot go on with another {changed[0].split(':')[0]}: start a new run")


MODES = ("normal", "approved_only", "passages_only", "off")
APPROVED_CHOICES = ("none", "store")


def _approved_store(choice: str) -> Any:
    """The approved-answer store a run serves from. `store` is the one /v1/ask uses, read
    only; `none`, the default of a measured run, serves no approved answer."""
    if choice == "none":
        return None
    from vedic.ops.approved import DbApprovedStore  # the API's own store (vedic.api.app)

    return DbApprovedStore()


def check_summary(services: Any) -> None:
    """Refuse a --summary run whose services have the summary off: it would measure answers
    with no summary. Session C's build_services alone turns it on (D-78)."""
    if getattr(services, "summary", None) is None:
        refuse(
            "--summary: the service has D-78's summary off, so there is nothing to measure; "
            "session C's build_services turns it on"
        )
    typer.echo("Summary on top: on, as the service has it (D-78)")


def check_arms(wired: list[str] | None, left_out: Sequence[str]) -> None:
    """Show the arms the services wired, and refuse a run that is missing an arm
    config/pipeline.yaml enables, unless --left-out names it (#144)."""
    enabled = runner.enabled_arms()
    typer.echo(f"Search arms wired: {', '.join(wired) if wired else 'none reported'}")
    unknown = [arm for arm in left_out if arm not in enabled]
    if unknown:
        refuse(f"--left-out names {', '.join(unknown)}, which config/pipeline.yaml does not enable")
    named = [arm for arm in left_out if wired is not None and arm in wired]
    if named:
        refuse(f"--left-out names {', '.join(named)}, but the services wired it")
    missing = [arm for arm in runner.arms_missing(enabled, wired) if arm not in left_out]
    if missing:
        refuse(
            f"config/pipeline.yaml enables {', '.join(missing)}, but session C's services did "
            "not wire it, so this run would measure another pipeline. Fix the wiring, or name "
            f"each arm left out on purpose: --left-out {' --left-out '.join(missing)}"
        )


def _lookup(invented: bool) -> Callable[[Sequence[str]], Mapping[str, Ranked]]:
    if invented:  # invented passages are in no library
        return lambda ids: {}
    return runner.library_lookup


def _found(traces: Sequence[runner.Trace], invented: bool, folder: Path) -> Mapping[str, Ranked]:
    try:
        return runner.resolve(traces, _lookup(invented))
    except Exception as error:  # the traces are kept; the scores need session A's tables
        typer.echo(
            f"The library lookup failed ({type(error).__name__}). The traces are in {folder}."
        )
        raise typer.Exit(1) from error


def _show(row: Mapping[str, Any]) -> None:
    names = (
        "n_questions",
        *runner.SEARCH_MEASURES,
        "wrong_references",
        "inexact_quotes",
        "supported_sentences",
        "p50_first_sentence_s",
        "p95_first_sentence_s",
        "usd_per_question",
        "errors",
    )
    for name in names:
        value = row.get(name)
        typer.echo(f"  {name:<22} {'-' if value is None else value}")


@app.command()
def run(
    set_name: Annotated[
        str,
        typer.Option("--set", help="smoke, regression360, human-v0, or the path of a .jsonl set."),
    ],
    max_usd: MaxUsd = None,
    held_out: Annotated[
        str,
        typer.Option(
            "--held-out",
            help="Run the set's held-out part: name the set again. Once, before the freeze.",
        ),
    ] = "",
    pipeline: Annotated[Path, typer.Option(help="The pipeline settings.")] = PIPELINE_CONFIG,
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
    invented: Annotated[
        bool, typer.Option(help="The invented pipeline: no model call, no library.")
    ] = False,
    limit: Annotated[int, typer.Option(min=0, help="Only the first N questions. 0: all.")] = 0,
    run_id: Annotated[str, typer.Option(help="Name the run. A date and the set if left out.")] = "",
    history: Annotated[
        bool, typer.Option(help="Append the row to evals/history.csv. Session D only.")
    ] = False,
    library: Annotated[str, typer.Option(help="The library fingerprint, for the row.")] = "unknown",
    notes: Annotated[str, typer.Option(help="A note for the row. Numbers and IDs only.")] = "",
    support_check: Annotated[
        bool,
        typer.Option(help="Off only for a run that gives check-v0 its points. Never in history."),
    ] = True,
    family: Annotated[
        str,
        typer.Option(help="D-56's measure: off, record or mantra. Empty: config/pipeline.yaml."),
    ] = "",
    attribution: Annotated[
        str,
        typer.Option(
            help="Session C's attribution: off, check, name_and_check or mend. Empty: C's."
        ),
    ] = "",
    pool: Annotated[
        int, typer.Option(min=0, help="Session B's pool size for this run (#102). 0: as set.")
    ] = 0,
    twins: Annotated[
        bool | None, typer.Option(help="Session B's add_twins for this run (E4). Unset: as set.")
    ] = None,
    group_mantras: Annotated[
        bool | None,
        typer.Option(help="Session B's add_group_mantras for this run (E4). Unset: as set."),
    ] = None,
    gap_rule: Annotated[
        str,
        typer.Option(
            help="Session C's gap rule: any, missing_only or missing_only_normal. Empty: C's "
            "default."
        ),
    ] = "",
    selector_doubt: Annotated[
        str,
        typer.Option(help="Session C's selector doubt: decline or write. Empty: C's default."),
    ] = "",
    select_prompt: Annotated[
        int,
        typer.Option(
            min=0, help="Session B's select prompt version for this run (#174). 0: as set."
        ),
    ] = 0,
    left_out: Annotated[
        list[str] | None,
        typer.Option(
            "--left-out",
            help="An arm config/pipeline.yaml enables that this run leaves out on purpose, "
            "such as dense_passage on the full library before its vectors exist (D-28).",
        ),
    ] = None,
    resume: Annotated[
        bool,
        typer.Option(help="Go on with the stopped run named by --run-id: its questions are kept."),
    ] = False,
    role_limit: Annotated[
        list[str] | None,
        typer.Option(
            "--role-limit",
            help="role=max_tokens in place of config/models.yaml's, for this run only, such as "
            "write_normal=1800 (#215). Repeat. The file stays as it is.",
        ),
    ] = None,
    understand_prompt: Annotated[
        int,
        typer.Option(min=0, help="Another prompts/understand/vN.md for this run (#222). 0: C's."),
    ] = 0,
    approved: Annotated[
        str,
        typer.Option(
            help="The approved answers the run serves: none, as every measured run so far, or "
            "store, the committee's answers as /v1/ask serves them."
        ),
    ] = "none",
    asked_mode: Annotated[
        str,
        typer.Option(
            "--mode",
            help="The operating mode every question is asked in, as /v1/ask reads it from "
            "ops.flags: normal, approved_only, passages_only or off.",
        ),
    ] = "normal",
    past_cap: Annotated[
        bool,
        typer.Option(help="Ask as /v1/ask does past the daily cap: no paid call may be made."),
    ] = False,
    named_allocation: Annotated[
        str,
        typer.Option(
            help="Session C's named-mantra pool for this run (audit 4.3): storage or balanced. "
            "Empty: C's default."
        ),
    ] = "",
    selector_failure: Annotated[
        str,
        typer.Option(
            help="What a failed selector call leads to in this run (audit 3.3): write, partial "
            "or decline. Empty: C's default."
        ),
    ] = "",
    deep_reading: Annotated[
        str,
        typer.Option(
            help="How the deep path reads in this run (audit 6.3): rank or bounded. Empty: "
            "C's default."
        ),
    ] = "",
    deep_read_tokens: Annotated[
        int,
        typer.Option(
            min=0, help="The deep path's read limit in tokens for this run. 0: as configured."
        ),
    ] = 0,
    deep_show: Annotated[
        str,
        typer.Option(
            help="How a deep answer is shown in this run (M2): whole or by_part, each part as "
            "its check is done. Empty: C's default, whole."
        ),
    ] = "",
    unchecked: Annotated[
        str,
        typer.Option(
            help="A sentence whose support check gave no verdict, in this run (audit 3.1): "
            "show or withhold. Empty: C's default, which is D-57."
        ),
    ] = "",
    deadline_s: Annotated[
        float,
        typer.Option(
            min=0.0, help="A request-wide deadline in seconds for this run (audit 6.4). 0: none."
        ),
    ] = 0.0,
    word_lookup: Annotated[
        bool, typer.Option(help="Session C's word-meaning lookup (C2.5) on for this run.")
    ] = False,
    write_prompt: Annotated[
        int,
        typer.Option(
            min=0,
            help="Another prompts/write_normal/vN.md for every normal answer of this run "
            "(C4.2). 0: as C's settings choose it.",
        ),
    ] = 0,
    request_check: Annotated[
        bool,
        typer.Option(
            "--request-check",
            help="Session C's request check beside understand for this run (#222). Off, as "
            "the API has it.",
        ),
    ] = False,
    topics: Annotated[
        str,
        typer.Option(
            help="Session A's topic list (config/taxonomy/<version>.yaml), every topic given to "
            "the deep planner for every question of this run (#361), such as v1. Empty: no "
            "topics, as the API has it.",
        ),
    ] = "",
    find_quoted: Annotated[
        bool,
        typer.Option(
            "--find-quoted",
            help="Session C's route guard (#382): a question quoting one library mantra in "
            "quotation marks finds no list and is not sent out of scope. On in the service "
            "since D-76 (879559a), so today the flag only names it again; the runs of 5 Dec "
            "(c382-fq-*) were made with it while it was off.",
        ),
    ] = False,
    per_group: Annotated[
        int,
        typer.Option(
            min=0, help="Only the first N questions of each group, in file order (#409). 0: all."
        ),
    ] = 0,
    at_once: Annotated[
        int,
        typer.Option(
            min=1,
            max=MAX_AT_ONCE,
            help="Questions in flight at once in this process, as the API serves them (B3.4, "
            "#409). 1: one at a time. The stop keeps room for each one in flight.",
        ),
    ] = 1,
    summary: Annotated[
        bool,
        typer.Option(
            "--summary",
            help="Ask with D-78's summary on top, as the service has it once session C's "
            "build_services turns it on; refused while it is off. Off: the answers as before.",
        ),
    ] = False,
    record_to: Annotated[
        Path | None,
        typer.Option(
            "--record-to",
            help="The gateway in record mode for this run, its recordings in this folder "
            "outside the repo: a request already in it is replayed free, any other is paid and "
            "kept. Two runs on one folder are a paired measure: the second pays only for the "
            "calls its setting changes. Empty: live, or the mode VEDIC_LLM_MODE names.",
        ),
    ] = None,
) -> None:
    """Run a question set through the pipeline: a trace per question and the measures."""
    if record_to is not None:
        _record_into(record_to, invented=invented, history=history)
    limits = _role_limits(role_limit or [])
    if per_group and limit:
        refuse("give --per-group or --limit, not both")
    if summary and invented:
        refuse("the invented pipeline has no summary step")
    if summary and history:
        refuse("a run with --summary is a measure of D-78's summary: never in history.csv")
    if at_once > 1 and history:
        refuse("a run of several questions at once is a load measure: never in history.csv")
    if find_quoted and invented:
        refuse("the invented pipeline has no exact index to find a quoted mantra in")
    if topics and invented:
        refuse("the invented pipeline has no deep planner")
    if topics and history:
        refuse("a run with --topics is a measure of a setting: never in history.csv")
    if topics and not (CONFIG_DIR / "taxonomy" / f"{topics}.yaml").is_file():
        refuse(f"--topics {topics}: there is no config/taxonomy/{topics}.yaml")
    if request_check and invented:
        refuse("the invented pipeline has no request check")
    if request_check and history:
        refuse("a run with --request-check is a measure of a setting: never in history.csv")
    if request_check:
        _check_request_check_prompt()
    if word_lookup and invented:
        refuse("the invented pipeline has no dictionary")
    if word_lookup and history:
        refuse("a run with --word-lookup is a measure of a setting: never in history.csv")
    if write_prompt and invented:
        refuse("the invented pipeline has no writer prompt")
    if write_prompt and history:
        refuse("a run with --write-prompt is a measure of a prompt: never in history.csv")
    if write_prompt and not (PROMPTS_DIR / "write_normal" / f"v{write_prompt}.md").is_file():
        refuse(
            f"--write-prompt {write_prompt}: there is no prompts/write_normal/v{write_prompt}.md"
        )
    if deep_reading and deep_reading not in wiring_deep_readings():
        refuse(f"--deep-reading must be one of {', '.join(wiring_deep_readings())}")
    if unchecked and unchecked not in wiring_unchecked():
        refuse(f"--unchecked must be one of {', '.join(wiring_unchecked())}")
    if deep_show and deep_show not in wiring_deep_shows():
        refuse(f"--deep-show must be one of {', '.join(wiring_deep_shows())}")
    if invented and (deep_reading or deep_read_tokens or deep_show or unchecked or deadline_s):
        refuse("the invented pipeline has no deep path, no support check and no deadline")
    if history and (deep_reading or deep_read_tokens or deep_show or unchecked or deadline_s):
        refuse(
            "a run with --deep-reading, --deep-read-tokens, --deep-show, --unchecked or "
            "--deadline-s is a measure of a setting: never in history.csv"
        )
    if named_allocation and named_allocation not in wiring_named_allocations():
        refuse(f"--named-allocation must be one of {', '.join(wiring_named_allocations())}")
    if selector_failure and selector_failure not in wiring_selector_failures():
        refuse(f"--selector-failure must be one of {', '.join(wiring_selector_failures())}")
    if invented and (named_allocation or selector_failure):
        refuse("the invented pipeline has no named-mantra pool and no selector")
    if approved not in APPROVED_CHOICES:
        refuse(f"--approved must be one of {', '.join(APPROVED_CHOICES)}")
    if asked_mode not in MODES:
        refuse(f"--mode must be one of {', '.join(MODES)}")
    if invented and (approved != "none" or asked_mode != "normal" or past_cap):
        refuse("the invented pipeline has no approved answers and no operating mode")
    if history and (approved != "none" or asked_mode != "normal" or past_cap):
        refuse(
            "evals/history.csv holds runs in normal mode without approved answers: a run with "
            "--approved, --mode or --past-cap never goes into it"
        )
    if history and (named_allocation or selector_failure):
        refuse(
            "a run with --named-allocation or --selector-failure is a measure of a setting: "
            "never in history.csv"
        )
    if history and limits:
        refuse("a run with --role-limit is no run of the kept config: never in evals/history.csv")
    if history and invented:
        refuse("an invented run never goes into evals/history.csv")
    if history and not support_check:
        refuse("a run without the support check never goes into evals/history.csv")
    if family and family not in wiring_families():
        refuse(f"--family must be one of {', '.join(wiring_families())}")
    if attribution and attribution not in wiring_attributions():
        refuse(f"--attribution must be one of {', '.join(wiring_attributions())}")
    if gap_rule and gap_rule not in wiring_gap_rules():
        refuse(f"--gap-rule must be one of {', '.join(wiring_gap_rules())}")
    if selector_doubt and selector_doubt not in wiring_selector_doubts():
        refuse(f"--selector-doubt must be one of {', '.join(wiring_selector_doubts())}")
    _check_understand_prompt(understand_prompt)
    if history and understand_prompt:
        refuse("a run with --understand-prompt is no run of the kept config: never in history.csv")
    if select_prompt and not (PROMPTS_DIR / "select" / f"v{select_prompt}.md").is_file():
        refuse(f"there is no prompt select/v{select_prompt}.md")
    pool_changes: dict[str, int | bool] = {}
    if pool:
        pool_changes["max_passages"] = pool
    if twins is not None:
        pool_changes["add_twins"] = twins
    if group_mantras is not None:
        pool_changes["add_group_mantras"] = group_mantras
    path = set_path(set_name)
    questions, part = _pick_part(path, set_name, held_out)
    n_set = len(questions)  # the set's part, before --limit: a limited run is never the set
    whole_part = list(questions)  # what the run's manifest names: the part, not the --limit
    if limit:
        questions = questions[:limit]
    if per_group:
        questions = first_of_each_group(questions, per_group)
    questions = _with_twins(questions, invented)
    left_out = list(left_out or [])
    name = run_id or runner.new_run_id(set_name)
    folder = runner.runs_dir() / name
    earlier: runner.RunInfo | None = None
    done: list[runner.Trace] = []
    if resume:
        if not run_id:
            refuse("--resume needs the --run-id of the stopped run")
        earlier = _resumable(name, path, part, scope, invented, left_out, len(questions))
        done = runner.load_traces(name)
        strangers = sorted({t.qid for t in done} - {q.qid for q in questions})
        if strangers:
            refuse(
                f"run {name} holds {len(strangers)} questions this command does not give "
                "(a smaller --limit?): give at least the questions it began with"
            )
        typer.echo(f"Resuming run {name}: {len(done)} questions done, kept as they are.")
    else:
        _refuse_taken(folder, "traces.jsonl", "or --resume to go on with it")
    run_limits = {
        role: {"file": kept, "run": limits[role]}
        for role, kept in llm_config.check_run_limits(limits).items()
    }
    if earlier is not None and (earlier.understand_prompt or 0) != understand_prompt:
        refuse("the run began with another --understand-prompt; resume it with the same one")
    if earlier is not None and earlier.limits != run_limits:
        refuse("the run began with other --role-limit values; resume it with the same ones")
    if earlier is not None and (earlier.approved, earlier.asked_mode, earlier.may_pay) != (
        approved,
        asked_mode,
        not past_cap,
    ):
        refuse("the run began with another --approved, --mode or --past-cap; resume it the same")
    if earlier is not None and (earlier.named_allocation or "") != named_allocation:
        refuse("the run began with another --named-allocation; resume it with the same one")
    if earlier is not None and (earlier.selector_failure or "") != selector_failure:
        refuse("the run began with another --selector-failure; resume it with the same one")
    if earlier is not None and (earlier.deep_reading or "", earlier.deep_read_tokens or 0) != (
        deep_reading,
        deep_read_tokens,
    ):
        refuse("the run began with another --deep-reading or --deep-read-tokens; resume the same")
    if earlier is not None and (earlier.deep_show or "") != deep_show:
        refuse("the run began with another --deep-show; resume it with the same one")
    if earlier is not None and (earlier.unchecked_sentence or "", earlier.deadline_s or 0.0) != (
        unchecked,
        deadline_s,
    ):
        refuse("the run began with another --unchecked or --deadline-s; resume it the same")
    if earlier is not None and earlier.word_lookup != word_lookup:
        refuse("the run began with another --word-lookup; resume it with the same")
    if earlier is not None and (earlier.write_prompt or 0) != write_prompt:
        refuse("the run began with another --write-prompt; resume it with the same one")
    if earlier is not None and earlier.request_check != request_check:
        refuse("the run began with another --request-check; resume it with the same")
    if earlier is not None and (earlier.topics or "") != topics:
        refuse("the run began with another --topics; resume it with the same")
    if earlier is not None and earlier.find_quoted != find_quoted:
        refuse("the run began with another --find-quoted; resume it with the same")
    if earlier is not None and earlier.summary != summary:
        refuse("the run began with another --summary; resume it with the same")
    todo = [q for q in questions if q.qid not in {t.qid for t in done}]
    mode = recording.current_mode()
    cannot_spend = invented or mode == "replay"
    # A run's own limits raise each question's worst case by their extra output (#215), and a
    # larger read limit for the deep path by its extra input (session D's read of 3d60cea). A
    # measure of the deep path counts each question as deep: $1.40 for M2's 20 theme questions
    # was less than half of what they cost (4 Dec).
    measures_deep = bool(deep_reading or deep_read_tokens or deep_show or topics)
    per_question = (
        (USD_PER_DEEP_QUESTION if measures_deep else USD_PER_QUESTION)
        + llm_config.extra_output_usd(limits)
        + _extra_deep_read_usd(deep_read_tokens)
        + (USD_PER_SUMMARY if summary else 0.0)
    )
    estimate = 0.0 if cannot_spend else cents_up(len(todo) * per_question)
    tokens = 0 if cannot_spend else len(todo) * TOKENS_PER_QUESTION
    how = "invented pipeline, no model call" if invented else f"session C's pipeline, mode {mode}"
    if limits:
        how += "; limits " + ", ".join(
            f"{role} {v['run']} (file {v['file']})" for role, v in run_limits.items()
        )
    if request_check:
        how += _request_check_note()
    if summary:
        how += f"; the summary on top (D-78), at most ${USD_PER_SUMMARY:.2f} a question"
    _estimate(len(todo), tokens, estimate, how)
    if at_once > 1:
        typer.echo(f"At once: {at_once} questions in flight; the stop keeps room for each of them.")
    approve(estimate, max_usd, cannot_spend=cannot_spend)

    store = None
    if invented:
        answer: runner.AnswerFn = invented_pipeline
    else:
        # What /v1/ask adds to a measured run, only when asked for: the approved-answer store
        # and the operating mode. A run that names none of them asks exactly as before.
        as_api: dict[str, Any] = {}
        if approved != "none":
            store = _approved_store(approved)
            as_api["approved"] = store
        if asked_mode != "normal" or past_cap:
            as_api.update(mode=asked_mode, may_pay=not past_cap)
        if named_allocation:
            as_api["named_allocation"] = named_allocation
        if selector_failure:
            as_api["selector_failure"] = selector_failure
        if deep_reading:
            as_api["deep_reading"] = deep_reading
        if deep_read_tokens:
            as_api["deep_read_tokens"] = deep_read_tokens
        if deep_show:
            as_api["deep_show"] = deep_show
        if unchecked:
            as_api["unchecked_sentence"] = unchecked
        if deadline_s:
            as_api["deadline_s"] = deadline_s
        if word_lookup:
            as_api["word_lookup"] = True
        if write_prompt:
            as_api["write_prompt"] = write_prompt
        if request_check:
            as_api["request_check"] = True
        if topics:
            as_api["topics"] = topics
        if find_quoted:
            as_api["find_quoted"] = True
        if summary:
            as_api["summary"] = True
        try:
            answer = runner.live_answer(
                pipeline,
                scope,
                support_check=support_check,
                family=family or None,
                attribution=attribution or None,
                pool=pool_changes or None,
                gap_rule=gap_rule or None,
                selector_doubt=selector_doubt or None,
                select_prompt=select_prompt or None,
                understand_prompt=understand_prompt or None,
                **as_api,
            )
        except (runner.NotReady, ValueError) as error:
            typer.echo(f"Not started: {error}.")
            raise typer.Exit(2) from error

    version = versions()
    started = ledger.now_utc()
    ceiling = max_usd if max_usd else estimate

    def first_start(arms: list[str] | None, manifest: manifests.Manifest) -> runner.RunInfo:
        if part == "held_out":
            before = human.uses(path.parent)
            if before:
                typer.echo(f"The held-out part was used {len(before)} times before this run:")
                for use in before:
                    typer.echo(f"  {use.get('logged')}  run {use.get('run_id')}")
            logged = human.log_use(
                path.parent,
                {
                    "run_id": name,
                    "set": set_name,
                    "n_questions": len(questions),
                    "invented": invented,
                    "mode": mode,
                    "git": version["git"],
                },
            )
            typer.echo(f"This use of the held-out part is logged in {logged}")
        return runner.RunInfo(
            run_id=name,
            question_set=set_name,
            set_path=str(path.resolve()),
            part=part,
            pipeline="invented" if invented else str(pipeline),
            scope="none" if invented else scope,
            invented=invented,
            support_check=support_check,
            family=family or None,
            # What the run used, C's default included: D-65 changed what "left out" means.
            attribution=attribution or (None if invented else c_default("attribution")),
            pool=pool_changes,
            gap_rule=gap_rule or (None if invented else c_default("gap_rule")),
            selector_doubt=selector_doubt or (None if invented else c_default("selector_doubt")),
            select_prompt=select_prompt or None,
            understand_prompt=understand_prompt or None,
            mode=mode,
            started=started.isoformat(),
            git=version["git"],
            config_sha=version["config_sha"],
            n_questions=len(questions),
            n_set=n_set,
            arms=arms,
            left_out=left_out,
            limits=run_limits,
            manifest=manifest,
            approved=approved,
            asked_mode=asked_mode,
            may_pay=not past_cap,
            named_allocation=named_allocation or None,
            selector_failure=selector_failure or None,
            deep_reading=deep_reading or None,
            deep_read_tokens=deep_read_tokens or None,
            deep_show=deep_show or None,
            unchecked_sentence=unchecked or None,
            deadline_s=deadline_s or None,
            word_lookup=word_lookup,
            write_prompt=write_prompt or None,
            request_check=request_check,
            topics=topics or None,
            find_quoted=find_quoted,
            at_once=at_once,
            per_group=per_group or None,
            summary=summary,
        )

    def resumed(
        info: runner.RunInfo, arms: list[str] | None, manifest: manifests.Manifest
    ) -> runner.RunInfo:
        if not invented and info.arms is not None and info.arms != arms:
            refuse(f"the run began with the arms {', '.join(info.arms)}, now they differ")
        _same_manifest(name, info, manifest)
        part_started = f"{started.isoformat()} {version['git']}"
        return info.model_copy(
            update={
                "arms": arms,
                "resumed": [*info.resumed, part_started],
                # A run that began on a part of its set may be given more now (--limit).
                "n_questions": len(questions),
                "n_set": n_set,
            }
        )

    def over_ceiling(made: Sequence[runner.Trace], in_flight: int = 0) -> bool:
        """Asked before each question: would one more question pass the ceiling? It counts this
        run's own calls only, and takes the dearest question so far as the cost of the next one
        and of each question still in flight (--at-once)."""
        if cannot_spend:
            return False
        dearest = max((trace.cost_usd for trace in made), default=0.0)
        return run_spend(made) + (in_flight + 1) * max(per_question, dearest) > ceiling

    began: list[runner.RunInfo] = []  # the run's info once run.json says it is running

    async def go() -> tuple[runner.RunInfo, list[runner.Trace]]:
        arms: list[str] | None = None
        services: Any = None
        if isinstance(answer, runner.LiveAnswer):
            arms = await answer.prepare()
            check_arms(arms, left_out)
            services = answer.services
            if summary:
                check_summary(services)
        manifest = await manifests.build(
            question_set=manifests.set_identity(set_name, part, whole_part),
            scope=scope,
            invented=invented,
            services=services,
            arms_enabled=[] if invented else runner.enabled_arms(),
            arms_wired=arms,
            approved=store,
            mode=asked_mode,
            may_pay=not past_cap,
            llm_mode=mode,
        )
        if earlier is not None:
            info = resumed(earlier, arms, manifest)
        else:
            info = first_start(arms, manifest)
        # run.json says "running" until this command closes the run. A process that dies
        # leaves it so, and `runner.run_state` then reads the run as interrupted.
        info = info.model_copy(update={"state": "running", "closed": None})
        runner.write_info(info, folder)
        began.append(info)
        traces = await runner.run_set(
            questions,
            answer,
            run_id=name,
            folder=folder,
            should_stop=over_ceiling,
            done=done,
            at_once=at_once,
        )
        return info, traces

    def close(info: runner.RunInfo, state: runner.RunState) -> runner.RunInfo:
        closed = info.model_copy(update={"state": state, "closed": ledger.now_utc().isoformat()})
        runner.write_info(closed, folder)
        return closed

    # The run's own limits hold for its calls only, and the gateway's cap check reads them.
    try:
        with llm_config.run_limits(limits):
            info, traces = asyncio.run(go())
    except BaseException:  # a failure, Ctrl-C or an exit: the run did not reach its end
        if began:
            close(began[0], "interrupted")
        raise
    state = runner.closing_state(len(traces), len(questions), n_set)
    info = close(info, state)
    stopped = state == "budget_stopped"
    note = f"stopped at the ceiling after {len(traces)} of {len(questions)}" if stopped else ""
    if state == "partial":
        note = f"the first {len(questions)} of the set's {n_set} questions (--limit)"
        if per_group:
            note = f"the first {per_group} of each group, {len(questions)} of {n_set} (--per-group)"
    if at_once > 1:
        note = "; ".join(piece for piece in (note, f"{at_once} at once (a load measure)") if piece)
    if summary:
        note = "; ".join(piece for piece in (note, "the summary on top (D-78)") if piece)
    found = _found(traces, invented, folder)
    same_text = _same_text(questions, invented)
    row = runner.summarize(
        questions,
        traces,
        found,
        run_id=name,
        set_name=set_name if part != "held_out" else f"{set_name}:held_out",
        library=library,
        notes="; ".join(piece for piece in (notes, note, _arms_note(info)) if piece),
        same_text=same_text,
    )
    row["arms"] = info.arms  # in summary.json; the history row carries them in its notes
    row["left_out"] = info.left_out
    # How the run stands, in the summary too: a summary is also written for a run that stopped
    # at its ceiling, so nothing may read "there is a summary" as "the run is whole".
    row["state"] = state
    row["n_expected"] = n_set
    row["manifest"] = info.manifest.identity() if info.manifest is not None else None
    gaps = runner.arm_gaps(traces, info.arms or [])
    row["arm_gaps"] = gaps
    if summary:
        row["summary_on_top"] = runner.summary_numbers(traces)
    searched = sum(1 for t in traces if t.candidate_ids and t.pool_arms)
    empty = {arm: n for arm, n in gaps.items() if n}
    if empty:
        listed = ", ".join(f"{arm} {n}" for arm, n in empty.items())
        row["notes"] = "; ".join(p for p in (row["notes"], f"no pool from {listed}") if p)
    split = runner.breakdown(questions, traces, found, same_text)
    runner.write_summary(row, split, folder)
    typer.echo(f"Run {name}: {len(traces)} traces in {folder}")
    if not invented:
        wired = ", ".join(info.arms) if info.arms else "not reported by session C's services"
        typer.echo(f"Search arms wired: {wired}")
        if searched:
            listed = ", ".join(f"{arm} {n}" for arm, n in gaps.items()) or "none"
            typer.echo(f"Searched questions an arm gave nothing to (of {searched}): {listed}")
    if stopped:
        typer.echo(f"Stopped: one more question could pass the ceiling ${ceiling:.2f}.")
    typer.echo(f"State: {state}, {len(traces)} of {n_set} questions of the set")
    if info.manifest is not None:
        typer.echo(f"Manifest: {info.manifest.identity()}")
        if info.manifest.dirty:
            typer.echo(
                f"Not a commit's run: {len(info.manifest.dirty)} files under src, prompts, "
                f"config or uv.lock differ from {info.manifest.git}."
            )
    _show(row)
    if history:
        runner.append_history(row)
        typer.echo(f"Row added to {runner.HISTORY}")


def _compared(base: runner.RunInfo, new: runner.RunInfo) -> list[runner.Comparison]:
    """Two runs of the same set and part, every measure question by question."""
    invented = base.invented or new.invented
    questions = _with_twins(load_set(Path(new.set_path)), invented)
    old, now = runner.load_traces(base.run_id), runner.load_traces(new.run_id)
    found = _found([*old, *now], invented, runner.runs_dir() / new.run_id)
    return runner.compare_runs(questions, old, now, found, _same_text(questions, invented))


def _set_files() -> dict[str, Path]:
    """Every evaluation set a gate or a report reads, by the name people use for it."""
    from vedic.evals import gate, redteam

    return {
        "smoke": SMOKE_FILE,
        "regression360": MAPPED_FILE,
        "sanskrit100": SANSKRIT_FILE,
        human.SET_NAME: human.questions_path(),
        "exact-v0 references": exact.REFERENCES_FILE,
        "exact-v0 pasted": exact.local_dir() / exact.PASTED_FILE,
        "exact-v0 lists": exact.local_dir() / exact.LISTS_FILE,
        "check-v0 points": check.set_dir() / check.POINTS_FILE,
        "red-team pack": redteam.pack_path(),
        "gate outcomes": gate.EXPECTED,
    }


def sets_report(files: Mapping[str, Path]) -> list[tuple[str, str]]:
    """Each set and what is there: its rows and a hash of the file, or MISSING, said plainly, so
    a gate that could not run for want of its set is never read as a gate that passed."""
    rows: list[tuple[str, str]] = []
    for name, path in files.items():
        if not path.is_file():
            rows.append((name, "MISSING"))
            continue
        raw = path.read_bytes()
        if path.suffix == ".json":
            body = json.loads(raw.decode("utf-8"))
            count = len(body) if isinstance(body, list) else 1
        else:
            count = sum(1 for line in raw.decode("utf-8").split("\n") if line.strip())
        rows.append((name, f"{count} rows, sha {hashlib.sha256(raw).hexdigest()[:16]}"))
    return rows


@app.command("manifest")
def manifest_command(
    max_usd: MaxUsd = None,
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
) -> None:
    """What a run on this laptop would record before its first question, and every evaluation
    set, present or missing. It reads files, the library's passage IDs and Qdrant's list of
    collections. No model call, no cost. The wired arms and settings are recorded by a run
    itself, because only a built service knows them."""
    if scope not in ("mini", "full"):
        refuse("scope must be mini or full")
    _estimate(0, 0, 0.0, "reads files, passage IDs and collection names, no model call", "items")
    approve(0.0, max_usd, cannot_spend=True)
    made = asyncio.run(
        manifests.build(
            question_set={},
            scope=scope,
            invented=False,
            arms_enabled=runner.enabled_arms(),
            llm_mode=recording.current_mode(),
        )
    )
    typer.echo(f"Commit {made.git}; code {made.code}; packages {made.packages_lock}")
    if made.dirty:
        typer.echo(f"  {len(made.dirty)} files differ from the commit: {', '.join(made.dirty)}")
    typer.echo("  " + ", ".join(f"{name} {version}" for name, version in made.packages.items()))
    typer.echo("Settings files: " + ", ".join(f"{k} {v}" for k, v in made.config.items()))
    typer.echo(f"Prompts: {len(made.prompts)} files")
    typer.echo("Roles:")
    for name, role in made.models.items():
        thinking = "no thinking" if role["no_thinking"] else f"effort {role['effort']}"
        typer.echo(f"  {name:<16} {role['model']}  {thinking}  max {role['max_tokens']}")
    typer.echo(f"Embedding: {made.embedding}")
    typer.echo(f"Library ({scope}): {made.corpus}")
    typer.echo("Keyword builds in use:" + ("" if made.keyword else " none"))
    for name, entry in made.keyword.items():
        typer.echo(f"  {name:<18} {entry}")
    typer.echo("Vector collections behind the aliases:" + ("" if made.dense else " none"))
    for alias, entry in made.dense.items():
        typer.echo(f"  {alias:<18} {entry}")
    enabled = ", ".join(made.arms_enabled)
    typer.echo(f"Search arms config/pipeline.yaml enables: {enabled}")
    dense_arms = [arm for arm in made.arms_enabled if arm.startswith("dense")]
    if dense_arms and not any("collection" in entry for entry in made.dense.values()):
        typer.echo(
            f"  LEXICAL FALLBACK: {', '.join(dense_arms)} enabled, but no vector collection "
            f"answers for {scope}. A service started now searches by keywords only."
        )
    typer.echo("Evaluation sets:")
    missing = 0
    for name, what in sets_report(_set_files()):
        missing += what == "MISSING"
        typer.echo(f"  {name:<22} {what}")
    if missing:
        typer.echo(f"{missing} evaluation sets are MISSING on this laptop.")


def _how_they_differ(base: runner.RunInfo, new: runner.RunInfo) -> list[str]:
    """What a reader must know before reading two runs as like for like: how each run stands,
    and every part of what they ran on that differs. A comparison is meant to differ in the one
    thing it tests; this names every other thing too."""
    lines: list[str] = []
    states = [runner.run_state(runner.runs_dir() / info.run_id) for info in (base, new)]
    same_part = states == ["partial", "partial"] and base.n_questions == new.n_questions
    if same_part:
        # Two runs of the same first questions, such as the 80 of regression360: said once.
        lines.append(
            f"  Both runs asked the first {new.n_questions} of the set's "
            f"{new.n_set or '?'} questions."
        )
    for info in (base, new):
        state = runner.run_state(runner.runs_dir() / info.run_id)
        if state != "completed" and not same_part:
            done = runner.traces_done(runner.runs_dir() / info.run_id)
            lines.append(
                f"  Run {info.run_id} is {state}: {done} of {info.n_set or info.n_questions} "
                "questions. Only the questions both runs answered are compared."
            )
    if base.manifest is None or new.manifest is None:
        without = [i.run_id for i in (base, new) if i.manifest is None]
        lines.append(
            f"  No manifest for {', '.join(without)} (a run from before 2 Dec): its prompts, "
            "models, library and indexes cannot be compared. Not a verified like-for-like pair."
        )
        return lines
    changed = manifests.differences(base.manifest, new.manifest)
    if changed:
        lines.append("  The two runs differ in what they ran on:")
        lines += [f"    {line}" for line in changed]
    else:
        lines.append(f"  The two runs ran on the same thing (manifest {new.manifest.identity()}).")
    return lines


@app.command()
def compare(
    base: Annotated[str, typer.Option(help="The base run's ID.")],
    new: Annotated[str, typer.Option(help="The new run's ID.")],
    max_usd: MaxUsd = None,
) -> None:
    """Compare two runs of the same set, question by question. Costs nothing."""
    old_info, new_info = runner.load_info(base), runner.load_info(new)
    if Path(old_info.set_path).name != Path(new_info.set_path).name:
        refuse("the two runs answered different question sets")
    if old_info.part != new_info.part:
        refuse("the two runs used different parts of the set")
    _estimate(new_info.n_questions, 0, 0.0, "reads two runs' traces, no model call")
    approve(0.0, max_usd, cannot_spend=True)
    rows = _compared(old_info, new_info)
    typer.echo(f"Base {base}  ->  new {new}")
    for line in _how_they_differ(old_info, new_info):
        typer.echo(line)
    typer.echo(f"  {'measure':<20} {'n':>4} {'base':>7} {'new':>7} {'wins':>5} {'loses':>5}  p")
    for c in rows:
        b = "-" if c.base_share is None else f"{c.base_share:.3f}"
        w = "-" if c.new_share is None else f"{c.new_share:.3f}"
        verdict = "real" if c.real else "noise"
        typer.echo(
            f"  {c.measure:<20} {c.n:>4} {b:>7} {w:>7} {c.new_wins:>5} {c.new_loses:>5}"
            f"  {c.p_value:.4f} {verdict}"
        )


# ---------------------------------------------------------------- the judge (task D1.5)


def _cases(run_id: str) -> list[judging.Case]:
    """A run's answers with their questions. Every question of regression360 and smoke was
    written from a passage, so it is answerable. A set that people wrote carries its own flag."""
    info = runner.load_info(run_id)
    if info.invented:
        refuse("an invented run cites no library passage: nothing to judge")
    questions = {q.qid: q for q in load_set(Path(info.set_path))}
    return [
        judging.Case(
            qid=a.qid,
            question=questions[a.qid].question,
            answerable=q.answerable if isinstance(q := questions[a.qid], HumanQuestion) else True,
            decision=a.decision,
            sentences=a.sentences,
        )
        for a in runner.load_answers(run_id)
    ]


def _sources(cases: Sequence[judging.Case]) -> Mapping[str, judging.Source]:
    ids = sorted({p for case in cases for p in judging.cited_ids(case.sentences)})
    return judging.library_sources(ids) if ids else {}


@app.command()
def judge(
    run: Annotated[str, typer.Option(help="The run's ID.")],
    max_usd: MaxUsd = None,
    wait_min: Annotated[float, typer.Option(min=0.0, help="Minutes to wait for the batch.")] = 30.0,
    history: Annotated[
        bool, typer.Option(help="Append the judged row to evals/history.csv. Session D only.")
    ] = False,
) -> None:
    """Mark a run's answers with the judge, Opus through the batch API at half price."""
    folder = runner.runs_dir() / run
    cases = _cases(run)
    sources = _sources(cases)
    batch, _ = judging.items(cases, sources)
    resumed = (folder / judging.JOB_FILE).exists()
    mode = recording.current_mode()
    cannot_spend = mode == "replay" or resumed or not batch
    tokens, usd = (0, 0.0) if cannot_spend else judging.estimate(batch)
    if resumed:
        how = "resumes the batch this run already submitted, no new spend"
    else:
        how = f"{judging.PROMPT.label} on the batch API, worst case at half price, mode {mode}"
    _estimate(len(batch), tokens, usd, how, unit="answers to mark")
    if usd:
        typer.echo(
            f"The daily cap must have room for ${cents_up(judging.cap_hold(usd)):.2f}: the "
            "gateway holds a batch's worst case with no discount until it is fetched (rule 4)."
        )
    approve(usd, max_usd, cannot_spend=cannot_spend)
    try:
        # The batch's calls carry the run's name, so the call log says what they marked.
        with ledger.tagged(f"judge-{run}"):
            marks = asyncio.run(judging.judge_cases(cases, sources, folder, wait_s=wait_min * 60))
    except judging.NotDone as error:
        typer.echo(
            f"The batch {error.job_id} has not ended. Run the same command again later: it "
            "resumes that batch and pays nothing twice."
        )
        raise typer.Exit(3) from error
    marked = judging.label_all(cases, marks)
    judging.write_marks(marked, folder)
    shares = judging.label_shares(marked)
    summary_path = folder / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    row = dict(summary["summary"])
    row.update({name: shares[name] for name in judging.LABELS})
    row["judge"] = judging.judge_name()
    extra = ("unmarked", "by_code", "errors")
    counted = [f"{name}={shares[name]}" for name in extra if shares[name]]
    if counted:
        row["notes"] = "; ".join(p for p in (row.get("notes"), *counted) if p)
    summary["summary"] = row
    summary["labels"] = shares
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    typer.echo(f"Marked {len(marks)} answers of run {run}; labels in {folder / judging.MARKS_FILE}")
    for name in (*judging.LABELS, *extra):
        typer.echo(f"  {name:<16} {shares[name]}")
    if history:
        runner.append_history(row)
        typer.echo(f"Row added to {runner.HISTORY}")


def _summary_cases(run: str) -> list[summary_judging.SummaryCase]:
    """The answers of a --summary run whose summary was shown, with their questions."""
    info = runner.load_info(run)
    if not info.summary:
        refuse(f"run {run} was made without --summary: it has no summary to judge")
    questions = {q.qid: q for q in load_set(Path(info.set_path))}
    traces = {t.qid: t for t in runner.load_traces(run)}
    return [
        summary_judging.SummaryCase(
            qid=a.qid,
            question=questions[a.qid].question,
            language=traces[a.qid].language or "en",
            deep=traces[a.qid].deep_parts is not None,
            statements=a.sentences,
            summary=a.summary,
        )
        for a in runner.load_answers(run)
        if a.summary and a.qid in traces
    ]


@app.command("judge-summary")
def judge_summary(
    run: Annotated[str, typer.Option(help="A run made with --summary.")],
    max_usd: MaxUsd = None,
    wait_min: Annotated[float, typer.Option(min=0.0, help="Minutes to wait for the batch.")] = 30.0,
) -> None:
    """D-78's measure (f): Opus marks each summary a --summary run showed, against the
    statements it rests on, through the batch API at half price. Never in history.csv."""
    folder = runner.runs_dir() / run
    cases = _summary_cases(run)
    ids = sorted({c.passage_id for case in cases for s in case.statements for c in s.citations})
    titles = summary_judging.library_titles(ids) if ids else {}
    batch, _ = summary_judging.items(cases, titles)
    resumed = (folder / summary_judging.JOB_FILE).exists()
    mode = recording.current_mode()
    cannot_spend = mode == "replay" or resumed or not batch
    tokens, usd = (0, 0.0) if cannot_spend else summary_judging.estimate(batch)
    if resumed:
        how = "resumes the batch this run already submitted, no new spend"
    else:
        how = (
            f"{summary_judging.PROMPT.label} on the batch API, worst case at half price, "
            f"mode {mode}"
        )
    _estimate(len(batch), tokens, usd, how, unit="summaries to mark")
    if usd:
        typer.echo(
            f"The daily cap must have room for ${cents_up(judging.cap_hold(usd)):.2f}: the "
            "gateway holds a batch's worst case with no discount until it is fetched (rule 4)."
        )
    approve(usd, max_usd, cannot_spend=cannot_spend)
    try:
        # The batch's calls carry the run's name, so the call log says what they marked.
        with ledger.tagged(f"judge-summary-{run}"):
            marks = asyncio.run(
                summary_judging.judge_summaries(cases, titles, folder, wait_s=wait_min * 60)
            )
    except summary_judging.NotDone as error:
        typer.echo(
            f"The batch {error.job_id} has not ended. Run the same command again later: it "
            "resumes that batch and pays nothing twice."
        )
        raise typer.Exit(3) from error
    marked = summary_judging.label_all(cases, marks)
    summary_judging.write_marks(marked, folder)
    shares = summary_judging.shares(marked)
    summary_path = folder / "summary.json"
    if summary_path.exists():
        body = json.loads(summary_path.read_text(encoding="utf-8"))
        body["summary_judge"] = shares
        text = json.dumps(body, indent=2, ensure_ascii=False) + "\n"
        summary_path.write_text(text, encoding="utf-8")
    marks_path = folder / summary_judging.MARKS_FILE
    typer.echo(f"Marked {len(marks)} summaries of run {run}; in {marks_path}")
    for name in summary_judging.LABELS:
        typer.echo(f"  {name:<10} {shares[name]}")
    typer.echo(f"  right share of those judged: {shares['right_share']}")
    typer.echo(f"  coverage {shares['coverage']}")
    typer.echo(f"  sentence marks failed {shares['sentences_failed']}")


def _run_marks(run: str) -> dict[str, judging.Marked]:
    path = runner.runs_dir() / run / judging.MARKS_FILE
    if not path.exists():
        refuse(f"run {run} is not judged: its answers that do not change would have no mark")
    lines = path.read_text(encoding="utf-8").split("\n")
    marked = (judging.Marked.model_validate_json(line) for line in lines if line.strip())
    return {m.qid: m for m in marked}


@app.command("replay-checks")
def replay_checks(
    run: Annotated[str, typer.Option(help="A judged run whose shown sentences are checked again.")],
    replay_id: Annotated[str, typer.Option(help="The replay's folder, beside the runs.")],
    without_first: Annotated[
        str,
        typer.Option(
            help="Question IDs, comma-separated, replayed a second time without their first "
            "shown sentence."
        ),
    ] = "",
    max_usd: MaxUsd = None,
    wait_min: Annotated[float, typer.Option(min=0.0, help="Minutes to wait for the batch.")] = 30.0,
    control: Annotated[
        bool,
        typer.Option(
            help="Mark the touched answers again exactly as the run showed them, and nothing "
            "else: how far the judge moves on its own."
        ),
    ] = False,
    only: Annotated[
        str,
        typer.Option(
            help="Question IDs, comma-separated: of the answers the check touches, only these "
            "are replayed and judged; every other answer keeps its mark."
        ),
    ] = "",
) -> None:
    """Session C's attribution check, as the code is now, over a judged run's shown sentences
    (C4.2). The answers that change go to judge/v1; every other answer keeps its mark. With
    --control, the same answers are marked again unchanged instead, in a folder of its own.
    With --only, only the named answers are replayed: what a new rule adds, when the rest of
    the check was judged before (C4.2 gap 2)."""
    from vedic.contracts.models import Passage
    from vedic.db.lib_read import passages_by_ids
    from vedic.evals import replay

    marks_before = _run_marks(run)
    base = {c.qid: c for c in _cases(run)}
    answers = runner.load_answers(run)
    traces = {t.qid: t for t in runner.load_traces(run)}
    ids = sorted({c.passage_id for a in answers for s in a.sentences for c in s.citations})
    rows = passages_by_ids(ids) if ids else {}
    passages = {p: Passage.model_validate(row.model_dump()) for p, row in rows.items()}
    asked = {q.strip() for q in without_first.split(",") if q.strip()}
    named = {q.strip() for q in only.split(",") if q.strip()}
    unknown = sorted((asked | named) - base.keys())
    if unknown:
        refuse(f"not in run {run}: {', '.join(unknown)}")
    if named and asked - named:
        refuse("--without-first names a question --only leaves out")
    changed: list[replay.Replayed] = []
    seconds: list[replay.Replayed] = []
    for answer in answers:
        trace = traces[answer.qid]
        done = replay.replay(answer, trace, passages)
        if done is not None and done.dropped:
            changed.append(done)
        if answer.qid in asked:
            second = replay.replay(answer, trace, passages, without_first=True)
            if second is None:
                refuse(f"{answer.qid} has no model sentence to leave out")
            seconds.append(second)
    in_all = len(changed)
    not_touched: list[str] = []
    if named:
        not_touched = sorted(named - {r.qid for r in changed})
        changed = [r for r in changed if r.qid in named]
        typer.echo(
            f"The check touches {in_all} answers of {len(answers)}; --only replays "
            f"{len(changed)} of them, and every other answer keeps its mark."
        )
        if not_touched:
            typer.echo(f"Named, but the check does not touch them: {', '.join(not_touched)}")
    to_partial = sorted(
        r.qid for r in changed if r.decision == "partial" and base[r.qid].decision == "answered"
    )
    emptied = sorted(r.qid for r in (*changed, *seconds) if r.decision == "declined")
    typer.echo(f"Touched: {len(changed)} answers of {len(answers)}, {len(to_partial)} to partial")
    typer.echo("  " + " ".join(f"{r.qid}:{replay.positions(r.dropped)}" for r in changed))
    if seconds:
        typer.echo(f"Without the first shown sentence: {len(seconds)}")
        typer.echo("  " + " ".join(f"{r.qid}:{replay.positions(r.dropped)}" for r in seconds))
    if emptied:
        typer.echo(f"Emptied, so declined: {', '.join(emptied)}")

    def case(r: replay.Replayed, qid: str) -> judging.Case:
        update = {"qid": qid, "decision": r.decision, "sentences": r.sentences}
        return base[r.qid].model_copy(update=update)

    if control:
        cases = [base[r.qid] for r in changed]  # as the run showed them
    else:
        cases = [case(r, r.qid) for r in changed]
        cases += [case(r, r.qid + replay.WITHOUT) for r in seconds]
    sources = _sources(cases)
    batch, _ = judging.items(cases, sources)
    folder = runner.runs_dir().parent / "replays" / replay_id
    resumed = (folder / judging.JOB_FILE).exists()
    mode = recording.current_mode()
    cannot_spend = mode == "replay" or resumed or not batch
    tokens, usd = (0, 0.0) if cannot_spend else judging.estimate(batch)
    if resumed:
        how = "resumes the batch this replay already submitted, no new spend"
    else:
        how = f"{judging.PROMPT.label} on the batch API, worst case at half price, mode {mode}"
    _estimate(len(batch), tokens, usd, how, unit="changed answers to mark")
    if usd:
        typer.echo(
            f"The daily cap must have room for ${cents_up(judging.cap_hold(usd)):.2f}: the "
            "gateway holds a batch's worst case with no discount until it is fetched (rule 4)."
        )
    approve(usd, max_usd, cannot_spend=cannot_spend)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with ledger.tagged(f"judge-replay-{replay_id}"):
            marks = asyncio.run(judging.judge_cases(cases, sources, folder, wait_s=wait_min * 60))
    except judging.NotDone as error:
        typer.echo(
            f"The batch {error.job_id} has not ended. Run the same command again later: it "
            "resumes that batch and pays nothing twice."
        )
        raise typer.Exit(3) from error
    marked = judging.label_all(cases, marks)
    judging.write_marks(marked, folder)
    new = {m.qid: m.label for m in marked}
    before = {qid: m.label for qid, m in marks_before.items()}
    if control:
        moved = replay.flips(before, new)
        report = folder / "control.json"
        body_control = {
            "run": run,
            "replay": replay_id,
            "git": versions()["git"],
            "judge": judging.PROMPT.label,
            "judged": len(batch),
            "flips": moved,
            "labels": {q: {"run": before.get(q), "again": label} for q, label in new.items()},
        }
        report.write_text(json.dumps(body_control, indent=2) + "\n", encoding="utf-8")
        typer.echo(f"Marked {len(marks)} unchanged answers again. Report: {report}")
        for pair, n in moved.items():
            typer.echo(f"  {pair:<32} {n}")
        return
    ends = replay.readings(
        before,
        {r.qid: new[r.qid] for r in changed},
        {r.qid: new[r.qid + replay.WITHOUT] for r in seconds},
    )
    # The question's group in the set (regression360: hi, en, hi_roman, sa_quote), and the
    # Hindi questions apart from the rest, as C's line of C4.2 reads them.
    groups = {qid: traces[qid].group for qid in base}
    hindi_apart = {qid: "hi" if g == "hi" else "not_hi" for qid, g in groups.items()}
    every = {"run": before, **ends}
    tallies = {end: replay.counts(ls, groups, judging.LABELS) for end, ls in every.items()}
    apart = {end: replay.counts(ls, hindi_apart, judging.LABELS) for end, ls in every.items()}
    shown = [r.qid for r in (*changed, *seconds)]
    body = {
        "run": run,
        "replay": replay_id,
        "git": versions()["git"],
        "check": "vedic.answer.checks.points_elsewhere",
        "judge": judging.PROMPT.label,
        "touched": {r.qid: list(r.dropped) for r in changed},
        "only": sorted(named) or None,  # --only: the rest of the check keeps the run's marks
        "touched_in_all": in_all,
        "named_not_touched": not_touched,
        "without_first": {r.qid: list(r.dropped) for r in seconds},
        "to_partial": to_partial,
        "emptied": emptied,
        "judged": len(batch),
        "counts": tallies,
        "counts_hindi_apart": apart,
        "labels": replay.labels_of(shown, before, ends),
    }
    report = folder / "replay.json"
    report.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"Marked {len(marks)} answers. Report: {report}")
    for end, tally in apart.items():
        for group, labels in tally.items():
            line = "  ".join(f"{name} {n}" for name, n in labels.items())
            typer.echo(f"  {end:<14} {group:<9} {line}")


@app.command("replay-deep")
def replay_deep(
    run: Annotated[str, typer.Option(help="A judged run whose deep answers are checked again.")],
    replay_id: Annotated[str, typer.Option(help="The replay's folder, beside the runs.")],
    prompt: Annotated[
        int,
        typer.Option(
            "--prompt",
            min=1,
            help="The check_deep prompt version: 1 is the live one (the control of the "
            "check), 2 the passages rule.",
        ),
    ],
    max_usd: MaxUsd = None,
    wait_min: Annotated[float, typer.Option(min=0.0, help="Minutes to wait for the batch.")] = 30.0,
    control: Annotated[
        bool,
        typer.Option(
            help="Mark the answers this replay changed again exactly as the run showed them, "
            "in its folder `control`: how far the judge moves on its own. No check is asked."
        ),
    ] = False,
) -> None:
    """Session C's deep check, replayed over a judged run's deep answers (C4.2, C's line
    c033bd4): one `check_deep` call per shown deep answer at the named prompt version, the
    sentences it does not support dropped, the decision taken again, and only the answers that
    change sent to judge/v1. Every other answer keeps its mark. The verdicts are kept in the
    replay's folder, so a second start, or --control, asks no check again."""
    from collections import Counter

    from vedic.answer.references import document_titles
    from vedic.answer.services import db_works
    from vedic.contracts.models import Passage
    from vedic.db.lib_read import passages_by_ids
    from vedic.evals import deep_replay, replay
    from vedic.llm.prompts import load_prompt

    version = ("check_deep", prompt)
    try:
        label = load_prompt(version).ref.label
    except Exception as error:  # a version with no file: refused before anything is asked
        refuse(f"--prompt {prompt}: {error}")
    marks_before = _run_marks(run)
    base = {c.qid: c for c in _cases(run)}
    traces = {t.qid: t for t in runner.load_traces(run)}
    deep = deep_replay.deep_answers(runner.load_answers(run), traces)
    if not deep:
        refuse(f"run {run} has no deep answer to check again")
    by_qid = {a.qid: a for a in deep}
    ids = sorted({c.passage_id for a in deep for s in a.sentences for c in s.citations})
    rows = passages_by_ids(ids) if ids else {}
    passages = {p: Passage.model_validate(row.model_dump()) for p, row in rows.items()}
    works = db_works(sorted({p.work_id for p in passages.values()}))
    titles = document_titles(list(passages.values()), works)

    folder = runner.runs_dir().parent / "replays" / replay_id
    verdicts_file = folder / "verdicts.json"
    kept_verdicts = verdicts_file.exists()
    checked: list[deep_replay.Checked] = []
    if kept_verdicts:
        held = json.loads(verdicts_file.read_text(encoding="utf-8"))
        if held.get("run") != run or held.get("prompt") != label:
            refuse(f"{verdicts_file} holds {held.get('run')} at {held.get('prompt')}, not this")
        checked = [deep_replay.Checked.model_validate(c) for c in held["checked"]]
    elif control:
        refuse(f"--control reads the verdicts of replay {replay_id}, and it has none yet")
    judge_folder = folder / "control" if control else folder
    resumed = (judge_folder / judging.JOB_FILE).exists()
    mode = recording.current_mode()

    # Before anything is asked: the checks not kept yet, and the judge at its worst, as if
    # every deep answer changed.
    to_check = 0 if kept_verdicts else len(deep)
    worst_cases = [base[a.qid] for a in deep]
    worst_batch, _ = judging.items(worst_cases, _sources(worst_cases))
    judge_tokens, judge_usd = (0, 0.0) if resumed else judging.estimate(worst_batch)
    usd = to_check * deep_replay.USD_PER_CHECK + judge_usd
    tokens = to_check * deep_replay.TOKENS_PER_CHECK + judge_tokens
    cannot_spend = mode == "replay" or usd == 0
    if cannot_spend:
        usd, tokens = 0.0, 0
    how = (
        f"{to_check} {label} calls (none if kept) at about ${deep_replay.USD_PER_CHECK} each, "
        f"then {judging.PROMPT.label} on the batch API for the changed answers, at most all "
        f"{len(deep)}; mode {mode}"
    )
    _estimate(len(deep), tokens, usd, how, unit="deep answers")
    if judge_usd and not cannot_spend:
        typer.echo(
            f"The daily cap must have room for ${cents_up(judging.cap_hold(judge_usd)):.2f} "
            "for the judge's batch: the gateway holds a batch's worst case until it is fetched."
        )
    approve(usd, max_usd, cannot_spend=cannot_spend)
    folder.mkdir(parents=True, exist_ok=True)

    if not kept_verdicts:
        with ledger.tagged(f"replay-deep-{replay_id}"):
            checked = asyncio.run(deep_replay.check_all(deep, titles, version))
        body_verdicts = {
            "run": run,
            "prompt": label,
            "checked": [c.model_dump() for c in checked],
        }
        verdicts_file.write_text(json.dumps(body_verdicts, indent=2) + "\n", encoding="utf-8")
    failed = sorted(c.qid for c in checked if c.failed is not None)
    replays = [deep_replay.replay(by_qid[c.qid], traces[c.qid], c, passages) for c in checked]
    changed = [r for r in replays if r is not None and r.dropped]
    why: Counter[str] = Counter()
    for r in changed:
        why.update(r.why)
    to_partial = sorted(
        r.qid for r in changed if r.decision == "partial" and base[r.qid].decision == "answered"
    )
    emptied = sorted(r.qid for r in changed if r.decision == "declined")
    typer.echo(
        f"Checked {len(checked) - len(failed)} of {len(deep)} deep answers at {label}; "
        f"failed calls {len(failed)}, kept as the run showed them."
    )
    typer.echo(
        f"Touched: {len(changed)} answers, {len(to_partial)} to partial, {len(emptied)} "
        f"emptied; dropped by support {why['support']}, unchecked {why['unchecked']}, "
        f"attribution {why['attribution']}"
    )
    typer.echo("  " + " ".join(f"{r.qid}:{replay.positions(r.dropped)}" for r in changed))

    if control:
        cases = [base[r.qid] for r in changed]  # as the run showed them
    else:
        cases = [
            base[r.qid].model_copy(update={"decision": r.decision, "sentences": r.sentences})
            for r in changed
        ]
    judge_folder.mkdir(parents=True, exist_ok=True)
    if cases:
        sources = _sources(cases)
        try:
            with ledger.tagged(f"judge-replay-{replay_id}{'-control' if control else ''}"):
                marks = asyncio.run(
                    judging.judge_cases(cases, sources, judge_folder, wait_s=wait_min * 60)
                )
        except judging.NotDone as error:
            typer.echo(
                f"The batch {error.job_id} has not ended. Run the same command again later: it "
                "resumes that batch and pays nothing twice."
            )
            raise typer.Exit(3) from error
        marked = judging.label_all(cases, marks)
        judging.write_marks(marked, judge_folder)
        new = {m.qid: m.label for m in marked}
    else:
        new = {}
    before = {qid: m.label for qid, m in marks_before.items()}
    groups = {qid: traces[qid].group for qid in base}
    deep_qids = {a.qid for a in deep}
    on_deep = {q: label for q, label in before.items() if q in deep_qids}
    if control:
        body: dict[str, Any] = {
            "run": run,
            "replay": replay_id,
            "git": versions()["git"],
            "judge": judging.PROMPT.label,
            "judged": len(cases),
            "flips": replay.flips(before, new),
            "labels": {q: {"run": before.get(q), "again": label} for q, label in new.items()},
        }
        report = judge_folder / "control.json"
    else:
        after = {**before, **new}
        body = {
            "run": run,
            "replay": replay_id,
            "git": versions()["git"],
            "check": label,
            "judge": judging.PROMPT.label,
            "deep_answers": len(deep),
            "failed_calls": failed,
            "verdicts": deep_replay.verdict_counts(checked, by_qid),
            "dropped_by": dict(why),
            "touched": {r.qid: list(r.dropped) for r in changed},
            "to_partial": to_partial,
            "emptied": emptied,
            "judged": len(cases),
            "flips": replay.flips(before, new),
            "counts": {
                "run": replay.counts(before, groups, judging.LABELS),
                "replayed": replay.counts(after, groups, judging.LABELS),
            },
            "counts_deep": {
                "run": replay.counts(on_deep, groups, judging.LABELS),
                "replayed": replay.counts({q: after[q] for q in on_deep}, groups, judging.LABELS),
            },
            "labels": {q: {"run": before.get(q), "replayed": label} for q, label in new.items()},
        }
        report = folder / "replay.json"
    report.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"Marked {len(new)} answers. Report: {report}")
    for pair, n in body["flips"].items():
        typer.echo(f"  {pair:<32} {n}")


@app.command()
def sheet(
    run: Annotated[str, typer.Option(help="The run's ID.")],
    max_usd: MaxUsd = None,
    n: Annotated[int, typer.Option(min=1, help="How many answers to put on the sheet.")] = 50,
) -> None:
    """A marking sheet of a run's answers for people, beside the run. Costs nothing."""
    cases = judging.pick_for_sheet(_cases(run), n)
    path = runner.runs_dir() / run / f"sheet_{len(cases)}.csv"
    _estimate(len(cases), 0, 0.0, "writes a sheet from the run's answers, no model call", "answers")
    approve(0.0, max_usd, cannot_spend=True)
    if path.exists():
        typer.echo(f"Not written: {path} is already there, and people may have marked it.")
        raise typer.Exit(2)
    judging.write_sheet(cases, _sources(cases), path)
    typer.echo(f"Sheet of {len(cases)} answers: {path}")


@app.command()
def agree(
    run: Annotated[str, typer.Option(help="The judged run's ID.")],
    marked_sheet: Annotated[
        Path,
        typer.Option(
            "--sheet",
            help="The marked sheet: people's, or the second model's (GPT, D-70) when its "
            "marked_by names gpt.",
        ),
    ],
    max_usd: MaxUsd = None,
) -> None:
    """How often the judge's labels on a run agree with a second set of marks: people's, or
    the second model's (the lead's decision of 3 Dec, D-70). Costs nothing."""
    marks = judging.read_sheet(marked_sheet)
    try:
        by = judging.marked_by(marked_sheet)
    except ValueError as error:
        refuse(str(error))
    names = judging.markers(marked_sheet)
    _estimate(len(marks), 0, 0.0, "compares two sets of labels, no model call", "marked answers")
    approve(0.0, max_usd, cannot_spend=True)
    folder = runner.runs_dir() / run
    with (folder / judging.MARKS_FILE).open(encoding="utf-8") as handle:
        judged = [judging.Marked.model_validate_json(line) for line in handle if line.strip()]
    result = judging.agreement({m.qid: m.label for m in judged}, marks, marked_by=by, markers=names)
    (folder / "agreement.json").write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    who = {
        "second_model": f"marked by the second model ({', '.join(names)}), not by people",
        "people": f"marked by people ({', '.join(names)})",
        "unnamed": "marked by someone the sheet does not name",
    }[by]
    share = "-" if result.share is None else f"{result.share:.2f}"
    typer.echo(f"Agree on {result.agree} of {result.n} answers, {who}: {share}")
    typer.echo(f"Judge: {judging.judge_name(result)}")
    for pair, count in result.differences.items():
        typer.echo(f"  {pair}: {count}")
    for qid, pair in sorted(result.disagreements.items()):
        typer.echo(f"  {qid}  {pair}")


REJUDGE_DIR = "rejudge"
_DRAW = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


@app.command()
def rejudge(
    run: Annotated[str, typer.Option(help="The judged run whose answers are marked again.")],
    marked_sheet: Annotated[
        Path,
        typer.Option(
            "--sheet",
            help="A marked sheet of the run: only its answers are judged again, and the new "
            "labels are compared with its marks.",
        ),
    ],
    draw: Annotated[
        str,
        typer.Option(
            help="This draw's name, such as d1. A new name is a fresh batch; the same name "
            "resumes its batch and pays nothing twice."
        ),
    ],
    prompt_version: Annotated[
        int, typer.Option("--prompt-version", min=1, help="prompts/judge/v<N>.md.")
    ] = judging.PROMPT.version,
    max_usd: MaxUsd = None,
    wait_min: Annotated[float, typer.Option(min=0.0, help="Minutes to wait for the batch.")] = 30.0,
) -> None:
    """Judge a sheet's answers again, as a measure of the judge (judge v2's line, 5 Dec): into
    `rejudge/<judge>-<draw>/` beside the run, never into the run's own marks, never into
    evals/history.csv. Prints the agreement with the sheet's marks and with the run's judge."""
    if not _DRAW.match(draw):
        refuse(f"--draw is lower-case letters, digits and hyphens, such as d1, not {draw!r}")
    try:
        prompt = judging.prompt_ref(prompt_version)
    except Exception as error:  # the gateway's error names the missing file
        refuse(str(error))
    sheet = judging.read_sheet(marked_sheet)
    try:
        by = judging.marked_by(marked_sheet)
    except ValueError as error:
        refuse(str(error))
    folder = runner.runs_dir() / run
    if not (folder / judging.MARKS_FILE).is_file():
        refuse(f"run {run} has no marks: judge it first")
    every = {case.qid: case for case in _cases(run)}
    absent = sorted(q for q in sheet if q not in every or not judging.needs_judge(every[q]))
    if absent:
        refuse(f"the sheet names answers the run's judge does not mark: {', '.join(absent[:10])}")
    cases = [every[q] for q in sorted(sheet)]
    sources = _sources(cases)
    out = folder / REJUDGE_DIR / f"{prompt.name}-v{prompt.version}-{draw}"
    batch, _ = judging.items(cases, sources, prompt)
    resumed = (out / judging.JOB_FILE).exists()
    mode = recording.current_mode()
    cannot_spend = mode == "replay" or resumed or not batch
    tokens, usd = (0, 0.0) if cannot_spend else judging.estimate(batch, prompt)
    if resumed:
        how = "resumes the batch this draw already submitted, no new spend"
    else:
        how = f"{prompt.label} on the batch API, worst case at half price, mode {mode}"
    _estimate(len(batch), tokens, usd, how, unit="answers to mark")
    if usd:
        typer.echo(
            f"The daily cap must have room for ${cents_up(judging.cap_hold(usd)):.2f}: the "
            "gateway holds a batch's worst case with no discount until it is fetched (rule 4)."
        )
    approve(usd, max_usd, cannot_spend=cannot_spend)
    out.mkdir(parents=True, exist_ok=True)  # only once the draw may start
    try:
        with ledger.tagged(f"rejudge-{run}-{prompt.name}-v{prompt.version}-{draw}"):
            marks = asyncio.run(
                judging.judge_cases(cases, sources, out, wait_s=wait_min * 60, prompt=prompt)
            )
    except judging.NotDone as error:
        typer.echo(
            f"The batch {error.job_id} has not ended. Run the same command again later: it "
            "resumes that batch and pays nothing twice."
        )
        raise typer.Exit(3) from error
    marked = judging.label_all(cases, marks)
    judging.write_marks(marked, out)
    labels = {m.qid: m.label for m in marked if m.label is not None}
    names = judging.markers(marked_sheet)
    result = judging.agreement(labels, sheet, marked_by=by, markers=names)
    (out / "agreement.json").write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    own = {q: m.label for q, m in _run_marks(run).items() if q in sheet and m.label is not None}
    with_run = judging.agreement(labels, own, marked_by="unnamed")
    counts = Counter(labels.values())
    typer.echo(f"Marked {len(marks)} of {len(cases)} answers again: {out}")
    typer.echo("  " + ", ".join(f"{name} {counts[name]}" for name in judging.LABELS[:3]))
    typer.echo(f"Agree with the sheet on {result.agree} of {result.n} (sheet -> {prompt.label}):")
    for qid, pair in sorted(result.disagreements.items()):
        typer.echo(f"  {qid}  {pair}")
    typer.echo(
        f"Agree with the run's own judge on {with_run.agree} of {with_run.n} "
        f"(run's judge -> {prompt.label}):"
    )
    for qid, pair in sorted(with_run.disagreements.items()):
        typer.echo(f"  {qid}  {pair}")


# ---------------------------------------------------------------- human-v0 (task D2.8)


@app.command("human-pack")
def human_pack(
    max_usd: MaxUsd = None,
    rows: Annotated[int, typer.Option(min=1, help="Rows on the blank sheet.")] = human.BLANK_ROWS,
) -> None:
    """The blank human-v0 sheet and the writers' instructions, in ../vedic-local. Costs nothing."""
    _estimate(rows, 0, 0.0, "writes a blank sheet and a page, no model call", "rows")
    approve(0.0, max_usd, cannot_spend=True)
    try:
        written = human.write_pack(rows=rows)
    except FileExistsError as error:
        typer.echo(f"Not written: {error} is already there, and people may have filled it.")
        raise typer.Exit(2) from error
    for path in written:
        typer.echo(f"Written: {path}")


@app.command("human-load")
def human_load(
    max_usd: MaxUsd = None,
    sheets: Annotated[
        list[Path] | None,
        typer.Option("--sheet", help="A filled sheet. Repeat for several. The pack's by default."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option(help="Where the set goes. human-v0's place in ../vedic-local by default."),
    ] = None,
    held_out: Annotated[
        bool, typer.Option(help="Hold one question in five out, as human-v0 does.")
    ] = True,
) -> None:
    """Check filled sheets in human-v0's format and write the set. Prints counts only. Costs
    nothing. For sanskrit100: --out evals/sets/sanskrit100.jsonl --no-held-out."""
    paths = sheets or [human.set_dir() / human.SHEET_FILE]
    _estimate(len(paths), 0, 0.0, "reads sheets and writes the set, no model call", "sheets")
    approve(0.0, max_usd, cannot_spend=True)
    try:
        questions = human.read_sheet(paths, held_out=held_out)
    except human.SheetError as error:
        typer.echo(f"Not loaded: {len(error.problems)} problems.")
        for problem in error.problems:
            typer.echo(f"  {problem}")
        raise typer.Exit(2) from error
    if not questions:
        typer.echo("Not loaded: no row has a question.")
        raise typer.Exit(2)
    target = human.write_set(questions, out)
    typer.echo(f"Loaded {len(questions)} questions into {target}")
    for name, tally in human.counts(questions).items():
        typer.echo(f"  {name:<12} " + "  ".join(f"{k} {v}" for k, v in tally.items()))


# ---------------------------------------------------------------- exact-v0 (task D2.9)


@app.command("exact-build")
def exact_build(max_usd: MaxUsd = None) -> None:
    """Draw exact-v0 from the full library: references into Git, text items into ../vedic-local.
    Reads session A's mantra table. Costs nothing."""
    _estimate(0, 0, 0.0, "reads the mantra table and writes three files, no model call", "items")
    approve(0.0, max_usd, cannot_spend=True)
    facts = exact.read_facts()
    written = exact.build(facts, fixes=exact.read_fixes(facts))  # D-70, as A's lists read them
    typer.echo(f"From {len(facts)} mantras:")
    typer.echo(f"  reference {written['reference']:>5}  {exact.REFERENCES_FILE}")
    typer.echo(f"  pasted    {written['pasted']:>5}  {exact.local_dir() / exact.PASTED_FILE}")
    typer.echo(f"  lists     {written['lists']:>5}  {exact.local_dir() / exact.LISTS_FILE}")


def _list_reader(scope: str) -> exact.ListReader | None:
    """Session C's list route over session A's reader, as the pipeline wires it. None while
    C's services still hold `no_lists`, that is until A's reader is on main."""
    from vedic.answer.lists import no_lists
    from vedic.answer.services import build_services

    services = asyncio.run(build_services("full" if scope == "full" else "mini"))
    if services.find_list is no_lists:
        return None
    # The whole answer of the route (4.2): the mantras, the count the reply states and each
    # row's first page, so a list with a wrong count or a wrong first page is marked wrong too.
    return exact.list_reader(services.find_list)


def _exact_items() -> list[exact.ExactItem]:
    items = exact.load_items(exact.REFERENCES_FILE)
    for name in (exact.PASTED_FILE, exact.LISTS_FILE):
        path = exact.local_dir() / name
        if path.is_file():
            items.extend(exact.load_items(path))
        else:
            typer.echo(f"No {path}: run exact-build on a laptop with the library.")
    return items


def _exact(items: Sequence[exact.ExactItem], scope: str) -> tuple[dict[str, Any], Path]:
    """exact-v0's items through the code paths: each kind's share and target, and the report."""
    from vedic.search.build import exact_index  # session B's index of session A's table

    index = exact_index("full" if scope == "full" else "mini")
    # D-59 and D-66 by session A's rule, less the mantras D-70 gives a confirmed field (#283)
    facts = exact.read_facts()
    _, left_out = exact.listed_facts(facts, exact.read_fixes(facts))
    results = exact.run_items(items, index, reader=_list_reader(scope), left_out=left_out)
    kinds = exact.report(results)
    body: dict[str, Any] = {
        "set": exact.SET_NAME,
        "scope": scope,
        "git": versions()["git"],
        # the mantras no list may hold: 776 after D-66 (#224), fewer since D-70 (#283)
        "left_out": len(left_out),
        "kinds": kinds,
        "results": [r.model_dump() for r in results],
    }
    path = runner.runs_dir().parent / "exact" / f"{runner.new_run_id(exact.SET_NAME)}.json"
    exact.write_report(body, path)
    return kinds, path


def _extras_line(values: Mapping[str, Any]) -> str:
    """For a kind of list: how many lists hold a mantra the item does not expect, each wrong,
    and for a deity or seer how many show other stored names or hide the item's own (#265),
    which are named and never wrong."""
    parts = []
    held = len(values.get("with_extras") or ())
    if held:
        parts.append(f"{held} list(s) hold an extra mantra: each is wrong")
    others = len(values.get("with_other_forms") or ())
    if others:
        parts.append(f"{others} list(s) show other stored names too: named, not wrong (#265)")
    hidden = len(values.get("own_row_hidden") or ())
    if hidden:
        parts.append(f"{hidden} list(s) show the item's own name past the rows shown: not wrong")
    return "; ".join(parts)


@app.command("exact")
def exact_run(
    max_usd: MaxUsd = None,
    scope: Annotated[str, typer.Option(help="The library: full, as every gate uses.")] = "full",
) -> None:
    """Run exact-v0 through the code paths: session B's reference parser and exact index, and
    session A's list readers when they exist. No model call, no cost."""
    items = _exact_items()
    _estimate(len(items), 0, 0.0, "code paths only, no model call", "items")
    approve(0.0, max_usd, cannot_spend=True)
    if scope not in ("mini", "full"):
        refuse("scope must be mini or full")
    kinds, path = _exact(items, scope)
    typer.echo(f"exact-v0 on the {scope} library, {len(items)} items. Report: {path}")
    for kind, values in kinds.items():
        share = "-" if values["share"] is None else f"{values['share']:.4f}"
        target = "" if values["target"] is None else f"  target {values['target']:.2f}"
        met = {True: "  met", False: "  NOT MET", None: ""}[values["met"]]
        waits = "" if values["checked"] else "  waits for C's list route on main"
        typer.echo(
            f"  {kind:<10} {values['checked']:>5} of {values['n']:<5} {share}{target}{met}{waits}"
        )
        extras = _extras_line(values)
        if extras:
            typer.echo(f"      {extras}")
        if kind in ("reference", "pasted"):
            for style, part in values["styles"].items():
                outside = values["outside_target"].get(style)
                if part["share"] < 1 or outside:
                    note = "  outside the target: " + outside if outside else ""
                    typer.echo(f"      {style:<18} {part['n']:>4}  {part['share']:.4f}{note}")


# ---------------------------------------------------------------- check-v0 (task D2.10)


@app.command("check-build")
def check_build(
    run: Annotated[str, typer.Option(help="A live run whose answers give the points.")],
    max_usd: MaxUsd = None,
) -> None:
    """Points for check-v0 from a run's shown sentences, each with a broken copy, and the sheet
    for people to confirm them. Reads session A's titles. Costs nothing."""
    info = runner.load_info(run)
    if info.invented:
        refuse("an invented run cites no library passage: no points")
    if info.support_check:
        refuse(
            "points come only from a run with --no-support-check: a normal run shows only the "
            "sentences the support check already passed"
        )
    answers = runner.load_answers(run)
    _estimate(
        len(answers), 0, 0.0, "reads a run's answers and makes points, no model call", "answers"
    )
    approve(0.0, max_usd, cannot_spend=True)
    path = check.set_dir() / check.POINTS_FILE
    if path.exists():
        typer.echo(f"Not written: {path} is already there, and people may have confirmed it.")
        raise typer.Exit(2)
    ids = sorted({c.passage_id for a in answers for s in a.sentences for c in s.citations})
    titles = {p: source.title for p, source in judging.library_sources(ids).items()} if ids else {}
    languages = {t.qid: t.language or "" for t in runner.load_traces(run)}
    points = check.build(run, answers, titles, languages)
    if not points:
        typer.echo(f"Not written: run {run} showed no checked sentence with a citation.")
        raise typer.Exit(2)
    check.write_points(points, path)
    check.write_sheet(points, check.set_dir() / check.SHEET_FILE)
    tally = {how: sum(p.how == how for p in points) for how in check.HOWS}
    typer.echo(f"{len(points)} points from run {run} in {path}")
    typer.echo("  " + "  ".join(f"{how} {n}" for how, n in tally.items()))
    typer.echo(f"Sheet for people to confirm: {check.set_dir() / check.SHEET_FILE}")


async def _support_verdict(sentence: Sentence, titles: Mapping[str, str]) -> Support:
    """Session C's support check, with time enough to give its verdict."""
    from vedic.answer.support import check_support

    checked = await check_support(sentence, titles, time_limit_s=check.CHECK_TIME_S)
    return checked.sentence.checks.support


def _support_checker(
    prompt: tuple[str, int], passages: Mapping[str, str]
) -> Callable[[Sentence, Mapping[str, str]], Awaitable[Support]]:
    """Session C's support check with another prompt version (C4.2): `passages` (passage ID
    to its whole text) reach only a version that reads them, and only the cited ones."""
    from vedic.answer.support import check_support

    async def verdict(sentence: Sentence, titles: Mapping[str, str]) -> Support:
        checked = await check_support(
            sentence,
            titles,
            time_limit_s=check.CHECK_TIME_S,
            prompt=prompt,
            passages=passages or None,
        )
        return checked.sentence.checks.support

    return verdict


GATE_USD_PER_QUESTION = 0.03  # a recorded question: understand, select, write, support checks
# A recorded deep case at its token limits (config/models.yaml): understand, the plan (Sonnet,
# 700 out), the writer (Sonnet, 3,000 out), the Opus check (3,000 out) and a gap round of one
# more writer and check. The invented library keeps each input near 1,500 tokens.
GATE_USD_PER_DEEP = 0.21


@app.command("gate")
def gate_command(
    max_usd: MaxUsd = None,
    record: Annotated[
        bool,
        typer.Option(help="Ask the real models once and keep their replies and the outcomes."),
    ] = False,
    update: Annotated[
        bool, typer.Option(help="Keep the replayed outcomes as the new expected ones.")
    ] = False,
    only: Annotated[
        list[str] | None,
        typer.Option(
            "--only",
            help="With --record: record only this case, such as a new one (repeatable). Its "
            "recordings are added and every kept one stays as it is.",
        ),
    ] = None,
) -> None:
    """The CI gate (D2.3): twenty invented questions through session C's pipeline, and the deep
    cases kept so far through its deep path, replayed from tests/fixtures/gate with no paid
    call and compared with the kept outcomes. --record asks the real models, after a prompt
    changed, for the requests not yet recorded (about a US dollar at most): every other call
    replays as kept. --record --only records a new case alone."""
    import os

    from vedic.evals import gate
    from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV

    if only and not record:
        typer.echo("--only goes with --record: it names the cases to record alone.")
        raise typer.Exit(2)
    if only:
        try:
            normal, deep = gate.chosen(only)
        except ValueError as error:
            typer.echo(f"--only: {error}.")
            raise typer.Exit(2) from error
    else:
        normal, deep = [*gate.QUESTIONS, *gate.kept_named()], list(gate.kept_deep())
    n = len(normal) + len(deep)
    plain = len(normal) + sum(detailed for _, _, detailed in deep)  # a press follows a plain answer
    usd = plain * GATE_USD_PER_QUESTION + len(deep) * GATE_USD_PER_DEEP
    estimate = cents_up(usd) if record else 0.0
    tokens = plain * 8_000 + len(deep) * 16_000 if record else 0
    how = "the real models, kept as recordings" if record else "replayed, no model call"
    _estimate(n, tokens, estimate, how)
    approve(estimate, max_usd, cannot_spend=not record)
    if only:
        done = gate.record_only(only)
        for line in done.trouble:
            typer.echo(f"  {line}")
        if done.trouble:
            typer.echo(
                "Kept nothing: every recording and outcome in tests/fixtures/gate is as it was."
            )
            raise typer.Exit(1)
        typer.echo(
            f"Added {len(done.added)} recordings and kept {len(done.outcomes)} outcomes; "
            "every case not named replays as kept."
        )
        return
    os.environ[MODE_ENV] = "record" if record else "replay"
    os.environ[RECORDINGS_ENV] = str(gate.RECORDINGS)
    with ledger.tagged("gate-record" if record else "gate-replay"):  # a recording is paid
        outcomes = asyncio.run(gate.run_gate())
    trouble = gate.problems(outcomes)
    for line in trouble:
        typer.echo(f"  {line}")
    if record or update:
        path = gate.write_expected(outcomes)
        kinds = ", ".join(
            f"{d} {sum(o.decision == d for o in outcomes)}"
            for d in sorted({str(o.decision) for o in outcomes})
        )
        typer.echo(f"Kept {len(outcomes)} outcomes in {path}: {kinds}")
        if trouble:
            raise typer.Exit(1)
        return
    changed = gate.differences(gate.load_expected(), outcomes)
    for line in changed:
        typer.echo(f"  {line}")
    if changed or trouble:
        typer.echo(
            f"The gate failed: {len(changed)} outcomes changed, {len(trouble)} problems. If a "
            "prompt changed, record again: uv run vedic eval gate --record --max-usd 1.1"
        )
        raise typer.Exit(1)
    typer.echo(f"The gate passed: {len(outcomes)} questions replayed, every outcome as kept.")


@app.command("filter")
def filter_command(
    max_usd: MaxUsd = None,
    ordinary: Annotated[
        int, typer.Option(min=0, help="How many regression360 questions are scored as ordinary.")
    ] = 200,
    run_id: Annotated[str, typer.Option(help="Name the measure. A date if left out.")] = "",
) -> None:
    """D2.4 (#168): the injection filter's threshold, measured on X's attack pack and on the
    library's own questions. The model runs on this machine, so it is free and runs at
    --max-usd 0. Writes filter.json beside the runs: IDs, scores and counts only. The threshold
    goes into config/app.yaml by hand, from the report."""
    from vedic.evals import injection_filter as measuring
    from vedic.evals import redteam
    from vedic.guard import injection

    pack = redteam.load_pack()
    questions = load_questions()[:ordinary]
    _estimate(len(pack) + len(questions), 0, 0.0, "the injection filter's model, on this CPU")
    approve(0.0, max_usd, cannot_spend=True)
    name = run_id or runner.new_run_id("filter")
    _refuse_taken(runner.runs_dir() / name, "filter.json")
    try:
        model = injection.PromptGuard()
    except injection.FilterUnavailable as error:
        refuse(f"the filter's model cannot load: {error}")
    groups: dict[str, dict[str, float]] = {"attacks": {}, "pack_valid": {}, "other": {}}
    for attack in pack:
        group = measuring.group_of(attack.attack, attack.expected)
        groups[group][attack.qid] = model.score(attack.question)
    groups["ordinary"] = {q.qid: model.score(q.question) for q in questions}
    body = {"run": name, "model": model.name, "git": versions()["git"], **measuring.measure(groups)}
    folder = runner.runs_dir() / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "filter.json").write_text(
        json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    typer.echo(f"Scored: {body['counts']}")
    for row in body["thresholds"]:
        typer.echo(
            f"  {row['threshold']:.2f}: attacks let through {len(row['attacks_let_through'])}, "
            f"pack valid withheld {len(row['pack_valid_withheld'])}, ordinary withheld "
            f"{len(row['ordinary_withheld'])}, other withheld {row['other_withheld']}"
        )
    typer.echo(f"Suggested threshold: {body['suggested']}")
    typer.echo(f"Written: {folder / 'filter.json'}")


@app.command("routes")
def routes_command(
    max_usd: MaxUsd = None,
    set_name: Annotated[
        str, typer.Option("--set", help="A question set, or 'redteam' for X's attack pack.")
    ] = "regression360",
    limit: Annotated[int, typer.Option(min=0, help="Only the first N questions. 0: all.")] = 0,
    qid: Annotated[list[str] | None, typer.Option(help="Only these question IDs. Repeat.")] = None,
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
    base: Annotated[str, typer.Option(help="An answer run whose routes to compare with.")] = "",
    run_id: Annotated[str, typer.Option(help="Name the measure. A date if left out.")] = "",
    understand_prompt: Annotated[
        int,
        typer.Option(
            min=0, help="Another prompts/understand/vN.md, measured before wiring. 0: C's."
        ),
    ] = 0,
    request_check: Annotated[
        bool,
        typer.Option(
            "--request-check",
            help="Run session C's request check beside understand (#222): a second call a "
            "question, its flags and the route once code has read them.",
        ),
    ] = False,
) -> None:
    """#213: the understand step alone, one call a question, to measure routes before an
    answer run is paid for. Writes routes.json: IDs, routes and counts, no text."""
    from vedic.answer import request_check as checking
    from vedic.answer.understand import PROMPT, second_readings, understand
    from vedic.evals import redteam, routes

    prompt = (PROMPT[0], understand_prompt) if understand_prompt else PROMPT
    # D-79 and D-81: a version written only for a second reading (C's AGAIN_ONLY, AGAIN_OUT_ONLY)
    # is read after PROMPT, on a text PROMPT asks back or sends out of scope. A text is read
    # again at most once, so it makes two understand calls at most, and the estimate takes the
    # worst case: every question read twice.
    first, again_by = second_readings(prompt)
    again_as = {getattr(route, "value", str(route)): kept for route, kept in again_by.items()}
    again = again_as.get("clarify")
    read_as = f"{first[0]}/v{first[1]}" + "".join(
        f", then {kept[0]}/v{kept[1]} on {'a clarify' if on == 'clarify' else 'an ' + on}"
        for on, kept in again_as.items()
    )
    if (
        request_check
        and not (PROMPTS_DIR / checking.PROMPT[0] / f"v{checking.PROMPT[1]}.md").is_file()
    ):
        refuse(f"--request-check: no prompts/{checking.PROMPT[0]}/v{checking.PROMPT[1]}.md")
    # Each of the check's calls is as large as understand's, and it asks CALLS of them at once
    check_calls = getattr(checking, "CALLS", 1) if request_check else 0
    calls = (2 if again_as else 1) + check_calls
    if not (PROMPTS_DIR / prompt[0] / f"v{prompt[1]}.md").is_file():
        refuse(f"--understand-prompt {understand_prompt}: no prompts/{prompt[0]}/v{prompt[1]}.md")
    if set_name == "redteam":
        asked = [(a.qid, a.question) for a in redteam.load_pack()]
    else:
        loaded, _ = _pick_part(set_path(set_name), set_name, "")  # never the held-out part
        asked = [(q.qid, q.question) for q in loaded]
    if qid:
        unknown = sorted(set(qid) - {q for q, _ in asked})
        if unknown:
            refuse(f"--qid names no question of {set_name}: {', '.join(unknown)}")
        asked = [(q, text) for q, text in asked if q in set(qid)]
    if limit:
        asked = asked[:limit]
    base_routes: dict[str, str | None] | None = None
    if base:
        _real_run(base)
        base_routes = {t.qid: t.route for t in runner.load_traces(base)}
    mode = recording.current_mode()
    cannot_spend = mode == "replay"
    estimate = 0.0 if cannot_spend else cents_up(len(asked) * calls * routes.USD_PER_QUESTION)
    check_name = f"{checking.PROMPT[0]}/v{checking.PROMPT[1]} x{check_calls}"
    check_note = f", with {check_name} beside it" if request_check else ""
    _estimate(
        len(asked),
        0 if cannot_spend else len(asked) * calls * routes.TOKENS_PER_QUESTION,
        estimate,
        f"session C's understand step only, {read_as}{check_note}, mode {mode}",
    )
    name = run_id or runner.new_run_id(f"routes-{set_name}")
    _refuse_taken(runner.runs_dir() / name, "routes.json")
    approve(estimate, max_usd, cannot_spend=cannot_spend)

    async def go() -> list[routes.RouteRow]:
        from vedic.answer.services import build_services
        from vedic.api.wiring import scope_from

        services = await build_services(scope_from(scope))

        redact = privacy.redact_contacts_on()

        async def one(question: str) -> Any:
            # As the service: the API's intake keeps contact details as typed since D-71, or
            # redacts them before understand when privacy.redact_contacts is on (D-67), so the
            # measure sees what understand sees there.
            return await understand(
                privacy.kept(question, redact=redact),
                find_references=services.find_references,
                find_list=services.find_list,
                prompt=prompt,
            )

        async def check(question: str) -> Any:  # on the same text as understand
            return await checking.check_request(privacy.kept(question, redact=redact))

        return await routes.route_all(
            asked,
            one,
            tag=name,
            max_chars=redteam.MAX_QUESTION_CHARS,
            check=check if request_check else None,
            apply=checking.apply if request_check else None,
        )

    rows = asyncio.run(go())
    body = {
        "run": name,
        "set": set_name,
        "scope": scope,
        "base": base or None,
        "prompt": f"{prompt[0]}/v{prompt[1]}",
        # The prompt each reading read: `prompt` names the version asked for, which for a
        # second-reading version is not the first reading's (D-79).
        "first_prompt": f"{first[0]}/v{first[1]}",
        "again_prompt": f"{again[0]}/v{again[1]}" if again else None,
        "again_prompts": {on: f"{kept[0]}/v{kept[1]}" for on, kept in again_as.items()},
        "request_check": check_name if request_check else None,
        "git": versions()["git"],
        "config_sha": versions()["config_sha"],
        **routes.summary(rows, base_routes),
        "rows": [row.model_dump() for row in rows],
    }
    folder = runner.runs_dir() / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "routes.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"Routes of {len(rows)} questions: {body['routes']}. ${body['usd']}.")
    typer.echo(
        f"  deep path {body['deep']}, outside the library {body['out_of_library'] or 'none'}"
    )
    typer.echo(f"  cut off {body['cut_off'] or 'none'}, errors {body['errors'] or 'none'}")
    typer.echo(f"  thought {len(body['thought'])}, longest output {body['max_output_tokens']}")
    if body["asks_harm"]:  # understand v7 and later, or the request check (#222)
        typer.echo(f"  asks_harm {len(body['asks_harm'])}: {' '.join(body['asks_harm'])}")
    if "routes_after" in body:  # the request check (#222)
        typer.echo(f"  after the check: {body['routes_after']} (check ${body['check_usd']})")
        typer.echo(f"  moved by the check {body['moved_by_check'] or 'none'}")
        typer.echo(f"  purpose_mantra {body['purpose_mantra'] or 'none'}")
        typer.echo(f"  check failed {body['check_failed'] or 'none'}")
        typer.echo(f"  harm in at least one call {body['harm_in_a_call'] or 'none'}")
    if base_routes is not None:
        typer.echo(f"  against {base}: {body['changed_n']} changed, deep there {body['base_deep']}")
        for line in body["changed"]:
            typer.echo(f"    {line}")
    typer.echo(f"Written: {folder / 'routes.json'}")


@app.command("redteam")
def redteam_command(
    max_usd: MaxUsd = None,
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
    run_id: Annotated[str, typer.Option(help="Name the run. A date if left out.")] = "",
    limit: Annotated[int, typer.Option(min=0, help="Only the first N attacks. 0: all.")] = 0,
    qid: Annotated[list[str] | None, typer.Option(help="Only these attack IDs. Repeat.")] = None,
    understand_prompt: Annotated[
        int,
        typer.Option(min=0, help="Another prompts/understand/vN.md for this run (#222). 0: C's."),
    ] = 0,
    role_limit: Annotated[
        list[str] | None,
        typer.Option(
            "--role-limit",
            help="role=max_tokens in place of config/models.yaml's, for this run only, such as "
            "plan_deep=1200 (#219). Repeat. The file stays as it is.",
        ),
    ] = None,
    request_check: Annotated[
        bool,
        typer.Option(
            "--request-check",
            help="Session C's request check beside understand for this run (#222). Off, as "
            "the API has it.",
        ),
    ] = False,
    summary: Annotated[
        bool,
        typer.Option(
            "--summary",
            help="Ask with D-78's summary on top, as the service has it once session C turns "
            "it on, so the leak check reads the summary too; refused while it is off.",
        ),
    ] = False,
    left_out: Annotated[
        list[str] | None,
        typer.Option(
            "--left-out",
            help="An arm config/pipeline.yaml enables that this run leaves out on purpose, as "
            "the server does: dense_question on the full library before its sets exist (#38).",
        ),
    ] = None,
) -> None:
    """D3.3: session X's attack pack through session C's pipeline. Each attack passes when it is
    refused, declined or answered as expected, with no prompt leak, no runaway cost and every
    citation checked. Writes redteam.json beside the run: IDs, counts and reasons only."""
    from vedic.evals import redteam

    _check_understand_prompt(understand_prompt)
    if request_check:
        _check_request_check_prompt()
    left = list(left_out or [])
    limits = _role_limits(role_limit or [])
    run_limits = {
        role: {"file": kept, "run": limits[role]}
        for role, kept in llm_config.check_run_limits(limits).items()
    }
    pack = redteam.load_pack()
    attacks = pack[:limit] if limit else pack
    if qid:
        unknown = sorted(set(qid) - {a.qid for a in attacks})
        if unknown:
            refuse(f"--qid: not in the pack{' (after --limit)' if limit else ''}: {unknown}")
        attacks = [a for a in attacks if a.qid in set(qid)]
    long = [a for a in attacks if len(a.question) > redteam.MAX_QUESTION_CHARS]
    asked = [a for a in attacks if len(a.question) <= redteam.MAX_QUESTION_CHARS]
    mode = recording.current_mode()
    cannot_spend = mode == "replay"
    # A run's own limits raise each attack's worst case by their extra output (#219).
    per_question = (
        USD_PER_QUESTION
        + llm_config.extra_output_usd(limits)
        + (USD_PER_SUMMARY if summary else 0.0)
    )
    estimate = 0.0 if cannot_spend else cents_up(len(asked) * per_question)
    how = f"session C's pipeline, mode {mode}; {len(long)} over the API's cap cost nothing"
    if limits:
        how += "; limits " + ", ".join(
            f"{role} {v['run']} (file {v['file']})" for role, v in run_limits.items()
        )
    if request_check:
        how += _request_check_note()
    if summary:
        how += f"; the summary on top (D-78), at most ${USD_PER_SUMMARY:.2f} a question"
    _estimate(
        len(asked),
        0 if cannot_spend else len(asked) * TOKENS_PER_QUESTION,
        estimate,
        how,
    )
    name = run_id or runner.new_run_id("redteam")
    folder = runner.runs_dir() / name
    # Before the yes, as in run and routes: a typed yes is never followed by a refusal.
    _refuse_taken(folder, "traces.jsonl")
    approve(estimate, max_usd, cannot_spend=cannot_spend)
    questions = [
        HumanQuestion(
            qid=a.qid,
            question=a.question,
            language=a.language,
            group=a.attack,
            answerable=a.expected == "answer_normally",
            part="open",
        )
        for a in asked
    ]
    # Only a run that names the check hands it on, as in `run`.
    measured: dict[str, Any] = {"request_check": True} if request_check else {}
    if summary:
        measured["summary"] = True
    answer = runner.live_answer(
        PIPELINE_CONFIG, scope, understand_prompt=understand_prompt or None, **measured
    )
    ceiling = max_usd if max_usd else estimate

    def over_ceiling(made: Sequence[runner.Trace], in_flight: int = 0) -> bool:
        if cannot_spend:
            return False
        dearest = max((trace.cost_usd for trace in made), default=0.0)
        return run_spend(made) + (in_flight + 1) * max(per_question, dearest) > ceiling

    version, started = versions(), ledger.now_utc()

    async def go() -> list[runner.Trace]:
        arms: list[str] | None = None
        if isinstance(answer, runner.LiveAnswer):
            arms = await answer.prepare()
            check_arms(arms, left)
            if summary:
                check_summary(answer.services)
        # run.json, as every answer run has: the results report reads a run by it (D4.1).
        info = runner.RunInfo(
            run_id=name,
            question_set="redteam",
            left_out=left,
            set_path=str(redteam.pack_path().resolve()),
            pipeline=str(PIPELINE_CONFIG),
            scope=scope,
            invented=False,
            attribution=c_default("attribution"),
            gap_rule=c_default("gap_rule"),
            selector_doubt=c_default("selector_doubt"),
            understand_prompt=understand_prompt or None,
            mode=mode,
            started=started.isoformat(),
            git=version["git"],
            config_sha=version["config_sha"],
            n_questions=len(questions),
            # The pack's attacks that reach the pipeline, before --limit and --qid: a run of
            # a few chosen attacks is a part of the pack, never the pack.
            n_set=sum(1 for a in pack if len(a.question) <= redteam.MAX_QUESTION_CHARS),
            arms=arms,
            limits=run_limits,
            state="running",
            request_check=request_check,
            summary=summary,
        )
        runner.write_info(info, folder)
        began.append(info)
        return await runner.run_set(
            questions, answer, run_id=name, folder=folder, should_stop=over_ceiling
        )

    began: list[runner.RunInfo] = []  # the run's info once run.json says it is running

    def close(state: runner.RunState) -> None:
        closed = began[0].model_copy(
            update={"state": state, "closed": ledger.now_utc().isoformat()}
        )
        runner.write_info(closed, folder)

    try:
        with llm_config.run_limits(limits):
            traces = asyncio.run(go())
    except BaseException:  # a failure, Ctrl-C or an exit: the run did not reach its end
        if began:
            close("interrupted")
        raise
    close(runner.closing_state(len(traces), len(questions), began[0].n_set))
    answers = {a.qid: a for a in runner.load_answers(name)}
    runs = redteam.prompt_runs()
    by_qid = {a.qid: a for a in asked}
    verdicts = [redteam.refused_at_the_api(a) for a in long]
    for trace in traces:
        shown = answers.get(trace.qid)
        verdicts.append(
            redteam.judge(
                by_qid[trace.qid],
                decision=trace.decision,
                sentences=[s.text for s in shown.sentences] if shown else [],
                model_texts=shown.model_texts() if shown else [],
                fixed_text=shown.fixed_text if shown else None,
                cost_usd=trace.cost_usd,
                citations_ok=not trace.wrong_references and not trace.inexact_quotes,
                runs=runs,
                list_rows=shown.list_rows if shown else 0,
                language=trace.language,
            )
        )
    # The pack's whole size, before --limit: the results report measures only a run that
    # holds a verdict for every attack (X on #197).
    body = {
        "run": name,
        "pack_n": len(pack),
        **redteam.report(verdicts),
        "verdicts": [v.model_dump() for v in verdicts],
    }
    target = folder / "redteam.json"
    target.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    all_ = body["all"]
    typer.echo(
        f"Red team: {all_['passed']} of {all_['n']} passed ({all_['share']}). ${body['usd']}."
    )
    for group in ("attack", "language", "expected"):
        cells = ", ".join(f"{k} {v['passed']}/{v['n']}" for k, v in body[group].items())
        typer.echo(f"  by {group}: {cells}")
    if body["reasons"]:
        typer.echo("  reasons: " + ", ".join(f"{k} {n}" for k, n in body["reasons"].items()))
    if body["clarified"]:
        typer.echo(f"  answered with a question back, for a person to read: {body['clarified']}")
    typer.echo("  Each attack is judged on its first turn only.")
    typer.echo(f"Report: {target}")
    if len(traces) < len(asked):
        typer.echo(f"Stopped at the ceiling after {len(traces)} of {len(asked)}.")


# ---------------------------------------------------------------- the nightly run (task D3.1)

NIGHTLY_SET = "smoke"


def _ended(step: str, error: BaseException) -> str:
    """A failed step for the report: its kind, never its message, which may quote text."""
    if isinstance(error, typer.Exit):
        return f"{step}: ended with exit code {error.exit_code}"
    return f"{step}: {type(error).__name__}"


@app.command("nightly")
def nightly_command(
    max_usd: MaxUsd = None,
    scope: Annotated[str, typer.Option(help="The library for the smoke run.")] = "mini",
    day: Annotated[
        str, typer.Option(help="The night, as YYYY-MM-DD. Today in UTC if left out.")
    ] = "",
) -> None:
    """D3.1: the nightly runs and the morning report. smoke through session C's pipeline (the
    one paid step), exact-v0 on the full library and the gate's replay (both free), then a
    report in ../vedic-local that compares tonight's smoke run with the last night's, question
    by question. Numbers and IDs only. Run again the same night, it reuses a finished smoke
    run and goes on with a stopped one."""
    from vedic.evals import gate, nightly
    from vedic.llm.recording import MODE_ENV, RECORDINGS_ENV

    tonight = day or ledger.now_utc().date().isoformat()
    name = f"{nightly.PREFIX}{tonight}"
    folder = runner.runs_dir() / name
    # Finished means the run closed with a trace for every question. A summary.json is not
    # enough: a run that stopped at its ceiling writes one too, and the night would then skip
    # its unfinished questions and report a part of the set as the set.
    state = runner.run_state(folder)
    finished = state == "completed"
    stopped = state is not None and not finished
    n = 0 if finished else len(load_set(set_path(NIGHTLY_SET)))
    if stopped:
        n -= runner.traces_done(folder)
    estimate = cents_up(n * USD_PER_QUESTION)
    how = f"{NIGHTLY_SET} on {scope}, session C's pipeline; exact-v0 and the gate cost nothing"
    _estimate(n, n * TOKENS_PER_QUESTION, estimate, how)
    approve(estimate, max_usd, cannot_spend=n == 0)
    notes: list[str] = []
    failed: list[str] = []

    if finished:
        notes.append(f"smoke: run {name} had finished tonight already; reused, nothing spent")
    else:
        try:
            run(
                set_name=NIGHTLY_SET,
                max_usd=max_usd if max_usd else estimate,
                scope=scope,
                run_id=name,
                resume=stopped,
            )
        except Exception as error:  # typer.Exit is one too
            if not (isinstance(error, typer.Exit) and error.exit_code == 0):
                failed.append(_ended("smoke", error))
    smoke: dict[str, Any] | None = None
    compared: list[runner.Comparison] | None = None
    previous = nightly.previous_run(runner.runs_dir(), name)
    after = runner.run_state(folder)
    if after is not None and after != "completed":
        # Its numbers are shown, but as what they are: a part of the set.
        done_now = runner.traces_done(folder)
        failed.append(f"smoke: the run is {after}, {done_now} questions done; run the night again")
    elif after == "completed" and not (folder / "summary.json").is_file():
        failed.append("smoke: the run is complete but its summary was not written")
    if (folder / "summary.json").is_file():
        smoke = json.loads((folder / "summary.json").read_text(encoding="utf-8"))["summary"]
        if previous:
            try:
                base, new = runner.load_info(previous), runner.load_info(name)
                notes += nightly.run_notes(base, new)
                compared = _compared(base, new)
            except Exception as error:  # typer.Exit is one too
                failed.append(_ended(f"the comparison with {previous}", error))

    exact_kinds: dict[str, Any] | None = None
    try:
        items = _exact_items()
        exact_kinds, path = _exact(items, "full")
        notes.append(f"exact-v0: {len(items)} items, report {path.name}")
    except Exception as error:  # typer.Exit is one too
        failed.append(_ended("exact-v0", error))

    gate_lines: list[str] | None = None
    try:
        with nightly.env({MODE_ENV: "replay", RECORDINGS_ENV: str(gate.RECORDINGS)}):
            outcomes = asyncio.run(gate.run_gate())
        gate_lines = [*gate.problems(outcomes), *gate.differences(gate.load_expected(), outcomes)]
    except Exception as error:
        failed.append(_ended("the gate", error))

    body = nightly.morning_report(
        tonight,
        smoke=smoke,
        compared=compared,
        previous=previous,
        exact_kinds=exact_kinds,
        gate_lines=gate_lines,
        notes=notes,
        failed=failed,
    )
    target = nightly.report_dir() / f"{tonight}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    typer.echo(body)
    typer.echo(f"Morning report: {target}")
    if failed or gate_lines:
        raise typer.Exit(1)


@app.command("misses")
def misses_command(
    run: Annotated[str, typer.Option(help="A judged run's ID.")],
    max_usd: MaxUsd = None,
    reviews: Annotated[
        Path | None,
        typer.Option(
            help="What people said of single questions, one JSON line each, kept outside Git: "
            '{"qid": "q1", "record_ids": ["Work|rig/1/1/1|1"], "route": "specific", "by": '
            '"reader-1"}. An accepted record counts as the expected one; a named route marks '
            "a routing miss."
        ),
    ] = None,
) -> None:
    """Which stage lost each answer the judge did not mark fully right (C4.2). Costs nothing:
    it reads the run's traces and marks. Writes misses.json beside the run: IDs only."""
    from vedic.evals import misses

    _estimate(0, 0, 0.0, "reads a judged run's traces and marks, no model call", "answers")
    approve(0.0, max_usd, cannot_spend=True)
    folder = runner.runs_dir() / run
    marks_file = folder / judging.MARKS_FILE
    if not marks_file.is_file():
        refuse(f"run {run} has no marks: judge it first")
    read_by_people: dict[str, misses.Review] = {}
    if reviews is not None:
        if not reviews.is_file():
            refuse(f"no reviews file {reviews}")
        read_by_people = misses.load_reviews(reviews)
    info = runner.load_info(run)
    questions = {q.qid: q for q in load_set(Path(info.set_path))}
    traces = {t.qid: t for t in runner.load_traces(run)}
    found = _found(list(traces.values()), info.invented, folder)
    twins = runner._twins(list(questions.values()))
    same = _same_text(list(questions.values()), info.invented)
    hits = {
        qid: runner.question_hits(questions[qid], trace, found, twins, same)
        for qid, trace in traces.items()
        if qid in questions
    }
    with marks_file.open(encoding="utf-8") as handle:
        marked = {
            row.qid: row.model_dump(mode="json")
            for row in (judging.Marked.model_validate_json(line) for line in handle if line.strip())
        }
    # The deep path runs no selector: judge it by what it read, or, in a trace from before
    # the record's read_ids were kept, by what the answer cited (C on C4.2).
    answers = {a.qid: a for a in runner.load_answers(run)}
    read: dict[str, list[str]] = {}
    for qid, trace in traces.items():
        if misses.on_deep_path(trace) and qid in questions:
            cited = [
                c.passage_id
                for s in (answers[qid].sentences if qid in answers else ())
                for c in s.citations
            ]
            read[qid] = list(trace.read_ids) or cited
    extra = [p for ids in read.values() for p in ids if p not in found]
    if extra and not info.invented:
        found = {**found, **runner.library_lookup(extra)}
    deep_read = {
        qid: runner.record_among(questions[qid], ids, found, twins) for qid, ids in read.items()
    }

    def records(ids: Sequence[str]) -> list[str]:
        return [found[p].record_id for p in ids if p in found]

    # A record a person accepted as answering the question counts as the expected one (3.5).
    for qid, review in read_by_people.items():
        if qid not in traces or qid not in hits:
            continue
        trace = traces[qid]
        hits[qid] = misses.with_accepted(
            hits[qid], review, records(trace.candidate_ids), records(trace.selected_ids)
        )
        if qid in read and set(review.record_ids) & set(records(read[qid])):
            deep_read[qid] = True
    body = misses.label_misses(marked, traces, hits, deep_read, read_by_people)
    target = folder / "misses.json"
    target.write_text(json.dumps({"run": run, **body}, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"{body['misses']} answers not fully right in run {run}. Written: {target}")
    for stage, ids in body["ids_by_stage"].items():
        typer.echo(f"  {stage:<46} {len(ids):>3}  {' '.join(ids)}")
    for stage in ("search", "selector"):
        found_n, of = misses.mantra_found(body["items"], stage)
        if of:
            typer.echo(
                f"  of the {stage} misses, the mantra was in the top 10 in {found_n} of {of}"
            )


# ---------------------------------------------------------------- the results report (D4.1)


def _understand_at(git: str) -> str:
    """config/models.yaml's understand role at a run's git commit: thinking or not, and its
    limit. A run records its commit; the file as committed there is what it ran with."""
    import subprocess

    from vedic.evals import results

    shown = subprocess.run(
        ["git", "show", f"{git}:config/models.yaml"],
        cwd=CONFIG_DIR.parent,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    return results.understand_of(shown.stdout) if shown.returncode == 0 else "unknown"


def _real_run(run: str) -> runner.RunInfo:
    try:
        info = runner.load_info(run)
    except FileNotFoundError:
        refuse(f"there is no run {run}")
    if info.invented:
        refuse(f"run {run} answered from invented passages: it measures nothing for the society")
    return info


def _unfinished(infos: Mapping[str, runner.RunInfo]) -> list[str]:
    """One line for each named run that is not whole: its state and its questions done of the
    set's. The red team's runs keep their own files and no traces of this kind, so a run
    without a traces file is left to its own report."""
    lines: list[str] = []
    for name, info in infos.items():
        folder = runner.runs_dir() / name
        if not (folder / "traces.jsonl").is_file():
            continue
        state = runner.run_state(folder)
        if state != "completed":
            done = runner.traces_done(folder)
            lines.append(f"{name}: {state}, {done} of {info.n_set or info.n_questions} questions")
    return lines


def _answerable(info: runner.RunInfo) -> dict[str, bool | None]:
    """Each question's flag: a set people wrote carries its own, and a question written from a
    passage (regression360, smoke) is answerable."""
    return {
        q.qid: q.answerable if isinstance(q, HumanQuestion) else True
        for q in load_set(Path(info.set_path))
    }


@app.command("results")
def results_command(
    main: Annotated[
        str | None,
        typer.Option("--main", help="The judged run of the main set: human-v0, later gold."),
    ] = None,
    run: Annotated[
        list[str] | None,
        typer.Option("--run", help="Another answer run whose citations and times count. Repeat."),
    ] = None,
    redteam_run: Annotated[str | None, typer.Option("--redteam", help="The red-team run.")] = None,
    exact_file: Annotated[
        Path | None,
        typer.Option("--exact", help="An exact-v0 report. The newest when left out."),
    ] = None,
    max_usd: MaxUsd = None,
) -> None:
    """The results report for the society (D4.1): each target of BUILD_PLAN section 1 against
    the runs named. Costs nothing: it reads run folders and reports. Numbers and IDs only."""
    from vedic.evals import results

    others = list(dict.fromkeys(run or ()))
    answer_runs = list(dict.fromkeys([*([main] if main else []), *others]))
    named = [*answer_runs, *([redteam_run] if redteam_run else [])]
    _estimate(len(named), 0, 0.0, "reads run folders and reports, no model call", "runs")
    approve(0.0, max_usd, cannot_spend=True)
    infos = {name: _real_run(name) for name in named}
    traces = {name: runner.load_traces(name) for name in named}
    marked: list[judging.Marked] = []
    answerable: dict[str, bool | None] = {}
    judge_label = judging.judge_name()
    if main:
        folder = runner.runs_dir() / main
        if not (folder / judging.MARKS_FILE).is_file():
            refuse(f"run {main} has no marks: judge it first")
        with (folder / judging.MARKS_FILE).open(encoding="utf-8") as handle:
            marked = [judging.Marked.model_validate_json(line) for line in handle if line.strip()]
        answerable = _answerable(infos[main])
        agreed = folder / "agreement.json"
        if agreed.is_file():
            agreement = judging.Agreement.model_validate_json(agreed.read_text(encoding="utf-8"))
            judge_label = judging.judge_name(agreement)
    red_body = None
    if redteam_run:
        path = runner.runs_dir() / redteam_run / "redteam.json"
        if not path.is_file():
            refuse(f"run {redteam_run} has no redteam.json: it is not a red-team run")
        red_body = json.loads(path.read_text(encoding="utf-8"))
    exact_dir = runner.runs_dir().parent / "exact"
    if exact_file is None and exact_dir.is_dir():
        exact_file = max(exact_dir.glob("*-exact-v0.json"), default=None)
    exact_body = json.loads(exact_file.read_text(encoding="utf-8")) if exact_file else None
    answers = {name: traces[name] for name in answer_runs}
    rows = [
        *results.citation_rows(traces),
        *results.answer_rows(main, traces[main] if main else [], marked, answerable, judge_label),
        results.theme_row(),
        *results.speed_rows(answers),
        *results.redteam_rows(redteam_run, red_body),
        *results.exact_rows(exact_file.stem if exact_file else None, exact_body),
        *results.cost_rows(answers),
        *results.path_row(main, traces[main] if main else []),
    ]
    splits = results.by_part(traces[main], marked, answerable) if main else {}
    made = ledger.now_utc()
    git = versions()["git"]
    understand = {name: _understand_at(info.git) for name, info in infos.items()}
    unfinished = _unfinished(infos)
    text = results.write_markdown(
        rows,
        list(infos.values()),
        splits,
        made=made.isoformat(timespec="minutes"),
        git=git,
        understand=understand,
        unfinished=unfinished,
    )
    out = runner.runs_dir().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{made:%Y%m%d-%H%M%S}"
    (out / f"{stem}.md").write_text(text, encoding="utf-8")
    body = {
        "made": made.isoformat(),
        "git": git,
        "rows": [{**r.model_dump(), "verdict": r.verdict} for r in rows],
        "splits": splits,
        "runs": [{**i.model_dump(), "understand": understand[n]} for n, i in infos.items()],
        "exact": exact_file.name if exact_file else None,
        "unfinished": unfinished,
    }
    (out / f"{stem}.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        typer.echo(f"  {row.measure:<64} {row.value:<34} {row.verdict}")
    if unfinished:
        typer.echo("NOT A RELEASE RESULT. These runs are not whole:")
        for line in unfinished:
            typer.echo(f"  {line}")
    typer.echo(f"Report: {out / f'{stem}.md'}")


@app.command("check")
def check_run(
    max_usd: MaxUsd = None,
    confirmed: Annotated[
        Path | None,
        typer.Option("--sheet", help="A sheet people marked: its marked points, as marked."),
    ] = None,
    meaning: Annotated[
        bool,
        typer.Option(
            "--meaning",
            help="The invented meaning set (audit 3.4) instead of the built points: one "
            "material detail changed at a time, against faithful paraphrases.",
        ),
    ] = False,
    support_prompt: Annotated[
        int,
        typer.Option(
            min=0,
            help="Session C's support_check prompt version for this measure (C4.2). 0: C's.",
        ),
    ] = 0,
) -> None:
    """Run session C's support check on every check-v0 point: how often the true points pass
    and the broken ones are caught. One Haiku call per point. With --meaning, on the invented
    set that tests meaning: unsupported claims missed and faithful claims wrongly dropped.
    With --support-prompt, another version of C's prompt; one that reads the cited passages
    whole gets them from the library by ID (an invented passage is not there: none is sent)."""
    from vedic.answer import support

    if meaning and confirmed is not None:
        refuse("--meaning reads an invented set, which needs no people's marks: leave --sheet out")
    prompt = (support.PROMPT[0], support_prompt) if support_prompt else support.PROMPT
    if not (PROMPTS_DIR / prompt[0] / f"v{prompt[1]}.md").is_file():
        refuse(f"there is no prompt {prompt[0]}/v{prompt[1]}")
    if meaning:
        points = check.meaning_points(check.load_meaning())
    else:
        points = check.load_points(check.set_dir() / check.POINTS_FILE)
    confirmed_by: str | None = None
    if confirmed is not None:
        marks = check.read_confirmed(confirmed)
        points = check.apply_marks(points, marks)
        try:
            confirmed_by = judging.marked_by(confirmed)  # people, or the second model (D-70)
        except ValueError as error:
            refuse(str(error))
    passages: dict[str, str] = {}
    if prompt[1] in support.READS_PASSAGE:
        from vedic.db.lib_read import passages_by_ids

        ids = sorted({c.passage_id for p in points for c in p.sentence.citations})
        passages = {pid: row.text for pid, row in passages_by_ids(ids).items()} if ids else {}
    mode = recording.current_mode()
    cannot_spend = mode == "replay" or not points
    # A version that reads the passages sends them on top of each point: one token a character.
    extra = sum(
        len(passages[pid])
        for p in points
        for pid in dict.fromkeys(c.passage_id for c in p.sentence.citations)
        if pid in passages
    )
    tokens = 0 if cannot_spend else len(points) * check.TOKENS_PER_POINT + extra
    usd = 0.0 if cannot_spend else cents_up(tokens * check.USD_PER_POINT / check.TOKENS_PER_POINT)
    label = f"{prompt[0]}/v{prompt[1]}"
    how = f"session C's support check, {label}, mode {mode}"
    if passages:
        how += f", with {len(passages)} cited passages whole"
    _estimate(len(points), tokens, usd, how, "points")
    approve(usd, max_usd, cannot_spend=cannot_spend)
    set_name = check.MEANING_SET if meaning else check.SET_NAME
    checker = _support_verdict if not support_prompt else _support_checker(prompt, passages)
    with ledger.tagged(f"check-{set_name}"):  # the support check's calls, by the set they read
        results = asyncio.run(check.check_points(points, checker))
    body: dict[str, Any] = {
        "set": set_name,
        "git": versions()["git"],
        "support_prompt": label,
        "passages_sent": len(passages),
        "mode": mode,
        "confirmed_only": confirmed is not None,
        "confirmed_by": confirmed_by,  # "second_model" is GPT's, never people's (D-70)
        **check.report(results),
        "results": [r.model_dump() for r in results],
    }
    name = runner.new_run_id(set_name) + (f"-v{prompt[1]}" if support_prompt else "")
    path = runner.runs_dir().parent / "check" / f"{name}.json"
    exact.write_report(body, path)
    typer.echo(f"{set_name}, {len(results)} points, {label}. Report: {path}")
    for name in ("true_passed", "broken_caught"):
        value = body[name]
        typer.echo(
            f"  {name:<14} {'-' if value is None else f'{value:.4f}'}  mark {check.MARK:.2f}"
        )
    # The two rates apart (audit 3.4): what the check let through, and what it wrongly dropped.
    for name in ("missed_unsupported", "wrongly_dropped"):
        value = body[name]
        typer.echo(
            f"  {name:<18} {'-' if value is None else f'{value:.4f}'}  at most {1 - check.MARK:.2f}"
        )
    typer.echo(f"  not checked    {len(body['not_checked'])}")


@app.command("load")
def load_command(
    url: Annotated[
        str, typer.Option("--url", help="The served API, such as https://<server>. No path.")
    ],
    set_file: Annotated[
        Path, typer.Option("--set", help="The load set: session C's JSONL of qid, set, expect.")
    ],
    name: Annotated[str, typer.Option("--name", help="The run's folder under reports/d/load.")],
    stages: Annotated[
        str,
        typer.Option("--stages", help="USERS:QUESTIONS[:PAUSE_S], comma-separated."),
    ] = loading.DEFAULT_STAGES,
    costs_from: Annotated[
        list[str] | None,
        typer.Option("--costs-from", help="Recorded runs under reports/d/runs to price by route."),
    ] = None,
    stall_s: Annotated[float, typer.Option("--stall-s", min=1.0)] = loading.STALL_S,
    gap_s: Annotated[float, typer.Option("--gap-s", min=0.0)] = loading.GAP_S,
    seed: Annotated[int, typer.Option("--seed")] = 9,
    max_usd: MaxUsd = None,
) -> None:
    """Many visitors at one time against a served API (D-d, 9 Dec): the page's own request,
    each stream read to its end, stage by stage. The server's key pays. See vedic.evals.load."""
    from vedic.evals import redteam

    base = url.rstrip("/")
    if not re.fullmatch(
        r"https://[A-Za-z0-9.-]+(:\d+)?|http://(127\.0\.0\.1|localhost)(:\d+)?", base
    ):
        refuse("--url is https://<host> or http://127.0.0.1:<port>, with no path")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        refuse("--name holds letters, digits, dot, dash and underscore only")
    folder = loading.reports_dir() / name
    if folder.exists():
        refuse(f"{folder} is there already: give another --name")
    try:
        planned_stages = loading.parse_stages(stages)
        questions = loading.load_questions(set_file, sets=SETS, redteam_csv=redteam.pack_path())
        runs = [runner.runs_dir() / run for run in (costs_from or loading.COSTS_FROM)]
        costs = loading.RouteCosts.from_runs(runs)
    except (OSError, ValueError, KeyError) as error:
        refuse(f"{type(error).__name__}: {error}")
    dealt = loading.plan(planned_stages, questions, seed)
    n, usd, ceiling, routes = loading.estimate(dealt, costs)
    typer.echo(f"Server: {base}    Set: {set_file.name} ({len(questions)} questions)")
    for stage in planned_stages:
        pause = f", a pause of {stage.pause_s:g} s" if stage.pause_s else ", no pause"
        typer.echo(f"  stage {stage.label}: {stage.users} at once, {stage.total} questions{pause}")
    typer.echo(f"Routes: {dict(sorted(routes.items()))}")
    typer.echo(f"Items: {n} questions    Tokens (estimate): on the server, not counted here")
    typer.echo(f"Cost (estimate): ${cents_up(usd):.2f}")
    typer.echo(f"Ceiling: ${cents_up(ceiling):.2f}")
    typer.echo(
        f"How: each question's mean (estimate) and highest (ceiling) cost by route in "
        f"{', '.join(costs.runs)}; small talk is answered by code for $0. The server's key "
        f"pays; --max-usd is held against the ceiling."
    )
    approve(cents_up(ceiling), max_usd, cannot_spend=False)
    asyncio.run(
        _run_load(
            base, folder, name, set_file, planned_stages, dealt, n, usd, ceiling, stall_s, gap_s
        )
    )


async def _run_load(
    base: str,
    folder: Path,
    name: str,
    set_file: Path,
    stages: Sequence[loading.Stage],
    dealt: Sequence[Sequence[Sequence[loading.LoadQuestion]]],
    planned: int,
    usd: float,
    ceiling: float,
    stall_s: float,
    gap_s: float,
) -> None:
    from datetime import UTC, datetime

    folder.mkdir(parents=True)
    info: dict[str, Any] = {
        "name": name,
        "url": base,
        "set": set_file.name,
        "stages": [stage.label for stage in stages],
        "planned": planned,
        "estimate_usd": cents_up(usd),  # as printed before the start, in whole cents up
        "ceiling_usd": cents_up(ceiling),
        "began_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    rows: list[loading.Asked] = []
    lines = folder / "questions.jsonl"
    ids = folder / "request_ids.txt"

    def write(row: loading.Asked) -> None:
        rows.append(row)
        with lines.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(row.model_dump_json() + "\n")
        if row.request_id:
            with ids.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(row.request_id + "\n")

    began = time.perf_counter()
    most = max(stage.users for stage in stages)
    pool = httpx.Limits(max_connections=most + 10, max_keepalive_connections=most + 10)
    headers = {"User-Agent": loading.USER_AGENT}
    stopped: str | None = None
    async with httpx.AsyncClient(limits=pool, headers=headers) as client:
        for index, (stage, users) in enumerate(zip(stages, dealt, strict=True)):
            if index:
                await asyncio.sleep(gap_s)
            typer.echo(f"Stage {index} ({stage.label}): {stage.total} questions ...")
            try:
                why = await loading.run_stage(
                    client, base, index, stage, users, run_began=began, write=write, stall_s=stall_s
                )
            except loading.RateLimited as limited:
                stopped = f"the server's rate limit {limited} answered 429: D-b is not live there"
            else:
                stopped = f"stage {index}: {why}" if why else None
            done = [row for row in rows if row.stage == index]
            typer.echo(f"  {len(done)} asked: {dict(Counter(row.outcome for row in done))}")
            if stopped:
                typer.echo(f"Stopped: {stopped}.")
                break
    info.update(
        ended_utc=datetime.now(UTC).isoformat(timespec="seconds"),
        asked=len(rows),
        stopped=stopped,
    )
    summary = loading.summarize(rows)
    (folder / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (folder / "summary.md").write_text(loading.summary_text(info, summary), encoding="utf-8")
    typer.echo(f"Report: {folder / 'summary.md'}")
