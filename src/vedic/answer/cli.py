"""vedic answer: one question through session C's pipeline, from the terminal. Session C.

    uv run vedic answer ask "Why is Agni called the guest of every house?"
    uv run vedic answer ask "..." --scope full --detailed
    uv run vedic answer ask "..." --attribution off --record

It builds the live services once (session B's search on the scope, session A's library) and
prints the reply as the page shows it: the sentences as they are released, each part's heading
on the deep path, the references, then the decision and the cost of all the question's calls.
With --record it also prints the ask record, which holds the question and IDs, never library
text.

`vedic answer routes <run>...` reads recorded runs' traces for a coarse route reading by code,
beside C1.1 (C's line d091594). It calls no model and costs nothing.

`vedic answer summary-trial <run>` tries D-78's summary step on three recorded answers before
its switch is on: the real summarize call and support checks, about 1 to 1.5 cents an answer.

For C4.2: --show-dropped also prints, after the answer, each sentence the normal path's checks
dropped with the check's name, to this terminal only. --support-prompt N and --write-prompt N
send version N of the support check's or the normal writer's prompt, as a measured run does,
for this question only.

Like the API, it writes the question's audit row (rule 11), with a `cli-` request ID and the
session `cli`, so the numbers page can leave these rows out. It does not wire the committee's
approved answers: a question that has one is written fresh here.

A question costs about two cents on the normal path and about 17 cents on the deep path, which
stays within the gateway's daily cap (CLAUDE.md rule 4). It is never a bulk job.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import sys
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, cast, get_args

import typer

from vedic.answer import route_reading
from vedic.answer import summary as summary_step
from vedic.answer.pipeline import (
    AskRecord,
    Attribution,
    Event,
    GapRule,
    Mode,
    SelectorDoubt,
    answer_question,
)
from vedic.answer.references import work_label
from vedic.answer.script import detect_script
from vedic.answer.support import PROMPT as SUPPORT_PROMPT
from vedic.contracts.models import Sentence
from vedic.core.config import CONFIG_DIR, REPO_ROOT, get_settings

app = typer.Typer(no_args_is_help=True)
PROMPTS = CONFIG_DIR.parent / "prompts"

SCOPES = ("mini", "full")
REQUEST_PREFIX = "cli-"  # the audit rows of this command, apart from visitors' questions
SESSION_ID = "cli"


def utf8_stdout() -> None:
    """Let any script reach a stdout sent to a file or a pipe. On Windows such a stdout gets
    the system's code page (cp1252), so Devanagari in an answer or in the record ended `ask`
    with a UnicodeEncodeError after the audit row was written (Brain, 7 Dec). A console is
    already UTF-8 and is left as it is, and so is a stream that is not a text wrapper."""
    stream = sys.stdout
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
    if encoding != "utf8" and isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(encoding="utf-8")


def switches(attribution: str, gap_rule: str, selector_doubt: str) -> dict[str, str]:
    """The service's switches for this one question, checked before anything is built. Empty
    keeps session C's default."""
    changes: dict[str, str] = {}
    for name, value, allowed in (
        ("attribution", attribution, get_args(Attribution)),
        ("gap_rule", gap_rule, get_args(GapRule)),
        ("selector_doubt", selector_doubt, get_args(SelectorDoubt)),
    ):
        if not value:
            continue
        if value not in allowed:
            raise typer.BadParameter(f"--{name.replace('_', '-')} must be one of {allowed}")
        changes[name] = value
    return changes


def _summary_numbers(record: AskRecord) -> str:
    """D-78 on the numbers line: the summary's outcome, then its sentences shown of written."""
    if record.summary_outcome is None:
        return ""
    shown = f" {len(record.summary)} of {record.summary_written}" if record.summary_written else ""
    return f", summary {record.summary_outcome}{shown}"


def lines(event: Event) -> list[str]:
    """What the terminal shows for one event, as the page would draw it."""
    if event.kind == "stage" and event.stage is not None and event.stage.status == "done":
        count = "" if event.stage.count is None else f", {event.stage.count}"
        return [f"  . {event.stage.stage} ({event.stage.elapsed_ms} ms{count})"]
    if event.kind == "clarify" and event.clarify is not None:
        return [event.clarify.question, *(f"  - {option}" for option in event.clarify.options)]
    if event.kind == "part" and event.part is not None:
        return ["", f"{event.part.number}. {event.part.question}"]
    if event.kind == "sentence" and event.sentence is not None:
        return [event.sentence.text]
    if event.kind == "list" and event.listed is not None:
        shown = event.listed
        return [
            f"{shown.kind}: {shown.total} names",
            *(f"  {row.name}: {row.count}" for row in shown.rows),
        ]
    if event.kind == "passages":
        out: list[str] = []
        for passage in event.passages:
            out += ["", passage.reference.display, passage.text]
        return out
    if event.kind == "summary" and event.summary:  # D-78: the page draws it under the answer
        return [
            "",
            "Summary (under the answer on the page):",
            *(f"  {s.text} (statements {', '.join(map(str, s.rests_on))})" for s in event.summary),
        ]
    if event.kind == "references":
        out = ["", "References:"] if event.references else []
        out += [f"  [{n}] {ref.display}" for n, ref in enumerate(event.references, start=1)]
        if event.related:
            out += ["", "Related:", *(f"  {ref.display}" for ref in event.related)]
        return out
    if event.kind in ("done", "error"):
        out = [""]
        if event.fixed_text:
            out.append(event.fixed_text)
        out.append(f"Decision: {event.decision or event.kind}")
        record = event.record
        if record is not None:
            out.append(
                f"Route {record.route}, language {record.language}, "
                f"{len(record.call_ids)} calls, ${record.cost_usd:.4f}, "
                f"shown {record.sentences_shown} of {record.sentences_written} written"
                + (f", approved by {record.approved_by}" if record.approved_by else "")
                + _summary_numbers(record)
                + (f", error {record.error}" if record.error else "")
            )
        return out
    return []


def measured_prompt(name: str, version: int) -> tuple[str, int] | None:
    """A prompt version for --support-prompt or --write-prompt, checked before anything is
    built. 0 keeps the service's."""
    if not version:
        return None
    if not (PROMPTS / name / f"v{version}.md").is_file():
        raise typer.BadParameter(f"no prompts/{name}/v{version}.md")
    return (name, version)


def support_prompt(version: int) -> tuple[str, int] | None:
    return measured_prompt(SUPPORT_PROMPT[0], version)


def _cites(sentence: Sentence, read_ids: tuple[str, ...]) -> str:
    """The passages a sentence cites, each marked * when the writer did not read it."""
    if not sentence.citations:
        return "no citation"
    ids = dict.fromkeys(c.passage_id for c in sentence.citations)
    return "cites " + ", ".join(pid if pid in read_ids else f"{pid}*" for pid in ids)


def dropped_lines(dropped: list[tuple[Sentence, str]], read_ids: tuple[str, ...] = ()) -> list[str]:
    """The sentences the normal path's checks dropped, each with the check, its support
    verdict and what it cites (* not read by the writer), for this terminal only."""
    out = ["", f"Dropped by the checks: {len(dropped)}"]
    return out + [
        f"  [{reason}, support {sentence.checks.support.value}, {_cites(sentence, read_ids)}] "
        f"{sentence.text}"
        for sentence, reason in dropped
    ]


async def _ask(
    question: str,
    *,
    scope: str,
    mode: Mode,
    detailed: bool,
    changes: dict[str, str],
    show_record: bool,
    show_dropped: bool = False,
    prompt: tuple[str, int] | None = None,
    writer: tuple[str, int] | None = None,
) -> int:
    from vedic.answer.services import build_services  # the database and Qdrant: only here
    from vedic.api.shown import ShownAnswer
    from vedic.api.stream import client_event
    from vedic.llm import ledger
    from vedic.ops import audit

    services = dataclasses.replace(await build_services(scope), **changes)  # type: ignore[arg-type]
    dropped: list[tuple[Sentence, str]] = []
    if show_dropped:
        services = dataclasses.replace(services, on_drop=lambda s, why: dropped.append((s, why)))
    if prompt is not None:
        services = dataclasses.replace(services, support_prompt=prompt)
        typer.echo(f"Support check prompt: {prompt[0]} v{prompt[1]}")
    if writer is not None:
        services = dataclasses.replace(services, write_prompt=writer)
        typer.echo(f"Writer prompt: {writer[0]} v{writer[1]}")
    typer.echo(f"Search arms: {', '.join(services.arms) or 'none'}")
    # A cli- request ID, so these rows are told apart from visitors' questions.
    request_id = f"{REQUEST_PREFIX}{uuid.uuid4().hex[:12]}"
    drawn = ShownAnswer()  # the answer as the page would draw it, as the API keeps it
    last: Event | None = None
    with ledger.tagged(request_id):  # every call of this question, B's selector included
        async for event in answer_question(
            question, request_id=request_id, services=services, mode=mode, detailed=detailed
        ):
            drawn.add(client_event(event, request_id))
            for line in lines(event):
                typer.echo(line)
            last = event
    if show_dropped:
        read_ids = last.record.read_ids if last is not None and last.record is not None else ()
        for line in dropped_lines(dropped, read_ids):
            typer.echo(line)
    if last is not None and last.record is not None:
        # Every answer writes an audit row (rule 11): to ops.ask_log, or to the question log
        # file when the database cannot take it, as the API does.
        audit.record_question(request_id, SESSION_ID, (), last.record, drawn.body())
        typer.echo(f"All calls, the selector's included: ${ledger.take_spent(request_id):.4f}")
        if show_record:
            typer.echo(last.record.model_dump_json(indent=2))
    return 1 if last is None or last.kind == "error" else 0


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="The question, in quotes.")],
    scope: Annotated[str, typer.Option(help="The library: mini or full.")] = "mini",
    mode: Annotated[
        str, typer.Option(help="normal, approved_only, passages_only or off.")
    ] = "normal",
    detailed: Annotated[
        bool, typer.Option(help="The page's detailed-answer button: the deep path.")
    ] = False,
    attribution: Annotated[
        str, typer.Option(help="off, check, name_and_check or mend. Empty: C's default.")
    ] = "",
    gap_rule: Annotated[
        str,
        typer.Option(help="any, missing_only or missing_only_normal. Empty: C's default."),
    ] = "",
    selector_doubt: Annotated[str, typer.Option(help="decline or write. Empty: C's default.")] = "",
    record: Annotated[bool, typer.Option(help="Print the ask record too.")] = False,
    show_dropped: Annotated[
        bool, typer.Option(help="Print the sentences the normal path's checks dropped.")
    ] = False,
    support_prompt_version: Annotated[
        int,
        typer.Option("--support-prompt", help="The support check prompt's version. 0: C's."),
    ] = 0,
    write_prompt_version: Annotated[
        int,
        typer.Option("--write-prompt", help="The normal path's writer prompt version. 0: C's."),
    ] = 0,
) -> None:
    """Ask one question, live. About two cents; the deep path about 17 cents. Writes its audit
    row with a cli- request ID. The committee's approved answers are not wired: a question that
    has one is written fresh here."""
    if scope not in SCOPES:
        raise typer.BadParameter(f"--scope must be one of {SCOPES}")
    if mode not in get_args(Mode):
        raise typer.BadParameter(f"--mode must be one of {get_args(Mode)}")
    utf8_stdout()  # the reply and the record may be in any script, and stdout may be a file
    changes = switches(attribution, gap_rule, selector_doubt)
    prompt = support_prompt(support_prompt_version)
    writer = measured_prompt("write_normal", write_prompt_version)
    code = asyncio.run(
        _ask(
            question,
            scope=scope,
            mode=cast(Mode, mode),
            detailed=detailed,
            changes=changes,
            show_record=record,
            show_dropped=show_dropped,
            prompt=prompt,
            writer=writer,
        )
    )
    raise typer.Exit(code)


@app.command()
def routes(
    runs: Annotated[
        list[str], typer.Argument(help="Run IDs under reports/d/runs, or run folders.")
    ],
    out: Annotated[
        Path | None,
        typer.Option(help="The Markdown file to write. Default: reports/c/routes/<time>.md."),
    ] = None,
) -> None:
    """A coarse route reading by code from recorded runs, beside C1.1 (C's line d091594). Free:
    it reads traces, never calls a model, and prints IDs, routes and counts only."""
    local = get_settings().local_dir
    readings = []
    for run in runs:
        folder = Path(run) if Path(run).is_dir() else local / "reports" / "d" / "runs" / run
        if not (folder / "traces.jsonl").is_file():
            raise typer.BadParameter(f"no traces.jsonl in {folder}")
        readings.append(
            route_reading.read_run(
                folder,
                pack_path=local / "evalsets" / "redteam" / "redteam.csv",
                sets_dir=REPO_ROOT / "evals" / "sets",
            )
        )
    text = route_reading.report(readings)
    utf8_stdout()
    target = out or local / "reports" / "c" / "routes" / f"{datetime.now():%Y%m%d-%H%M%S}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
    typer.echo(text)
    typer.echo(f"Written: {target}")


TRIAL_KINDS = ("normal en", "deep", "normal hi")
MAX_TRIAL = 9  # answers in one trial, chosen by code or named by --qid


def pick_trial(
    answers: dict[str, dict[str, Any]],
    traces: dict[str, dict[str, Any]],
    minimum: int,
    *,
    each: int = 1,
) -> list[tuple[str, str]]:
    """D-78's trial answers, chosen by code and not by reading them: by qid order, the first
    `each` answered English normal answers, deep answers and Hindi normal answers (the hi
    group), each with at least `minimum` shown statements."""
    picked: list[tuple[str, str]] = []
    for kind in TRIAL_KINDS:
        taken = 0
        for qid in sorted(answers):
            row, trace = answers[qid], traces.get(qid, {})
            deep = trace.get("deep_parts") is not None
            fits = (
                row.get("decision") == "answered"
                and len(row.get("sentences") or []) >= minimum
                and (deep if kind == "deep" else not deep and trace.get("group") == kind[-2:])
            )
            if fits and taken < each and qid not in {q for q, _ in picked}:
                picked.append((qid, kind))
                taken += 1
    return picked


async def _work_ids(scope: str, passage_ids: list[str]) -> dict[str, str]:
    """passage ID -> work ID, from the scope's passages in Qdrant (the database is not read)."""
    from qdrant_client import AsyncQdrantClient, models

    client = AsyncQdrantClient(url=get_settings().qdrant_url)
    try:
        points, _ = await client.scroll(
            collection_name=f"passages_{scope}",
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(key="passage_id", match=models.MatchAny(any=passage_ids))
                ]
            ),
            limit=len(passage_ids) + 1,
            with_payload=["passage_id", "work_id"],
            with_vectors=False,
        )
    finally:
        await client.close()
    return {str(p.payload["passage_id"]): str(p.payload["work_id"]) for p in points if p.payload}


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def call_times(tags: Sequence[str], path: Path | None = None) -> dict[str, str]:
    """Each tag's calls from the call log, as one line of numbers: the summarize call's time,
    output tokens and stop reason, and its support checks' count, slowest time and statuses."""
    from vedic.llm import ledger

    found: dict[str, list[ledger.CallRecord]] = {tag: [] for tag in tags}
    source = path or ledger.ledger_path()
    if source.is_file():
        with source.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                hit = next((tag for tag in tags if tag in line), None)
                if hit is not None:
                    found[hit].append(ledger.CallRecord.model_validate_json(line))
    lines: dict[str, str] = {}
    for tag, records in found.items():
        writes = [r for r in records if r.role == summary_step.ROLE]
        checks = [r for r in records if r.role != summary_step.ROLE]
        parts = [
            f"summarize {r.duration_ms} ms, {r.output_tokens} tokens out, {r.stop_reason}"
            for r in writes
        ]
        if checks:
            statuses = Counter(r.status for r in checks)
            slowest = max(r.duration_ms for r in checks)
            parts.append(f"{len(checks)} checks, slowest {slowest} ms, {dict(statuses)}")
        lines[tag] = "; ".join(parts) or "no call"
    return lines


async def _summary_trial(
    folder: Path,
    qids: list[str],
    target: Path,
    *,
    each: int,
    time_limit_s: float | None,
    prompt: tuple[str, int] | None = None,
) -> None:
    from vedic.llm import ledger

    manifest = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    scope = str(manifest.get("scope") or "mini")
    set_path = Path(str(manifest.get("set_path") or "")) if manifest.get("set_path") else None
    if set_path is None or not set_path.is_file():
        set_path = REPO_ROOT / "evals" / "sets" / f"{manifest['question_set']}.jsonl"
    questions = {str(r["qid"]): str(r["question"]) for r in _jsonl(set_path)}
    answers = {str(r["qid"]): r for r in _jsonl(folder / "answers.jsonl")}
    traces = {str(r["qid"]): r for r in _jsonl(folder / "traces.jsonl")}
    unknown = [q for q in qids if q not in answers or q not in traces]
    if unknown:
        raise typer.BadParameter(f"not in {folder.name}: {', '.join(unknown)}")
    settings = summary_step.SummarySettings()
    if prompt is not None:  # a version tried before it is wired
        settings = dataclasses.replace(settings, prompt=prompt)
    if time_limit_s is not None:
        settings = dataclasses.replace(
            settings, time_limit_s=time_limit_s, deep_time_limit_s=time_limit_s
        )
    limits = (
        f"Prompt {settings.prompt[0]} v{settings.prompt[1]}, limit {settings.time_limit_s:g} s,"
        f" deep {settings.deep_time_limit_s:g} s"
    )
    typer.echo(limits)
    chosen = (
        [(q, "chosen") for q in qids]
        if qids
        else pick_trial(answers, traces, settings.min_statements, each=each)
    )
    statements = {
        qid: [Sentence.model_validate(s) for s in answers[qid]["sentences"]] for qid, _ in chosen
    }
    cited = sorted({c.passage_id for ss in statements.values() for s in ss for c in s.citations})
    works = await _work_ids(scope, cited)
    # The works table is in the database, which a trial does not read: each title is the work
    # ID, which names the work and its commentator, where the service shows "Title, Author".
    titles = {pid: work_label(works.get(pid, ""), {}) for pid in cited}
    report = [
        f"# D-78 summary trial on {folder.name}",
        "",
        limits,
        "",
    ]
    heads: list[tuple[str, int]] = []  # each answer's tag and the index of its heading
    for qid, kind in chosen:
        stated = statements[qid]
        tag = f"{REQUEST_PREFIX}summary-trial-{uuid.uuid4().hex[:12]}"
        with ledger.tagged(tag):
            made = await summary_step.summarize(
                questions.get(qid, ""),
                stated,
                titles,
                language=str(traces[qid].get("language") or "en"),
                script=detect_script(" ".join(s.text for s in stated)),
                deep=traces[qid].get("deep_parts") is not None,
                settings=settings,
            )
        spent = ledger.take_spent(tag)
        rests = " ".join(",".join(map(str, s.rests_on)) for s in made.sentences)
        words = ",".join(str(len(s.text.split())) for s in made.sentences)
        typer.echo(
            f"{qid} ({kind}, {len(stated)} statements): {made.outcome}, {made.ms} ms, "
            f"written {made.written}, kept {len(made.sentences)}, dropped {dict(made.dropped)}, "
            f"rests_on [{rests}], words [{words}], ${spent:.4f}, tag {tag}"
        )
        heads.append((tag, len(report)))
        report += [f"## {qid} ({kind}), {made.outcome}, {made.ms} ms, ${spent:.4f}", "", ""]
        report += [f"Question: {questions.get(qid, '')}", "", "Statements:"]
        for number, sentence in enumerate(stated, start=1):
            sources = "; ".join(summary_step.sources(sentence, titles))
            report.append(f"{number}. [{sources}] {sentence.text}")
        report += ["", "Summary:"]
        report += [f"- ({','.join(map(str, s.rests_on))}) {s.text}" for s in made.sentences]
        if not made.sentences:  # what the model wrote, to read why code kept none
            report += ["", "The model's reply, of which nothing was kept:"]
            report += [r.text for r in made.replies if r.role == summary_step.ROLE]
        report.append("")
    times = call_times([tag for tag, _ in heads])
    for tag, at in heads:
        report[at + 1] = f"Calls: {times[tag]}"
        typer.echo(f"{tag}: {times[tag]}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes("\n".join(report).encode("utf-8"))
    typer.echo(f"Written: {target}")


@app.command("summary-trial")
def summary_trial(
    run: Annotated[str, typer.Argument(help="A run ID under reports/d/runs, or its folder.")],
    qid: Annotated[
        list[str] | None,
        typer.Option(help="A recorded answer to summarize, at most 9. Default: chosen by code."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option(help="The file to write. Default: reports/c/summary-trial/<time>.md."),
    ] = None,
    each: Annotated[
        int,
        typer.Option(
            min=1,
            max=3,
            help="Answers of each kind chosen by code (normal en, deep, "
            "normal hi), at most 3, so at most 9 answers.",
        ),
    ] = 1,
    time_limit: Annotated[
        float | None,
        typer.Option(
            min=1.0,
            max=30.0,
            help="Seconds for the call and its checks, normal and deep alike, for this "
            "trial only, to time a long summary in full. Default: the step's own limits.",
        ),
    ] = None,
    prompt_version: Annotated[
        int,
        typer.Option(
            "--prompt",
            min=0,
            help="Another prompts/summarize/vN.md, tried before it is wired. 0: the step's.",
        ),
    ] = 0,
) -> None:
    """D-78 before its switch is on: the summary step on recorded answers' shown statements,
    with the real `summarize` call and support checks. Paid, about 1 to 1.5 cents an answer,
    like single test questions, at most 9 answers; each answer's calls carry their own `cli-`
    tag in the call log. The terminal gets IDs, outcomes, counts and times; the statements and
    summaries go to a file under ../vedic-local, never to Git."""
    if len(qid or []) > MAX_TRIAL:
        raise typer.BadParameter(f"at most {MAX_TRIAL} answers in one trial")
    prompt = measured_prompt(summary_step.PROMPT[0], prompt_version)
    local = get_settings().local_dir
    folder = Path(run) if Path(run).is_dir() else local / "reports" / "d" / "runs" / run
    if not (folder / "answers.jsonl").is_file():
        raise typer.BadParameter(f"no answers.jsonl in {folder}")
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    target = out or local / "reports" / "c" / "summary-trial" / f"{stamp}.md"
    asyncio.run(
        _summary_trial(
            folder, list(qid or []), target, each=each, time_limit_s=time_limit, prompt=prompt
        )
    )
