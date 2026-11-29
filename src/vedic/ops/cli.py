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
    if any(not record.cost_complete for record in todays):
        typer.echo("Some costs are incomplete: a price is missing in config/models.yaml.")
    if broken:
        typer.echo(f"Skipped {broken} broken line(s) in the call log.")
