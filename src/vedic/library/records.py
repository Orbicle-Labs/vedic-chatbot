"""Record text: the commentary of one row, cleaned and joined. Ported from record_sections and
build_records in legacy/c2/common/chunk.py.

A record is what we cite. Its text is its commentary cells in sheet order, each cleaned, joined
by a blank line. No column name and no header enter the text. Each section keeps its column,
its language and its position in the text, so a passage can say which columns it covers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from vedic.library.clean import clean_commentary_cell
from vedic.library.tables import Work

SECTION_SEPARATOR = "\n\n"


@dataclass(frozen=True)
class Section:
    column: str
    lang: str
    start: int  # position in the record text
    end: int


@dataclass(frozen=True)
class RecordText:
    text: str
    sections: tuple[Section, ...]


def join_sections(parts: list[tuple[str, str, str]]) -> RecordText:
    """Join (column, language, cleaned text) parts into one text, keeping each part's position."""
    sections: list[Section] = []
    position = 0
    for column, lang, text in parts:
        if sections:
            position += len(SECTION_SEPARATOR)
        sections.append(Section(column, lang, position, position + len(text)))
        position += len(text)
    return RecordText(SECTION_SEPARATOR.join(text for _, _, text in parts), tuple(sections))


def record_text(cells: Mapping[str, str], work: Work) -> RecordText | None:
    """The record text of one row of a work, or None when no commentary cell has text.

    Every commentary column must be in `cells`: a missing one stops the load.
    """
    parts: list[tuple[str, str, str]] = []
    for column in work.commentary:
        text = clean_commentary_cell(cells[column], work.cell_rules.get(column))
        if text:
            parts.append((column, work.language_of(column), text))
    return join_sections(parts) if parts else None
