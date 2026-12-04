"""The deep writer (ARCHITECTURE 6.3, step D5, task C3.3).

Sonnet writes a longer answer from the whole commentaries the deep path read, part by part,
one part for each sub-question of the plan. It uses the normal writer's machinery: passages
as documents split into sentences by code, citations on, the stream cut into `Sentence`
objects by code, and the same words for "not in the passages" and "only partly".

The model opens each part with a marker alone on a line, `[[PART n]]`. Code reads the marker,
removes it, and gives every sentence the number of its part. The page shows each part under
its sub-question, which code takes from the plan, so the model writes no heading.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vedic.answer.writer import write
from vedic.contracts.models import Passage, Sentence
from vedic.llm import Reply

ROLE = "write_deep"
PROMPT = ("write_deep", 1)
# v1 plus one rule: a sentence that changes source names it (C4.2, setting `attribution`).
PROMPT_NAMING = ("write_deep", 2)


def prompt_for(*, naming: bool, strict_gap: bool) -> tuple[str, int]:
    """The deep writer's prompt for the settings, as `writer.prompt_for`: v3 and v4 report a
    gap only for a part left out."""
    return {
        (False, False): PROMPT,
        (True, False): PROMPT_NAMING,
        (False, True): ("write_deep", 3),
        (True, True): ("write_deep", 4),
    }[(naming, strict_gap)]


_MARKER = re.compile(r"\[\[\s*PART\s+(\d+)\s*\]\]", re.IGNORECASE)
_TAGS = re.compile(r"<\s*/?\s*(question|parts|part)\b[^>]*>", re.IGNORECASE)


def user_message(
    question: str, parts: Sequence[str], language: str, script: str, note: str | None = None
) -> str:
    """The changing part of the call. The documents go before it. A `note` from code, such as
    the report-only note (#222), goes last."""
    listed = "\n".join(
        f'<part n="{number}">{_TAGS.sub(" ", part)}</part>' for number, part in enumerate(parts, 1)
    )
    message = (
        f"<reply_language>{language}</reply_language>\n"
        f"<reply_script>{script}</reply_script>\n"
        f"<question>\n{_TAGS.sub(' ', question)}\n</question>\n"
        f"<parts>\n{listed}\n</parts>"
    )
    return f"{message}\n{note}" if note else message


class DeepEvent(BaseModel):
    """A sentence of the deep answer with the number of its part, or the end of the writing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["sentence", "done"]
    part: int = 1
    sentence: Sentence | None = None
    reply: Reply | None = None
    not_in_passages: bool = False
    gap_reported: bool = False


class _Parts:
    """Reads the markers out of the sentences, in order."""

    def __init__(self, count: int) -> None:
        self.count = max(count, 1)
        self.current = 1

    def _number(self, match: re.Match[str]) -> int:
        return min(max(int(match.group(1)), 1), self.count)

    def read(self, text: str) -> tuple[int, str]:
        """The part of this sentence and its text without markers. A marker at the start opens
        the part of this sentence; a marker later on opens the part of the next one."""
        leading = re.match(rf"^\s*(?:{_MARKER.pattern}\s*)+", text, re.IGNORECASE)
        if leading:
            self.current = self._number(list(_MARKER.finditer(leading.group(0)))[-1])
            text = text[leading.end() :]
        part = self.current
        later = list(_MARKER.finditer(text))
        if later:
            self.current = self._number(later[-1])
            text = _MARKER.sub(" ", text)
        return part, " ".join(text.split())


async def write_deep(
    question: str,
    parts: Sequence[str],
    passages: Sequence[Passage],
    *,
    language: str,
    script: str,
    titles: Mapping[str, str] | None = None,
    prompt: tuple[str, int] = PROMPT,
    note: str | None = None,
) -> AsyncIterator[DeepEvent]:
    """Write the deep answer from these passages only, sentence by sentence, then `done`.

    Truncated and Refused pass through, as in the normal writer: the sentences already given
    are whole and keep their checks. `note` goes last in the message (#222)."""
    reader = _Parts(len(parts))
    async for event in write(
        question,
        passages,
        language=language,
        script=script,
        titles=titles,
        role=ROLE,
        prompt=prompt,
        user=user_message(question, parts, language, script, note),
    ):
        if event.sentence is None:
            yield DeepEvent(
                kind="done",
                reply=event.reply,
                not_in_passages=event.not_in_passages,
                gap_reported=event.gap_reported,
            )
            continue
        part, text = reader.read(event.sentence.text)
        if not text:
            continue  # a marker alone on its line
        sentence = event.sentence.model_copy(update={"text": text})
        yield DeepEvent(kind="sentence", part=part, sentence=sentence)
