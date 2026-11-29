"""References shown to the user, built by code from IDs (rule 5, ARCHITECTURE 8.5).

A reference names the mantra (the Veda and its number) and the work (its display title and
author from the `works` table). A model never writes one: the writer's citations carry our
passage IDs, and code looks up each passage's mantra and work.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from vedic.contracts.models import Passage, Reference, Sentence

# The Veda's name, by the first part of a mantra ID.
_VEDA_NAMES: dict[str, dict[str, str]] = {
    "rig": {"Latn": "Rigveda", "Deva": "ऋग्वेद"},
    "sama": {"Latn": "Samaveda", "Deva": "सामवेद"},
    "yajur": {"Latn": "Yajurveda", "Deva": "यजुर्वेद"},
    "atharva": {"Latn": "Atharvaveda", "Deva": "अथर्ववेद"},
}


class WorkNames(BaseModel):
    """A work's names for display, from the `works` table."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_id: str
    title: str
    author: str | None = None


def mantra_label(mantra_id: str, script: str) -> str:
    """ "Rigveda 1.1.1" from `rig/1/1/1`, in Devanagari for a Devanagari reply.

    An Atharvaveda paryaya of 0 is left out, so `atharva/1/16/0/3` reads "Atharvaveda 1.16.3",
    the form a reader types and session B's parser reads back to that ID.
    """
    veda, *parts = mantra_id.split("/")
    if veda == "atharva" and len(parts) == 4 and parts[2] == "0":
        parts = [parts[0], parts[1], parts[3]]
    names = _VEDA_NAMES.get(veda)
    name = names["Deva" if script == "Deva" else "Latn"] if names else veda
    return f"{name} {'.'.join(parts)}"


def work_label(work_id: str, works: Mapping[str, WorkNames]) -> str:
    """ "Title, Author" from the works table. The work ID stands in when the table lacks it."""
    names = works.get(work_id)
    if names is None:
        return work_id
    return f"{names.title}, {names.author}" if names.author else names.title


def reference_display(
    mantra_id: str, work_id: str, works: Mapping[str, WorkNames], script: str
) -> str:
    """ "Rigveda 1.1.1 · Title, Author": what the page shows for one reference."""
    return f"{mantra_label(mantra_id, script)} · {work_label(work_id, works)}"


def document_titles(passages: Sequence[Passage], works: Mapping[str, WorkNames]) -> dict[str, str]:
    """The title of each passage's document for the writer: its work, never its mantra
    number, so the model can name the commentator but has no reference to copy."""
    return {passage.passage_id: work_label(passage.work_id, works) for passage in passages}


class ReferenceList(BaseModel):
    """The references of an answer, numbered in the order of first use, and the number of
    the reference each cited passage belongs to, for the markers on the page."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    references: tuple[Reference, ...] = ()
    numbers: dict[str, int] = Field(default_factory=dict)  # passage_id -> number, from 1


def build_references(
    sentences: Sequence[Sentence],
    passages: Mapping[str, Passage],
    works: Mapping[str, WorkNames],
    *,
    script: str,
) -> ReferenceList:
    """One reference per mantra and work that the shown sentences cite."""
    references: list[Reference] = []
    index: dict[tuple[str, str], int] = {}
    numbers: dict[str, int] = {}
    for sentence in sentences:
        for citation in sentence.citations:
            passage = passages.get(citation.passage_id)
            if passage is None:
                continue  # not a selected passage: the source check drops such a sentence
            key = (passage.mantra_id, passage.work_id)
            if key not in index:
                index[key] = len(references)
                references.append(
                    Reference(
                        mantra_id=passage.mantra_id,
                        work_id=passage.work_id,
                        display=reference_display(
                            passage.mantra_id, passage.work_id, works, script
                        ),
                    )
                )
            numbers[citation.passage_id] = index[key] + 1
    return ReferenceList(references=tuple(references), numbers=numbers)


def mantra_references(mantra_ids: Sequence[str], *, script: str) -> list[Reference]:
    """References to mantras alone, for the list of related mantras."""
    unique = list(dict.fromkeys(mantra_ids))
    return [
        Reference(mantra_id=mantra_id, display=mantra_label(mantra_id, script))
        for mantra_id in unique
    ]
