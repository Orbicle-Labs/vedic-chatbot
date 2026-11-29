"""References, links and quotes, built by code from ids. A model never writes these."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from vedic.contracts import Point, Quote, Reference, Work
from vedic.core.ids import parse_mantra_id

from .read import CitedSentence, ReadSet
from .refs import find_references
from .write import DraftPoint

VEDA_NAMES = {
    "en": {"rig": "Rigveda", "sama": "Samaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"},
    "hi": {"rig": "ऋग्वेद", "sama": "सामवेद", "yajur": "यजुर्वेद", "atharva": "अथर्ववेद"},
}


def reference_for(
    mantra_id: str, *, language: str = "en", url_pattern: str | None = None
) -> Reference:
    """``Rigveda 1.1.1`` (or ``ऋग्वेद 1.1.1``), with a link when the society's URL pattern is set.

    The pattern may use ``{veda}``, ``{ref}`` (``1/1/1``) and ``{parts}`` (``1-1-1``).
    """
    veda, parts = parse_mantra_id(mantra_id)
    names = VEDA_NAMES["hi"] if language == "hi" else VEDA_NAMES["en"]
    numbers = ".".join(str(part) for part in parts)
    url = None
    if url_pattern:
        url = url_pattern.format(
            veda=veda,
            ref="/".join(str(part) for part in parts),
            parts="-".join(str(part) for part in parts),
        )
    return Reference(mantra_id=mantra_id, display=f"{names[veda]} {numbers}", url=url)


@dataclass(frozen=True, slots=True)
class CheckResult:
    ok: bool
    reason: str | None = None


def check_point(point: DraftPoint, read_set: ReadSet, exists: Callable[[str], bool]) -> CheckResult:
    """Checks made by code before a point may be shown."""
    if not point.ids:
        return CheckResult(False, "no sentence id")
    unknown = [i for i in point.ids if i not in read_set.by_label]
    if unknown:
        return CheckResult(False, f"ids not given to the writer: {', '.join(unknown)}")
    cited_mantras = {read_set.by_label[i].mantra_id for i in point.ids}
    for match in find_references(point.claim, exists):
        if match.mantra_ids and not set(match.mantra_ids) & cited_mantras:
            return CheckResult(False, f"names a mantra it does not cite: {match.text}")
    return CheckResult(True)


def build_point(
    point: DraftPoint,
    read_set: ReadSet,
    *,
    works: Mapping[str, Work],
    language: str,
    url_pattern: str | None,
) -> Point:
    """The point as shown: one quote per cited record, in the order first cited."""
    grouped: dict[str, list[CitedSentence]] = {}
    for label in point.ids:
        sentence = read_set.by_label[label]
        grouped.setdefault(sentence.record_id, []).append(sentence)
    quotes = []
    for sentences in grouped.values():
        first = sentences[0]
        ordered = sorted(sentences, key=lambda s: (s.field_no, s.position))
        work = works.get(first.work_id)
        quotes.append(
            Quote(
                record_id=first.record_id,
                work_id=first.work_id,
                commentator=work.title if work else first.work_id,
                lang=first.lang,
                text=_join(ordered),
                reference=reference_for(
                    first.mantra_id, language=language, url_pattern=url_pattern
                ),
            )
        )
    return Point(claim=point.claim, quotes=tuple(quotes))


def _join(sentences: list[CitedSentence]) -> str:
    """Stored sentences, with an ellipsis where cited sentences are not adjacent."""
    out = sentences[0].text
    for before, after in itertools.pairwise(sentences):
        adjacent = after.field_no == before.field_no and after.position == before.position + 1
        out += (" " if adjacent else " … ") + after.text
    return out


def cited_context(point: DraftPoint, read_set: ReadSet, neighbours: int) -> str:
    """The cited sentences with their neighbours, for the support check."""
    lines = []
    for label in point.ids:
        sentence = read_set.by_label[label]
        field = read_set.field_sentences.get((sentence.record_id, sentence.field_no), ())
        start = max(0, sentence.position - neighbours)
        before = " ".join(field[start : sentence.position])
        after = " ".join(field[sentence.position + 1 : sentence.position + 1 + neighbours])
        lines.append(
            f"[{label}] {sentence.text}"
            + (f"\n  (before: {before})" if before else "")
            + (f"\n  (after: {after})" if after else "")
        )
    return "\n".join(lines)
