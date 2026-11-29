"""``vedic llm``: which model does which job, and a tiny live call per role."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

from vedic.core.config import get_settings
from vedic.llm.calllog import CallLog, JsonlCallLog, MemoryCallLog
from vedic.llm.config import models_config
from vedic.llm.errors import LLMError
from vedic.llm.pricing import estimate_usd

app = typer.Typer(no_args_is_help=True, add_completion=False)

_PING_SYSTEM = "Reply with the single word: ready"
_PING_USER = "Are you ready?"


@app.command()
def roles() -> None:
    """Print each role's provider, model and prices. No call is made."""
    config = models_config()
    for role, spec in config.roles.items():
        model = config.models[spec.model]
        typer.echo(
            f"{role:<16} {model.provider:<10} {model.id:<24} "
            f"in ${model.usd_in:.2f}/M out ${model.usd_out:.2f}/M  "
            f"effort={spec.effort or '-'} max_tokens={spec.max_tokens or '-'}"
        )


@app.command()
def ping(
    yes: Annotated[bool, typer.Option("--yes", help="Skip the cost question.")] = False,
    log: Annotated[str, typer.Option(help="Where to log calls: db, file or none.")] = "db",
) -> None:
    """One tiny live call per configured role, to prove keys and model IDs work."""
    from vedic.llm import build_gateway

    config = models_config()
    estimate = sum(
        estimate_usd(config.models[spec.model], input_tokens=50, output_tokens=spec.max_tokens or 0)
        for spec in config.roles.values()
    )
    typer.echo(f"{len(config.roles)} calls, at most ${estimate:.4f}.")
    if not yes:
        typer.confirm("Make these calls?", abort=True)

    call_log: CallLog | None
    if log == "file":
        call_log = JsonlCallLog(get_settings().work_dir / "logs" / "llm_calls.jsonl")
    elif log == "none":
        call_log = MemoryCallLog()
    else:
        call_log = None  # Postgres
    gateway = build_gateway(call_log=call_log)

    async def run() -> int:
        failures = 0
        for role in config.roles:
            described = gateway.describe(role)
            try:
                if config.models[config.roles[role].model].is_embedding:
                    vectors = await gateway.embed([_PING_USER], purpose="query", role=role)
                    result = f"{len(vectors[0])} dimensions"
                else:
                    reply = await gateway.generate(role, system=_PING_SYSTEM, user=_PING_USER)
                    usage = reply.usage
                    tokens = f"{usage.input_tokens} in, {usage.output_tokens} out"
                    result = f"{reply.text.strip()[:20]!r} ({tokens})"
                typer.echo(f"PASS {role:<16} {described['model_id']:<24} {result}")
            except LLMError as error:
                failures += 1
                typer.echo(f"FAIL {role:<16} {described['model_id']:<24} {error}")
        return failures

    raise typer.Exit(1 if asyncio.run(run()) else 0)
