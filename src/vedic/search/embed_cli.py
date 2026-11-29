"""vedic embed: paid embedding runs. Session B.

Every command follows the contract of CLAUDE.md rule 4. It prints its item count, its token
estimate and its cost estimate, then:

- `--max-usd 0` stops there: nothing is sent and nothing is spent;
- an estimate above `--max-usd` is refused;
- with no `--max-usd` it waits for a typed "yes", refuses where nobody can type, and never
  takes an empty input as a yes.

`--max-usd` has no short form and no environment variable. The budget gate checks every
command that names `vedic` before it runs (docs/WORKFLOW.md section 11).
"""

from __future__ import annotations

import asyncio
import math
import sys
from collections.abc import Sequence
from typing import Annotated

import typer

from vedic.llm import Embeddings, embed
from vedic.llm.config import model_book
from vedic.search.embed import format_text, shorten
from vedic.search.vectors import FULL_DIM

app = typer.Typer(no_args_is_help=True)

MaxUsd = Annotated[
    float | None,
    typer.Option(
        "--max-usd",
        help="The most this run may cost, in US dollars. 0 prints the estimate and spends nothing.",
        show_default=False,
    ),
]

CHECK_DIM = 1536
MIN_COSINE = 0.9999
# Invented sentences, not library text, so the check needs no data and shows nothing private.
SAMPLE_TEXTS = (
    "The river runs past the old mill and turns toward the hills.",
    "A small lamp burns in the window of the house at the end of the lane.",
    "Morning light falls on the courtyard where the children play.",
    "The teacher writes three words on the board and asks for their meaning.",
    "Rain clouds gather over the fields before the evening meal.",
    "The traveller rests under a tree and counts the miles still to go.",
    "A bell rings twice, and the market slowly becomes quiet.",
    "The garden needs water every day during the dry months.",
    "Two friends share bread on the steps of the library.",
    "The mountain path is narrow, so the walkers go one by one.",
    "नदी पुरानी चक्की के पास से बहती है और पहाड़ों की ओर मुड़ती है।",
    "गली के अंत वाले घर की खिड़की में एक छोटा दीपक जलता है।",
    "सुबह की धूप आँगन में पड़ती है जहाँ बच्चे खेलते हैं।",
    "शिक्षक बोर्ड पर तीन शब्द लिखते हैं और उनका अर्थ पूछते हैं।",
    "शाम के भोजन से पहले खेतों पर बादल घिर आते हैं।",
    "यात्री पेड़ के नीचे आराम करता है और बची हुई दूरी गिनता है।",
    "घंटी दो बार बजती है और बाज़ार धीरे-धीरे शांत हो जाता है।",
    "सूखे महीनों में बगीचे को हर दिन पानी चाहिए।",
    "दो मित्र पुस्तकालय की सीढ़ियों पर रोटी बाँटते हैं।",
    "पहाड़ का रास्ता संकरा है, इसलिए यात्री एक-एक करके चलते हैं।",
)


def can_type() -> bool:
    """True when a person at a terminal can answer a question."""
    return sys.stdin.isatty()


def may_spend(estimate_usd: float, max_usd: float | None) -> bool:
    """Rule 4. True when the run may start. False for `--max-usd 0`. Exits on a refusal."""
    typer.echo(f"Cost estimate: at most ${estimate_usd:.6f}")
    if max_usd is None:
        if not can_type():
            typer.echo("Refused: no --max-usd was given, and nobody here can type a yes.")
            raise typer.Exit(2)
        answer = input("Type yes to run it: ")
        if answer.strip().lower() != "yes":
            typer.echo("Not started.")
            raise typer.Exit(1)
        return True
    if max_usd < 0:
        typer.echo("Refused: --max-usd cannot be negative.")
        raise typer.Exit(2)
    if max_usd == 0:
        typer.echo("--max-usd 0: estimate only. Nothing was sent and nothing was spent.")
        return False
    if estimate_usd > max_usd:
        typer.echo(f"Refused: the estimate is above --max-usd {max_usd}.")
        raise typer.Exit(1)
    return True


def cosine(first: Sequence[float], second: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    norms = math.sqrt(sum(a * a for a in first)) * math.sqrt(sum(b * b for b in second))
    return dot / norms


async def _both_sizes(texts: list[str]) -> tuple[Embeddings, Embeddings]:
    full = await embed(texts, dim=FULL_DIM)
    short = await embed(texts, dim=CHECK_DIM)
    return full, short


@app.callback()
def main() -> None:
    """Paid embedding runs. Every command takes --max-usd."""


@app.command("shortening-check")
def shortening_check(max_usd: MaxUsd = None) -> None:
    """Our shortened vector against the API's vector at 1,536, on 20 invented texts."""
    model = model_book().embedding
    texts = [format_text("doc-v1", text) for text in SAMPLE_TEXTS]
    chars = 2 * sum(len(text) for text in texts)
    typer.echo(
        f"Items: {len(texts)} invented texts, each embedded at {FULL_DIM} and at {CHECK_DIM}. "
        f"Tokens: at most {chars}, one per character."
    )
    if not may_spend(chars * model.usd_in / 1_000_000, max_usd):
        return
    full, short = asyncio.run(_both_sizes(texts))
    cosines = [
        cosine(shorten(long_vector, CHECK_DIM), short_vector)
        for long_vector, short_vector in zip(full.vectors, short.vectors, strict=True)
    ]
    lengths = [math.sqrt(sum(value * value for value in vector)) for vector in short.vectors]
    typer.echo(
        f"Lowest cosine of ours against the API's: {min(cosines):.6f}. "
        f"The API's vectors at {CHECK_DIM} have lengths {min(lengths):.4f} to {max(lengths):.4f}. "
        f"Paid: ${full.cost_usd + short.cost_usd:.6f}."
    )
    if min(cosines) < MIN_COSINE:
        typer.echo(f"FAILED: a cosine is below {MIN_COSINE}. Shortening is not safe.")
        raise typer.Exit(1)
    typer.echo(f"PASSED: every cosine is at least {MIN_COSINE}.")
