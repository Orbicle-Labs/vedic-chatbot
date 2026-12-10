"""vedic ops: modes, spend and review tools. Session D."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import typer

from vedic.llm import holds, ledger
from vedic.llm.config import model_book

app = typer.Typer(no_args_is_help=True)


@app.command()
def calls(
    since: str = typer.Option("", help="From this UTC time, ISO, such as 2026-12-09T15:00."),
    until: str = typer.Option("", help="Before this UTC time, ISO."),
    tags: Annotated[
        Path | None,
        typer.Option(help="A file of request IDs, one a line (a load test's request_ids.txt)."),
    ] = None,
    as_json: bool = typer.Option(False, "--json", help="The whole count as JSON."),
) -> None:
    """The call log counted by status, role and question (vedic.ops.calls): a provider's
    limits (rate_limit, overloaded, timeout) against the hardware. Costs nothing."""
    from vedic.ops import calls as counting

    try:
        start = counting.when(since) if since else None
        end = counting.when(until) if until else None
        wanted = (
            {line.strip() for line in tags.read_text(encoding="utf-8").splitlines() if line.strip()}
            if tags is not None
            else None
        )
    except (OSError, ValueError) as error:
        typer.echo(f"Refused: {type(error).__name__}: {error}.")
        raise typer.Exit(2) from None
    records, broken = ledger.read()
    body = counting.count(counting.chosen(records, since=start, until=end, tags=wanted))
    if as_json:
        typer.echo(json.dumps(body, indent=2))
        return
    typer.echo(f"Call log: {ledger.ledger_path()}    broken lines skipped: {broken}")
    if wanted is not None:
        typer.echo(f"Request IDs given: {len(wanted)}; with calls: {body['questions']}")
    typer.echo(
        f"Attempts {body['attempts']}, calls {body['calls']}, asked again {body['asked_again']}, "
        f"failed calls {body['failed_calls'] or 'none'}"
    )
    typer.echo(f"Statuses: {body['statuses']}")
    if body["errors"]:
        typer.echo(f"Errors: {body['errors']}")
    for role, statuses in body["by_role"].items():
        seconds = body["seconds_ok"].get(role, {})
        typer.echo(
            f"  {role:<28} {statuses}  ok p50 {seconds.get('p50')} s, p95 {seconds.get('p95')} s"
        )
    usd = body["question_usd"]
    typer.echo(
        f"Cost ${body['cost_usd']:.4f} ({body['cost_unknown']} attempts of unknown charge); "
        f"per question mean {usd['mean']}, p95 {usd['p95']}, highest {usd['max']}"
    )


@app.command()
def spend(
    day: str = typer.Option("", help="A UTC date as YYYY-MM-DD. Today if left out."),
) -> None:
    """Model spend for one day, from the call log. Costs nothing."""
    chosen = day or ledger.now_utc().date().isoformat()
    records, broken = ledger.read()
    todays = [record for record in records if record.day == chosen]
    by_provider: dict[str, float] = defaultdict(float)
    for record in todays:
        by_provider[record.provider] += record.cost_usd
    total = sum(by_provider.values())
    typer.echo(f"Day (UTC): {chosen}    Call log: {ledger.ledger_path()}")
    typer.echo(f"Attempts: {len(todays)}    Failed: {sum(r.status != 'ok' for r in todays)}")
    for provider in sorted(by_provider):
        typer.echo(f"  {provider:<10} ${by_provider[provider]:.6f}")
    book = model_book()
    typer.echo(f"Total ${total:.6f} of the daily cap ${book.daily_cap_usd:.2f}")
    visitor = book.visitor_daily_cap_usd
    typer.echo(
        "A visitor's question: "
        + ("no cap" if visitor is None else f"its own daily cap ${visitor:.2f}")
    )
    # What the cap counts beyond the spend (vedic.llm.holds): calls in flight or of unknown
    # charge, for this day, and today the batches submitted and not yet fetched.
    held = holds.open_holds(chosen)
    batches = ledger.reserved_usd() if chosen == ledger.now_utc().date().isoformat() else 0.0
    if held:
        typer.echo(
            f"Held for {len(held)} attempt(s) in flight or of unknown charge: "
            f"${sum(held.values()):.6f}, until the day ends or the cost is logged."
        )
    if batches:
        typer.echo(f"Held for batches not yet fetched: ${batches:.6f}.")
    if held or batches:
        counted = total + sum(held.values()) + batches
        room = max(0.0, book.daily_cap_usd - counted)
        typer.echo(f"The cap counts ${counted:.6f}; room left ${room:.6f}.")
    incomplete = [record for record in todays if not record.cost_complete]
    failed = [r for r in incomplete if r.status != "ok"]
    bounded = [r for r in failed if r.cost_usd > 0]  # a stream that broke or was left early
    unknown = [r for r in failed if r.cost_usd <= 0]  # failed before any usage came back
    unpriced = [r for r in incomplete if r.status == "ok"]
    if bounded:
        typer.echo(
            f"Counted at an upper bound for {len(bounded)} stream(s) that broke or were left "
            f"early: ${sum(r.cost_usd for r in bounded):.6f} of the total, the prompt and what "
            "was written. The real charge is not higher."
        )
    if unknown:
        typer.echo(
            f"Cost unknown for {len(unknown)} failed attempt(s): the provider reported no usage, "
            "so they count as $0 in the total. The cap holds the worst case of a timed-out or "
            "cancelled one for the rest of its day: vedic ops holds"
        )
    if unpriced:
        typer.echo(
            f"Some costs are incomplete for {len(unpriced)} call(s): a price is missing in "
            "config/models.yaml for " + ", ".join(sorted({r.model for r in unpriced})) + "."
        )
    # A call carries its origin as a tag: a question's request ID (the API, `vedic answer`),
    # a run's question (`vedic eval run`, `redteam`, `routes`), or a paid test (pytest-<test>).
    # One with none came from elsewhere, so it is named at once (2 Dec: a test run's 375 calls).
    untagged = [record for record in todays if record.tag is None]
    if untagged:
        roles = Counter(record.role or "embedding" for record in untagged)
        listed = ", ".join(f"{role} {count}" for role, count in roles.most_common())
        typer.echo(
            f"With no tag: {len(untagged)} attempt(s), "
            f"${sum(r.cost_usd for r in untagged):.6f} ({listed}). They came from a test, a "
            "script, or a command that does not tag its calls."
        )
    if broken:
        typer.echo(f"Skipped {broken} broken line(s) in the call log.")


BY_MAX = 40  # the label of who gave a hold back


def _can_type() -> bool:
    import sys

    return sys.stdin.isatty()


@app.command("holds")
def holds_command(
    day: str = typer.Option("", help="A UTC date as YYYY-MM-DD. Today if left out."),
    release: str = typer.Option(
        "", "--release", help="Give one hold back, by its key. Only a person, after checking."
    ),
    by: str = typer.Option(
        "", "--by", help="With --release: who gives it back, as a short label such as a name."
    ),
) -> None:
    """What the daily cap holds beyond the spend, hold by hold (vedic.llm.holds). Costs nothing.

    A hold is kept when a call's charge is unknown (a time-out, a cancel) and counts until
    the UTC day ends. `--release <key> --by <label>` gives one back by hand. That loosens the
    money guard, so it asks for a typed "yes" and refuses where nobody can type: first check
    the provider's usage page that the call was not billed, or that its cost is already in the
    call log. Every release is kept with its label in a file that is never removed."""
    chosen = day or ledger.now_utc().date().isoformat()
    listed = holds.listing(chosen)
    typer.echo(f"Day (UTC): {chosen}    Holds: {holds.holds_path(chosen)}")
    if not listed:
        typer.echo("No open hold.")
    for item in listed:
        why = f" ({item.why})" if item.why else ""
        typer.echo(f"  {item.key:<26} ${item.usd:.6f}  {item.role or '-':<14} {item.state}{why}")
    if listed:
        typer.echo(f"Held in all: ${sum(item.usd for item in listed):.6f}")
    given_back = [line for line in holds.releases_by_hand() if line.get("day") == chosen]
    for line in given_back:
        typer.echo(
            f"  given back by hand: {line.get('key')}  ${float(str(line.get('usd', 0))):.6f}  "
            f"by {line.get('by')} at {line.get('ts')}"
        )
    if given_back:
        typer.echo(f"Every release by hand is kept in {holds.releases_path()}")
    if not release:
        return
    wanted = next((item for item in listed if item.key == release), None)
    if wanted is None:
        typer.echo(f"Refused: the day holds no open hold {release}.")
        raise typer.Exit(2)
    label = by.strip()
    if not label or len(label) > BY_MAX or not all(c.isalnum() or c in " ._-" for c in label):
        typer.echo(
            "Refused: --release needs --by <label>, who gives the hold back: letters, digits, "
            f"spaces, dots and dashes, at most {BY_MAX} characters. Never a key or a token."
        )
        raise typer.Exit(2)
    if not _can_type():
        typer.echo('Refused: a hold is given back only by a person who types "yes" here.')
        raise typer.Exit(2)
    typer.echo(
        f"This gives ${wanted.usd:.6f} back to the cap for {wanted.role or 'a call'}. Do it only "
        "after the provider's usage page shows the call was not billed, or is already counted."
    )
    answer = typer.prompt('Type "yes" to give it back', default="", show_default=False)
    if answer.strip().lower() != "yes":
        typer.echo("Nothing was changed.")
        raise typer.Exit(1)
    given = holds.release_by_hand(release, chosen, by=label)
    typer.echo(f"Given back: ${given or 0.0:.6f}, by {label}. Kept in {holds.releases_path()}")
    typer.echo("The room left shows in: vedic ops spend")


@app.command()
def mode(
    set_to: str = typer.Option(
        "", "--set", help="normal, approved_only, passages_only or off. Empty: show only."
    ),
) -> None:
    """The operating mode the API reads on every request (vedic.guard.modes). Costs nothing."""
    from vedic.guard import modes

    if set_to:
        if set_to not in modes.MODES:
            typer.echo(f"Refused: the mode must be one of {', '.join(modes.MODES)}.")
            raise typer.Exit(2)
        path = modes.set_mode(set_to)
        typer.echo(
            f"Set to {set_to} in ops.flags (mirror {path}). "
            f"The API takes it within {modes.CACHE_S:g} s."
        )
    stored = modes.stored_mode()
    reader = modes.ModeReader()
    typer.echo(f"Stored mode: {stored}    Mode a question gets now: {reader()}")


@app.command("batch-usage")
def batch_usage(
    batch: str = typer.Option(..., "--batch", help="An ended batch's ID, such as msgbatch_..."),
) -> None:
    """Each reply's output tokens of an ended batch, read again from the provider: the largest,
    the 95th percentile and the median. Free, and nothing goes to the call log."""
    import asyncio
    import statistics

    from vedic.llm.batch import batch_usage as read_usage

    usage = asyncio.run(read_usage(batch))
    done = [u for u in usage if u.status == "succeeded"]
    typer.echo(f"Batch {batch}: {len(usage)} items, {len(done)} succeeded")
    if not done:
        return
    outs = sorted(u.output_tokens for u in done)
    p95 = statistics.quantiles(outs, n=100, method="inclusive")[94] if len(outs) > 1 else outs[0]
    stops: dict[str, int] = defaultdict(int)
    for u in done:
        stops[u.stop_reason or "none"] += 1
    typer.echo(
        f"Output tokens per reply: largest {outs[-1]}, 95th percentile {p95:.0f}, "
        f"median {statistics.median(outs):.0f}, all {sum(outs)}"
    )
    typer.echo("Stop reasons: " + ", ".join(f"{k} {v}" for k, v in sorted(stops.items())))
    read = sum(u.cache_read_tokens for u in done)
    written = sum(u.cache_write_tokens for u in done)
    prompt = read + written + sum(u.input_tokens for u in done)
    hits = sum(1 for u in done if u.cache_read_tokens)
    typer.echo(
        f"Cache: {hits} of {len(done)} replies read from it; prompt tokens read {read}, "
        f"written {written}, uncached {prompt - read - written}"
        + (f" ({read / prompt:.0%} read)" if prompt else "")
    )


@app.command("admin-tokens")
def admin_tokens() -> None:
    """How many review tokens the keys file holds, and their labels. Never a token (D2.5)."""
    from vedic.core.config import get_settings
    from vedic.guard.admin import parse_tokens

    secret = get_settings().admin_tokens
    labels = sorted(parse_tokens(secret.get_secret_value() if secret else None).values())
    if not labels:
        typer.echo("No admin token is set: the review API answers 401 to everyone (#161).")
        return
    typer.echo(f"{len(labels)} admin tokens, for: {', '.join(labels)}")


@app.command()
def retention(
    apply: bool = typer.Option(False, "--apply", help="Remove the due text. Without it: count."),
    days: int = typer.Option(0, min=0, help="Keep this many days. 0: as config/app.yaml says."),
) -> None:
    """Remove what visitors typed once config/app.yaml's days have passed, and keep each row's
    numbers and IDs (D3.4). Only counts without --apply. Costs nothing."""
    from vedic.ops import retention as keep

    n_days = days or keep.keep_days()
    before = keep.cutoff(n_days)
    counts = keep.count(before)
    typer.echo(f"Kept for {n_days} days: text written before {before:%Y-%m-%d %H:%M} UTC is due.")
    typer.echo(
        f"  ops.ask_log         {counts.questions} questions due, "
        f"{counts.kept_open} of them kept while their report is open"
    )
    typer.echo(f"  ops.feedback        {counts.notes} notes due")
    typer.echo(f"  question log file   {counts.file_rows} lines due")
    if counts.file_broken:
        typer.echo(
            f"  {counts.file_broken} broken lines in the question log file are kept as they "
            "are: a person reads and removes them, since retention cannot."
        )
    if not apply:
        typer.echo("Nothing removed. Add --apply to remove it.")
        return
    questions, notes = keep.apply_db(before)
    lines = keep.apply_file(before)
    typer.echo(f"Removed the text of {questions} questions, {notes} notes and {lines} file lines.")


@app.command("load-calls")
def load_calls() -> None:
    """Bring the gateway's call log into ops.llm_calls and recount ops.spend_daily, and the
    batch job files into ops.jobs. The numbers page reads its cost per day from there. Loading
    twice adds nothing twice. Run each night before the report (infra/nightly.ps1). Free."""
    from vedic.ops import audit

    calls = audit.load_calls()
    jobs = audit.load_jobs()
    typer.echo(f"Loaded {calls} new call records into ops.llm_calls; ops.spend_daily recounted.")
    typer.echo(f"Loaded {jobs} batch job files into ops.jobs.")
    _, broken = ledger.read()
    if broken:
        typer.echo(f"Skipped {broken} broken line(s) in the call log.")


@app.command()
def backup(
    keep: int = typer.Option(7, min=1, help="Keep the newest N backups; older ones are removed."),
) -> None:
    """Back up Postgres (one pg_dump file) and every Qdrant collection (one snapshot each) into
    ../vedic-local/backups, with a manifest of sizes, hashes, rows and points (D3.4)."""
    from vedic.ops import backup as backups

    folder = backups.backup()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    size = sum(f["bytes"] for f in manifest["files"].values())
    typer.echo(f"Backup {folder.name}: {len(manifest['files'])} files, {size / 1e6:.1f} MB")
    typer.echo(f"  {len(manifest['tables'])} tables, {sum(manifest['tables'].values()):,} rows")
    for name, held in manifest["collections"].items():
        typer.echo(f"  {name}: {held['points']:,} points")
    typer.echo(f"  in {manifest['seconds']} s: {folder}")
    for gone in backups.prune(keep):
        typer.echo(f"  removed the older backup {gone}")


@app.command("restore-check")
def restore_check(
    backup: str = typer.Option("", help="The backup's folder name. The newest if left out."),
) -> None:
    """The restore test (D3.4): restore a backup into a scratch database and scratch Qdrant
    collections beside the live ones, check that every row, point and file came back, then
    remove the copies. Writes a report of numbers to ../vedic-local/reports/d/restore."""
    from vedic.ops import backup as backups

    folder = backups.backups_dir() / backup if backup else backups.latest()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    result = backups.restore_check(folder)
    body = backups.report(result, manifest)
    target = backups.reports_dir() / f"{folder.name}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    target.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    typer.echo(body)
    typer.echo(f"Report: {target}")
    if not result["passed"]:
        raise typer.Exit(1)


def _first(ids: list[str] | list[int], n: int = 10) -> str:
    shown = ", ".join(map(str, ids[:n]))
    return shown + (f" and {len(ids) - n} more" if len(ids) > n else "")


@app.command()
def audit(
    days: int = typer.Option(7, min=1, help="The last N days."),
    load: bool = typer.Option(
        False, "--load", help="First bring the question log file's rows into ops.ask_log."
    ),
) -> None:
    """Check the audit trail (D3.4, rule 11): rows that could not be replayed or reviewed,
    reports with no row, and rows only in the question log file. Counts and IDs only."""
    from vedic.ops import auditcheck

    since = ledger.now_utc() - timedelta(days=days)
    if load:
        typer.echo(f"Loaded {auditcheck.load_file()} rows from the question log file.")
    report = auditcheck.check(since)
    typer.echo(
        f"ops.ask_log since {since:%Y-%m-%d %H:%M} UTC: {report.rows} questions, ${report.usd}"
    )
    for decision, n in sorted(report.by_decision.items()):
        typer.echo(f"  {decision:<12} {n}")
    if report.errors:
        typer.echo("  errors: " + ", ".join(f"{e} {n}" for e, n in sorted(report.errors.items())))
    typer.echo(f"Reports: {report.reports}    Question log file rows: {report.file_rows}")
    problems = report.problems()
    for line in problems:
        typer.echo(f"  Problem: {line}")
    if report.reports_without_row:
        typer.echo(f"  Reports with no row: {_first(report.reports_without_row)}")
    if report.file_only:
        typer.echo(f"  Only in the file: {_first(report.file_only)}. --load brings them in.")
    if problems:
        raise typer.Exit(1)
    typer.echo("The audit trail is whole.")


@app.command("summaries")
def summaries_command(
    hours: float = typer.Option(24.0, min=0.1, help="The questions of the last N hours."),
    request: list[str] = typer.Option(  # noqa: B008 - typer reads a list option so
        [], "--request", help="Only these request IDs. Repeat."
    ),
) -> None:
    """D-78: what the summary on top did on this service, from ops.ask_log: per question its
    outcome, time, sentences and drops, and whether the row's summary agrees with the one the
    page was sent. Counts and IDs only, so the output may be passed on. Costs nothing."""
    from vedic.ops import summaries

    since = ledger.now_utc() - timedelta(hours=hours)
    rows = summaries.read(since, request)
    where = f"requests {', '.join(request)}" if request else f"since {since:%Y-%m-%d %H:%M} UTC"
    typer.echo(f"Summaries due in ops.ask_log, {where}: {len(rows)}")
    for row in rows:
        dropped = ",".join(f"{k}={v}" for k, v in sorted(row.dropped.items())) or "-"
        positions = "ok" if row.positions else "BAD"
        typer.echo(
            f"  {row.request_id}  {row.outcome:<10} {row.ms} ms  written {row.written} "
            f"shown {row.shown}  dropped {dropped}  answer {row.total_ms} ms "
            f"${row.cost_usd:.4f}  agrees {row.agrees}  positions {positions}"
        )
    total = summaries.totals(rows)
    typer.echo(
        f"Outcomes {total['outcomes']}; dropped {total['dropped']}; "
        f"time median {total['ms_median']} ms, most {total['ms_max']} ms"
    )
    if total["disagree"] or total["bad_positions"]:
        typer.echo(
            f"Problem: {total['disagree']} rows whose summary differs from the one sent, "
            f"{total['bad_positions']} with a position past the statements shown"
        )
        raise typer.Exit(1)


drafts_app = typer.Typer(
    no_args_is_help=True,
    help="Theme drafts: a free copy from the Answer laptop to the server (#402, D-60).",
)
app.add_typer(drafts_app, name="drafts")

SCOPES = ("full", "mini")


def _library_line(scope: str) -> str:
    """This database's own fingerprint line of the scope's library (session A's, read only)."""
    from vedic.core.database import get_engine
    from vedic.library.build import fingerprint

    if scope not in SCOPES:
        raise typer.BadParameter(f"--scope is one of {', '.join(SCOPES)}")
    return fingerprint(get_engine(), "mini" if scope == "mini" else "full")


def _outside_git(path: Path) -> Path:
    """The drafts file holds library text, so it never lies inside the repository (rule 1)."""
    from vedic.core.config import REPO_ROOT

    resolved = path.resolve()
    if resolved.is_relative_to(REPO_ROOT.resolve()):
        raise typer.BadParameter("the file holds library text: put it under ../vedic-local")
    return resolved


@drafts_app.command("export")
def drafts_export(
    out: str = typer.Option(..., "--out", help="The file to write, under ../vedic-local."),
    scope: str = typer.Option("full", help="The library the drafts cite: full or mini."),
    prefix: str = typer.Option(
        "gen-themes-", help="Export the drafts whose source request starts so."
    ),
) -> None:
    """Write the drafts still waiting for the committee into one file, with this laptop's
    library line, for `vedic ops drafts import` on the server. Costs nothing."""
    from vedic.ops import drafts

    path = _outside_git(Path(out))
    line = _library_line(scope)
    n = drafts.export_drafts(path, prefix=prefix, library=line)
    typer.echo(f"{n} drafts whose source request starts with {prefix!r} written to {path}")
    typer.echo(f"They cite: {line}")


@drafts_app.command("import")
def drafts_import(
    path: str = typer.Argument(..., help="A file made by `vedic ops drafts export`."),
    scope: str = typer.Option("full", help="The library the drafts cite: full or mini."),
) -> None:
    """Add the file's drafts for the committee. The whole file is refused when it cites another
    library than this one. A draft already here is kept as it is, and one that could not be
    approved is named and left out. Costs nothing: approval gives each its vector."""
    from vedic.ops import drafts

    file = _outside_git(Path(path))
    line = _library_line(scope)
    try:
        done = drafts.import_drafts(file, library=line)
    except drafts.DraftFileError as error:
        typer.echo(f"Refused, nothing written: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Library here: {line}")
    typer.echo(f"Added {len(done.added)}, already here {len(done.present)}.")
    if done.present:
        typer.echo(f"  Already here: {_first(list(done.present))}")
    if done.unservable:
        typer.echo(f"  Left out, the committee could not approve them: {len(done.unservable)}")
        for source, why in done.unservable:
            typer.echo(f"    {source}: {why}")
