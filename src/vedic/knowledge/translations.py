"""The translation sample (task A2.7, for test E7): search-only Hindi and English copies of the
mini library's passages. Session C owns the prompt `prompts/translations` (#111); session A
sends the passages, keys the copies and keeps them.

A Hindi passage gets an English copy, an English passage a Hindi copy, and a Sanskrit passage
both. The copies are search-only: never shown, never cited (rule 7). A copy is keyed by a hash
of its passage, the prompt and the model (rule 10), so a passage is never paid for twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.core.ids import content_hash

PROMPT = ("translations", 1)
ROLE = "translations"
TARGETS: dict[str, tuple[str, ...]] = {
    "hi": ("English",),
    "en": ("Hindi",),
    "sa": ("English", "Hindi"),
}
TOKENS_PER_CHAR = {"en": 1 / 2.77, "hi": 1 / 1.34, "sa": 1 / 1.20}  # C on #73
OUT_PER_TARGET = {"English": 1 / 2.77, "Hindi": 1 / 1.34}  # tokens per source character
OUT_BASE = 30


# What the model returns, as session C's prompts/translations/schema.json has it. A comment and
# not a docstring, so no description goes to the model.
class TranslationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    english: str
    hindi: str


@dataclass(frozen=True)
class PassageToTranslate:
    passage_id: str
    lang: str
    text: str


def item_key(passage: PassageToTranslate, prompt_sha: str, model_id: str) -> str:
    return content_hash(passage.text, passage.passage_id, prompt_sha, model_id)


def _escape(text: str) -> str:
    """So no passage text can open or close a tag."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def user_message(passage: PassageToTranslate) -> str:
    """The request: the languages asked for, then the passage, each in its tags."""
    targets = ", ".join(TARGETS[passage.lang])
    return f"<targets>{targets}</targets>\n<passage>\n{_escape(passage.text)}\n</passage>"


def translation_row(
    passage: PassageToTranslate, key: str, output: TranslationOutput
) -> dict[str, Any]:
    """The stored copies, with the check that each language asked for is there and no other."""
    asked = TARGETS[passage.lang]
    english = output.english.strip() if "English" in asked else ""
    hindi = output.hindi.strip() if "Hindi" in asked else ""
    complete = all(text for name, text in (("English", english), ("Hindi", hindi)) if name in asked)
    return {
        "key": key,
        "passage_id": passage.passage_id,
        "lang": passage.lang,
        "english": english,
        "hindi": hindi,
        "complete": complete,
    }


@dataclass(frozen=True)
class Estimate:
    items: int
    input_tokens: int
    output_tokens: int
    usd: float
    usd_worst: float


def estimate(
    passages: list[PassageToTranslate],
    *,
    system_chars: int,
    usd_in: float,
    usd_out: float,
    batch_discount: float,
    max_tokens: int,
) -> Estimate:
    system = round(system_chars / 2.77)
    tokens_in = sum(system + round(len(p.text) * TOKENS_PER_CHAR[p.lang]) for p in passages)
    tokens_out = sum(
        OUT_BASE + round(len(p.text) * sum(OUT_PER_TARGET[t] for t in TARGETS[p.lang]))
        for p in passages
    )
    usd = (tokens_in * usd_in + tokens_out * usd_out) * batch_discount / 1_000_000
    worst = (tokens_in * usd_in + max_tokens * len(passages) * usd_out) / 1_000_000
    return Estimate(len(passages), tokens_in, tokens_out, usd, worst)
