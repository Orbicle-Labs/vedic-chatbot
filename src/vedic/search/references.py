"""References to mantras typed in a question, such as "Rigveda 10.129.1" or "ऋग्वेद मंडल १ सूक्त १".

A reference is read only where a Veda is named. Bare numbers, as in "मंत्र 1.1.1", are ignored,
so dates and amounts never become mantras.

What is understood:
- Veda names in English, Roman Hindi and Devanagari, with the usual abbreviations
  (RV, SV, YV or VS, AV), Devanagari short forms (ऋ०, साम॰) and endings (ऋग्वेदः).
- Numbers after the name, joined by `.`, `/`, `:`, `|` or the danda, in ASCII or Devanagari digits.
  A mandala or kanda may be a Roman numeral, as in "RV X.129.1".
- Numbers with labels in any order: "Mandala 1, Sukta 89, Mantra 1", "ऋग्वेद के मंडल ३ के सूक्त ६२
  का मंत्र १०", "mantra 4 of sukta 12 of mandala 2".
- Numbers before the name: "10.129.1 of the Rigveda".
- Lists and ranges after a reference: "1.1.1 and 1.1.2", "1.1.1-3", "१.१.१ से १.१.३".

Shapes follow `vedic.core.ids`: Rigveda mandala/sukta/mantra, Samaveda one number from 1 to 1,875,
Yajurveda adhyaya/mantra, Atharvaveda kanda/sukta/mantra or kanda/sukta/paryaya/mantra.
Fewer numbers name a hymn, a chapter or a kanda. Rigveda's ashtaka numbering and Samaveda's
archika numbering are not read.

The parser checks only the shape and the ranges. Whether the mantra exists is checked against
the mantra table, in `vedic.search.exact`.

`invalid_references` gives what `parse_references` drops: a Veda named with numbers that no
mantra can have, such as a Rigveda mandala past the ten (#353). Code can then say "not found"
instead of letting search answer about a mantra whose numbers merely look alike. Only numbers in
a row of two or more, or numbers with labels, count. A single bare number after a name, as in
"the Rigveda, 1500 BCE", may be a year, so it is not read as a reference either way.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, cast

from vedic.contracts.models import Frozen

Veda = Literal["rig", "sama", "yajur", "atharva"]

# The slots of a full reference, in order.
_SLOTS: dict[str, tuple[str, ...]] = {
    "rig": ("mandala", "sukta", "mantra"),
    "sama": ("mantra",),
    "yajur": ("adhyaya", "mantra"),
    "atharva": ("kanda", "sukta", "paryaya", "mantra"),
}
_FULL: dict[str, tuple[int, ...]] = {"rig": (3,), "sama": (1,), "yajur": (2,), "atharva": (3, 4)}
_FIRST_MAX: dict[str, int] = {"rig": 10, "sama": 1875, "yajur": 40, "atharva": 20}
_OTHER_MAX = 999
_RANGE_MAX = 30  # a longer range is read as its first mantra only
_LOOK_BACK = 80  # characters searched before a Veda name for "10.129.1 of the Rigveda"
_ROMAN_ONES = ("", "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix")
# Roman numerals from i to xx, for a mandala (1 to 10) or a kanda (1 to 20).
_ROMAN = {"x" * (value // 10) + _ROMAN_ONES[value % 10]: value for value in range(1, 21)}
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# A word character for the edges of names and labels: Python's \w plus Devanagari marks.
_W = r"[\wऀ-ॣ०-९ॱ-ॿ]"
_L = rf"(?<!{_W})"
_R = rf"(?!{_W})"
_WORD_CHAR = re.compile(_W)

_VEDA_NAMES: dict[str, tuple[str, ...]] = {
    "rig": (
        r"(?i:(?:r|ṛ|ri|ru)g[\s\-]?v[eē]d(?:a|ā|am|aṃ)?)",
        r"ऋग्वेद(?:ः|े|म्)?",
        r"ऋक्",
        r"ऋ[॰0.]",
        r"(?i:r\.?v\.?)",
    ),
    "sama": (
        r"(?i:s[aā]m[aā]?[\s\-]?v[eē]d(?:a|ā|am|aṃ)?)",  # IAST Sāmaveda too (exact-v0, #65)
        r"सामवेद(?:ः|े|म्)?",
        r"साम[॰0.]",
        r"(?i:s\.?v\.?)",
    ),
    "yajur": (
        r"(?i:yaj[uū](?:r|rv)?[\s\-]?v[eē]d(?:a|ā|am|aṃ)?)",
        r"(?i:v[aā]jasaney[iī](?:[\s\-]+sa[mṃ]hit[aā])?)",
        r"यजुर्वेद(?:ः|े|म्)?",
        r"यजु[॰0.]",
        r"(?i:y\.?v\.?)",
        r"V\.?S\.?",  # upper case only, so "vs" for "versus" is not read as a Veda
    ),
    "atharva": (
        r"(?i:atharv[aā]?[\s\-]?v[eē]d(?:a|ā|am|aṃ)?)",
        r"अथर्ववेद(?:ः|े|म्)?",
        r"अथर्व[॰0.]",
        r"(?i:a\.?v\.?(?:s|ś)?\.?)",
    ),
}
_NAME = re.compile(
    _L
    + "(?:"
    + "|".join(f"(?P<{veda}>{'|'.join(forms)})" for veda, forms in _VEDA_NAMES.items())
    + ")"
    + _R
)

_LABELS: dict[str, str] = {
    "mandala": r"(?i:ma[nṇ][dḍ]ala?s?)|मंडल|मण्डल",
    "kanda": r"(?i:k[aā][nṇ][dḍ][aā]?s?)|काण्ड|कांड|कान्ड",
    "adhyaya": r"(?i:adhy[aā]y[aā]?s?)|अध्यायः?",
    "sukta": r"(?i:s[uū]kt(?:a|am)?s?|hymns?)|सूक्त(?:म्)?",
    "paryaya": r"(?i:pary[aā]y[aā]?s?)|पर्यायः?",
    "mantra": (
        r"(?i:mantr(?:a|am)?s?|verses?|richa|ṛcā|k[aā][nṇ][dḍ]ik[aā])"
        r"|मंत्र|मन्त्र|ऋचा|कण्डिका|कंडिका"
    ),
    "book": r"(?i:books?)",
    "chapter": r"(?i:chapters?)",
}
_ANY_LABEL = "|".join(f"(?:{form})" for form in _LABELS.values())
_LABEL = "|".join(f"(?P<{kind}>{form})" for kind, form in _LABELS.items())
_MARKER = rf"(?:(?i:no\.|number|num\.|no|sankhya)(?!\w)|संख्या{_R})"
_NUMBER = r"(?:\d+|[ivxlcIVXLC]+)"
_SEP = r"\s*[./:।|]\s*"
_GROUP = rf"{_NUMBER}(?:{_SEP}\d+)*"

# Between a Veda name and its numbers.
_FILLER = re.compile(
    rf"(?:\s+|[,:;(\[\-–—]+|(?i:samhit[aā]|saṃhitā|of|the|in|ke|ka|ki|me|mein)(?!\w)"
    rf"|(?:संहिता|के|का|की|में){_R})*"
)
# Between labeled numbers: "मंडल ३ के सूक्त ६२ का मंत्र १०".
_GAP = re.compile(
    rf"(?:\s+|[,;]|(?i:and|of|the|in|aur|ke|ka|ki|me|mein)(?!\w)"
    rf"|(?:के|का|की|में|और|तथा|एवं){_R})*"
)
# Between numbers and a Veda name that follows them: "10.129.1 of the Rigveda".
_GAP_BEFORE = re.compile(rf"(?:\s+|[,(\[]|(?i:of|in|from|the)(?!\w)|(?:के|का|की|में|से){_R})*")
_LABELED_GROUP = re.compile(
    rf"(?:{_L}(?:{_ANY_LABEL}){_R}(?:\s*{_MARKER})?\s*[:#\-]?\s*)?"
    rf"(?P<g>{_NUMBER}(?:{_SEP}\d+)+){_R}"
)
_PAIR = re.compile(rf"{_L}(?:{_LABEL}){_R}(?:\s*{_MARKER})?\s*[:.#\-]?\s*(?P<num>{_NUMBER}){_R}")
_SINGLE = re.compile(rf"(?:{_MARKER}\s*)?(?P<g>\d+){_R}")
_RANGE = re.compile(rf"\s*(?:-|–|—|(?i:to|se|tak)(?!\w)|से{_R})\s*(?P<g>{_GROUP}){_R}")
_LIST = re.compile(rf"\s*(?:,|&|(?i:and|aur)(?!\w)|(?:और|तथा|एवं){_R})\s*(?P<g>{_GROUP}){_R}")


class ParsedReference(Frozen):
    """One reference found in a text.

    `start` and `end` give the span, in the NFC form of the text, of the whole expression the
    reference came from. A list or a range gives several references with the same span.
    """

    veda: Veda
    parts: tuple[int, ...]
    start: int
    end: int

    @property
    def full(self) -> bool:
        """True for one mantra. False for a hymn, a chapter or a kanda."""
        return len(self.parts) in _FULL[self.veda]

    @property
    def key(self) -> str:
        """`rig/1/1/1` for a mantra, `rig/10/129/*` for every mantra under a hymn."""
        base = "/".join([self.veda, *(str(part) for part in self.parts)])
        return base if self.full else f"{base}/*"


class InvalidReference(Frozen):
    """A Veda named with numbers no mantra can have (#353): a number past the Veda's range, a
    zero, or more numbers than the Veda has slots. `parts` are the numbers as typed, and `start`
    and `end` the span in the NFC text, as for `ParsedReference`. It has no key, because it names
    no mantra."""

    veda: Veda
    parts: tuple[int, ...]
    start: int
    end: int


@dataclass(frozen=True)
class _Numbers:
    parts: tuple[int, ...] | None  # None when the numbers cannot be a reference to this Veda
    end: int
    positional: bool  # numbers in a row, as opposed to numbers with labels
    single: bool = False  # one bare number, which may be a year or an amount


def veda_names(text: str) -> list[tuple[Veda, int, int]]:
    """Each Veda named in the text, with or without numbers after it, in the order typed: the
    Veda and the span of its name. The text is read as `parse_references` reads it: in NFC,
    with Devanagari digits as ASCII ones, so ऋ० is read as ऋ0. The spans hold for the NFC text."""
    scan = unicodedata.normalize("NFC", text).translate(_DIGITS)  # same length
    return [(cast(Veda, name.lastgroup), name.start(), name.end()) for name in _NAME.finditer(scan)]


def parse_references(text: str) -> list[ParsedReference]:
    """Return every reference in the text, in order, each once."""
    found, _ = _scan(text)
    seen: set[str] = set()
    unique = []
    for ref in found:
        if ref.key not in seen:
            seen.add(ref.key)
            unique.append(ref)
    return unique


def invalid_references(text: str) -> list[InvalidReference]:
    """Every Veda named with numbers no mantra can have, in order, each once (#353). These are
    the references `parse_references` drops. A text with none gives an empty list. Only the
    numbers next to a name are read: a later item of a list is not."""
    _, invalid = _scan(text)
    seen: set[tuple[str, tuple[int, ...]]] = set()
    unique = []
    for ref in invalid:
        if (ref.veda, ref.parts) not in seen:
            seen.add((ref.veda, ref.parts))
            unique.append(ref)
    return unique


def _scan(text: str) -> tuple[list[ParsedReference], list[InvalidReference]]:
    """One pass over the text: the valid references, and the named ones no mantra can have."""
    prepared = unicodedata.normalize("NFC", text)
    scan = prepared.translate(_DIGITS)  # same length, so spans stay valid
    found: list[ParsedReference] = []
    invalid: list[InvalidReference] = []
    consumed = 0
    for name in _NAME.finditer(scan):
        if name.start() < consumed:
            continue
        veda = cast(Veda, name.lastgroup)
        refs, end, bad = _after(scan, name.start(), name.end(), veda)
        if refs or end > name.end():
            consumed = end
        else:
            refs, bad = _before(scan, name.start(), name.end(), veda, consumed)
            consumed = name.end()
        found.extend(refs)
        if bad is not None:
            invalid.append(bad)
    return found, invalid


def _invalid(veda: Veda, numbers: _Numbers, start: int, end: int) -> InvalidReference | None:
    """Numbers that read as a reference to this Veda but that no mantra can have. A single bare
    number is left out: it may be a year or an amount, as `parse_references` already treats it."""
    if numbers.parts is None or numbers.single or _valid(veda, numbers.parts):
        return None
    return InvalidReference(veda=veda, parts=numbers.parts, start=start, end=end)


def _after(
    scan: str, start: int, pos: int, veda: Veda
) -> tuple[list[ParsedReference], int, InvalidReference | None]:
    """References in the numbers that follow a Veda name, where they end, and the numbers if
    no mantra can have them."""
    filler = _FILLER.match(scan, pos)
    numbers = _numbers(scan, filler.end() if filler else pos, veda)
    if numbers is None:
        return [], pos, None
    if numbers.parts is None or not _valid(veda, numbers.parts):
        return [], numbers.end, _invalid(veda, numbers, start, numbers.end)
    all_parts = [numbers.parts]
    end = numbers.end
    if numbers.positional:
        end = _more(scan, end, veda, all_parts)
    refs = [ParsedReference(veda=veda, parts=p, start=start, end=end) for p in all_parts]
    return refs, end, None


def _before(
    scan: str, start: int, end: int, veda: Veda, floor: int
) -> tuple[list[ParsedReference], InvalidReference | None]:
    """A reference in numbers just before a Veda name: "10.129.1 of the Rigveda"."""
    low = max(floor, start - _LOOK_BACK)
    for pos in range(low, start):
        is_word = _WORD_CHAR.match(scan[pos]) is not None
        after_word = pos > 0 and _WORD_CHAR.match(scan[pos - 1]) is not None
        if not is_word or after_word:
            continue
        numbers = _numbers(scan, pos, veda)
        if numbers is None or numbers.end > start:
            continue
        if _GAP_BEFORE.fullmatch(scan, numbers.end, start) is None:
            continue
        if numbers.parts is None or not _valid(veda, numbers.parts):
            return [], _invalid(veda, numbers, pos, end)
        return [ParsedReference(veda=veda, parts=numbers.parts, start=pos, end=end)], None
    return [], None


def _numbers(scan: str, pos: int, veda: Veda) -> _Numbers | None:
    """Read numbers at a position: a run like 10.129.1, labeled numbers, or one number."""
    group = _LABELED_GROUP.match(scan, pos)
    if group:
        return _Numbers(_positional(group.group("g"), veda), group.end(), positional=True)
    pairs: list[tuple[str, str]] = []
    end = pos
    while True:
        gap = _GAP.match(scan, end) if pairs else None
        pair = _PAIR.match(scan, gap.end() if gap else end)
        if pair is None:
            break
        kind = next(k for k in _LABELS if pair.group(k) is not None)
        pairs.append((kind, pair.group("num")))
        end = pair.end()
    if pairs:
        return _Numbers(_labeled(pairs, veda), end, positional=False)
    single = _SINGLE.match(scan, pos)
    if single:
        parts = _positional(single.group("g"), veda)
        return _Numbers(parts, single.end(), positional=True, single=True)
    return None


def _positional(group: str, veda: Veda) -> tuple[int, ...] | None:
    tokens = re.split(_SEP, group)
    parts = []
    for index, token in enumerate(tokens):
        if token.isdigit():
            parts.append(int(token))
        elif index == 0 and len(tokens) > 1 and veda in ("rig", "atharva"):
            value = _ROMAN.get(token.lower())
            if value is None:
                return None
            parts.append(value)
        else:
            return None
    return tuple(parts)


def _labeled(pairs: list[tuple[str, str]], veda: Veda) -> tuple[int, ...] | None:
    slots: dict[str, int] = {}
    for kind, token in pairs:
        slot = _slot(kind, veda)
        if slot is None or slot in slots:
            return None
        if token.isdigit():
            slots[slot] = int(token)
        elif slot in ("mandala", "kanda") and token.lower() in _ROMAN:
            slots[slot] = _ROMAN[token.lower()]
        else:
            return None
    if "paryaya" in slots and "mantra" not in slots:
        return None  # a paryaya without its mantra would read as a mantra number
    order = _SLOTS[veda]
    if veda == "atharva" and "paryaya" not in slots:
        order = ("kanda", "sukta", "mantra")
    parts = []
    for slot in order:
        if slot not in slots:
            break
        parts.append(slots[slot])
    if len(parts) != len(slots):
        return None  # a gap, such as a mantra with no sukta
    return tuple(parts)


def _slot(kind: str, veda: Veda) -> str | None:
    if kind == "book":
        return {"rig": "mandala", "atharva": "kanda"}.get(veda)
    if kind == "chapter":
        return "adhyaya" if veda == "yajur" else None
    return kind if kind in _SLOTS[veda] else None


def _valid(veda: Veda, parts: tuple[int, ...]) -> bool:
    if not 1 <= len(parts) <= len(_SLOTS[veda]):
        return False
    if not 1 <= parts[0] <= _FIRST_MAX[veda]:
        return False
    for index, part in enumerate(parts[1:], 1):
        # A four-part Atharvaveda reference may keep a paryaya of 0, as in vedic.core.ids.
        lowest = 0 if veda == "atharva" and len(parts) == 4 and index == 2 else 1
        if not lowest <= part <= _OTHER_MAX:
            return False
    return True


def _more(scan: str, pos: int, veda: Veda, all_parts: list[tuple[int, ...]]) -> int:
    """Read a range or a list after positional numbers. Add what is found and return the end."""
    first = all_parts[0]
    end = pos
    full = len(first) in _FULL[veda]
    span = _RANGE.match(scan, end)
    if span and full:
        stop = _range_stop(first, _positional(span.group("g"), veda))
        if stop is not None:
            all_parts.extend((*first[:-1], value) for value in range(first[-1] + 1, stop + 1))
            end = span.end()
    while (item := _LIST.match(scan, end)) is not None:
        parts = _positional(item.group("g"), veda)
        if parts is None or len(parts) != len(first) or not _valid(veda, parts):
            break
        all_parts.append(parts)
        end = item.end()
    return end


def _range_stop(first: tuple[int, ...], stop: tuple[int, ...] | None) -> int | None:
    if stop is None:
        return None
    if len(stop) == 1:
        last = stop[0]
    elif len(stop) == len(first) and stop[:-1] == first[:-1]:
        last = stop[-1]
    else:
        return None
    return last if first[-1] < last <= first[-1] + _RANGE_MAX else None
