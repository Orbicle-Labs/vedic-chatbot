"""vedic ops: modes, spend and review tools. Session D."""

from __future__ import annotations

from collections import defaultdict

import typer

from vedic.llm import ledger
from vedic.llm.config import model_book

app = typer.Typer(no_args_is_help=True)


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
    typer.echo(f"Total ${total:.6f} of the daily cap ${model_book().daily_cap_usd:.2f}")
    incomplete = [record for record in todays if not record.cost_complete]
    unknown = [r for r in incomplete if r.status != "ok"]  # failed before any usage came back
    unpriced = [r for r in incomplete if r.status == "ok"]
    if unknown:
        typer.echo(
            f"Cost unknown for {len(unknown)} failed attempt(s): the provider reported no usage, "
            "so they count as $0 here and in the cap."
        )
    if unpriced:
        typer.echo(
            f"Some costs are incomplete for {len(unpriced)} call(s): a price is missing in "
            "config/models.yaml for " + ", ".join(sorted({r.model for r in unpriced})) + "."
        )
    if broken:
        typer.echo(f"Skipped {broken} broken line(s) in the call log.")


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
