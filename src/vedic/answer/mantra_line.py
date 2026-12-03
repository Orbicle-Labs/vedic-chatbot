"""The mantra line above an answer about named mantras (#137, the lead's answer of 3 Dec, M1).

The lead chose the accented text, and the plain text for the Yajurveda, whose accented column
is written in another spelling in many mantras (#79); no pada text. The society answers no data
question, so this holds for the whole prototype. The text is shown exactly as stored (rule 6):
code reads it from the library by ID and changes nothing. Session X draws the line.

    {mantra_id, display, text}   display: the code-built reference, such as "Rigveda 1.1.1"
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from vedic.answer.references import mantra_label

PLAIN_VEDAS = frozenset({"yajur"})  # the lead's answer on #137: plain text for the Yajurveda


class StoredMantra(Protocol):
    """A mantra's row as session A stores it (`vedic.db.lib_read.MantraTextRow`)."""

    @property
    def veda(self) -> str: ...

    @property
    def text(self) -> str: ...

    @property
    def text_accented(self) -> str: ...


MantraTexts = Callable[[Sequence[str]], Mapping[str, StoredMantra]]


class MantraLine(BaseModel):
    """One line above the answer: which mantra, its reference, and its text as stored."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mantra_id: str
    display: str
    text: str


def shown_text(row: StoredMantra) -> str:
    """The stored form the line shows: accented, or plain for the Yajurveda. A mantra with no
    accented text stored shows its plain text."""
    if row.veda in PLAIN_VEDAS or not row.text_accented:
        return row.text
    return row.text_accented


def mantra_lines(
    mantra_ids: Sequence[str], rows: Mapping[str, StoredMantra], *, script: str
) -> tuple[MantraLine, ...]:
    """The lines in the order the mantras were named, each mantra once. A mantra the library
    does not return has no line."""
    return tuple(
        MantraLine(mantra_id=mantra_id, display=mantra_label(mantra_id, script), text=text)
        for mantra_id in dict.fromkeys(mantra_ids)
        if mantra_id in rows and (text := shown_text(rows[mantra_id]))
    )
