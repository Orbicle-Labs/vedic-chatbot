"""`exact-v0` (task D2.9, decisions D-54 and D-55): the answers that code gives, with no model.

Each item is a question and the mantras code must reach. Six kinds:

    reference  a mantra or a hymn named by its numbers, in a common style. Right when the
               mantras the question reaches by reference are exactly the expected ones.
               Target: 99%.
    pasted     a mantra's text pasted: plain, accented, its pada text, or with a few Hindi
               words around it. Right when the first mantra found is it, or the same text
               elsewhere, or for a pada text a mantra with the same pada text. Target: 95%.
    deity, seer, metre
               a list of mantras by a name. Expected: every mantra whose stored field, split
               at its commas, holds exactly that name. A reader that returns more is not marked
               wrong for it: whether a variant spelling belongs is a question for a person.
               The Atharvaveda kandas 14 to 19 are left out: their name cells are shifted in
               the export (#62), and a reader's mantras from there count as extra.
    word       where a word occurs. Expected: every mantra whose pada text holds that exact form.

The reference items hold IDs and references only, so they are in Git:
`evals/sets/exact_v0_references.jsonl`. The other kinds hold library text and stay in
../vedic-local/evalsets/exact-v0. The items are drawn from the library by a hash of the
mantra ID, so building them twice gives the same set.

    uv run vedic eval exact-build --max-usd 0
    uv run vedic eval exact --max-usd 0

Both read session A's mantra table and session B's exact index, and call no model.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import VEDAS, parse_mantra_id

SET_NAME = "exact-v0"
REFERENCES_FILE = REPO_ROOT / "evals" / "sets" / "exact_v0_references.jsonl"
PASTED_FILE = "pasted.jsonl"
LISTS_FILE = "lists.jsonl"
KINDS = ("reference", "pasted", "deity", "seer", "metre", "word")
LIST_KINDS = ("deity", "seer", "metre", "word")
TARGETS: dict[str, float] = {"reference": 0.99, "pasted": 0.95}
REFERENCE_MANTRAS_PER_VEDA = 25
HYMNS_PER_VEDA = 10
PASTED_PER_VEDA = 50
NAMES_PER_FIELD = 20  # the 10 most frequent names, and 10 more by hash
WORDS = 60
MAX_HYMN = 120  # session B's exact index returns no hymn longer than this
WORD_MIN_LETTERS = 3
WORD_MAX_MANTRAS = 100
SHIFTED_KANDAS = (14, 19)  # Atharvaveda kandas with shifted name cells (#62)
SEED = "exact-v0"

Kind = Literal["reference", "pasted", "deity", "seer", "metre", "word"]


class ExactItem(BaseModel):
    """One question for the code paths, and the mantras it must reach, in Veda order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    iid: str
    kind: Kind
    style: str
    language: str
    text: str
    expected: tuple[str, ...]
    name: str = ""  # the name or word of a list item


class MantraFacts(BaseModel):
    """What the items need from one row of session A's mantra table."""

    model_config = ConfigDict(frozen=True)

    mantra_id: str
    text: str = ""
    text_accented: str = ""
    pada: str = ""
    deity: str | None = None
    seer: str | None = None
    metre: str | None = None


def local_dir() -> Path:
    return get_settings().local_dir / "evalsets" / SET_NAME


def mantra_order(mantra_id: str) -> tuple[int, tuple[int, ...]]:
    """Veda, then reference: the order of session B's exact index and of a list answer."""
    veda, parts = parse_mantra_id(mantra_id)
    return VEDAS.index(veda), parts


def _ranked(values: Iterable[str], salt: str) -> list[str]:
    """Values in a fixed order that looks random: by a hash of the seed, a salt and the value."""
    return sorted(values, key=lambda v: hashlib.sha256(f"{SEED}|{salt}|{v}".encode()).hexdigest())


# ---------------------------------------------------------------- references

ABBR = {"rig": "RV", "sama": "SV", "yajur": "YV", "atharva": "AV"}
NAME_EN = {"rig": "Rigveda", "sama": "Samaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"}
NAME_SPACED = {
    "rig": "Rig Veda",
    "sama": "Sama Veda",
    "yajur": "Yajur Veda",
    "atharva": "Atharva Veda",
}
NAME_IAST = {"rig": "Ṛgveda", "sama": "Sāmaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"}
NAME_ROMAN_HI = {"rig": "rigved", "sama": "samved", "yajur": "yajurved", "atharva": "atharvaved"}
NAME_HI = {"rig": "ऋग्वेद", "sama": "सामवेद", "yajur": "यजुर्वेद", "atharva": "अथर्ववेद"}
SHORT_HI = {"rig": "ऋ०", "sama": "साम०", "yajur": "यजु०", "atharva": "अथर्व०"}
# The labels of each number, per Veda; `atharva4` for an Atharvaveda mantra with a paryaya.
_LABELS_EN = {
    "rig": ("Mandala", "Sukta", "Mantra"),
    "sama": ("Mantra",),
    "yajur": ("Adhyaya", "Mantra"),
    "atharva": ("Kanda", "Sukta", "Mantra"),
    "atharva4": ("Kanda", "Sukta", "Paryaya", "Mantra"),
}
_LABELS_ROMAN = {
    "rig": ("mandal", "sukt", "mantra"),
    "sama": ("mantra",),
    "yajur": ("adhyay", "mantra"),
    "atharva": ("kand", "sukt", "mantra"),
    "atharva4": ("kand", "sukt", "paryay", "mantra"),
}
_LABELS_HI = {
    "rig": ("मंडल", "सूक्त", "मंत्र"),
    "sama": ("मंत्र",),
    "yajur": ("अध्याय", "मंत्र"),
    "atharva": ("काण्ड", "सूक्त", "मंत्र"),
    "atharva4": ("काण्ड", "सूक्त", "पर्याय", "मंत्र"),
}
_DEVANAGARI_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")


def typed_numbers(mantra_id: str) -> tuple[int, ...]:
    """The numbers a person types for a mantra: an Atharvaveda paryaya of 0 is left out."""
    veda, parts = parse_mantra_id(mantra_id)
    if veda == "atharva" and len(parts) == 4 and parts[2] == 0:
        return (parts[0], parts[1], parts[3])
    return parts


def _labels(table: Mapping[str, tuple[str, ...]], veda: str, count: int) -> tuple[str, ...]:
    if veda == "atharva" and count == 4:
        return table["atharva4"]
    return table[veda][:count]


def reference_styles(veda: str, numbers: Sequence[int]) -> dict[str, tuple[str, str]]:
    """Every style of one reference: style -> (language, question)."""
    dot = ".".join(str(n) for n in numbers)
    slash = "/".join(str(n) for n in numbers)
    deva = dot.translate(_DEVANAGARI_DIGITS)
    danda = "।".join(str(n) for n in numbers).translate(_DEVANAGARI_DIGITS)
    en = _labels(_LABELS_EN, veda, len(numbers))
    roman = _labels(_LABELS_ROMAN, veda, len(numbers))
    hi = _labels(_LABELS_HI, veda, len(numbers))
    labeled_en = ", ".join(f"{label} {n}" for label, n in zip(en, numbers, strict=True))
    labeled_roman = " ".join(f"{label} {n}" for label, n in zip(roman, numbers, strict=True))
    pairs_hi = [
        f"{label} {str(n).translate(_DEVANAGARI_DIGITS)}"
        for label, n in zip(hi, numbers, strict=True)
    ]
    with_ke = " के ".join(pairs_hi[:-1])
    ke_ka = f"{NAME_HI[veda]} के {with_ke} का {pairs_hi[-1]}" if with_ke else None
    styles = {
        "abbr": ("en", f"What does {ABBR[veda]} {dot} say?"),
        "abbr_points": ("en", f"What does {'.'.join(ABBR[veda])}. {dot} say?"),
        "name": ("en", f"What does {NAME_EN[veda]} {dot} say?"),
        "name_spaced": ("en", f"What does {NAME_SPACED[veda]} {dot} say?"),
        "name_slash": ("en", f"What does {NAME_EN[veda]} {slash} say?"),
        "iast": ("en", f"What does {NAME_IAST[veda]} {dot} say?"),
        "number_first": ("en", f"What does {dot} of the {NAME_EN[veda]} say?"),
        "labels_en": ("en", f"Explain {NAME_EN[veda]} {labeled_en}."),
        "roman_hindi": ("hi_roman", f"{NAME_ROMAN_HI[veda]} {labeled_roman} ka arth kya hai?"),
        "hindi_ascii": ("hi", f"{NAME_HI[veda]} {dot} का अर्थ क्या है?"),
        "hindi_digits": ("hi", f"{NAME_HI[veda]} {deva} का अर्थ क्या है?"),
        "hindi_danda": ("hi", f"{NAME_HI[veda]} {danda} का अर्थ क्या है?"),
        "hindi_short": ("hi", f"{SHORT_HI[veda]} {deva} का अर्थ क्या है?"),
        "hindi_labels": ("hi", f"{NAME_HI[veda]} {' '.join(pairs_hi)} का अर्थ क्या है?"),
    }
    if ke_ka:
        styles["hindi_ke_ka"] = ("hi", f"{ke_ka} क्या कहता है?")
    return styles


def hymn_key(mantra_id: str) -> str | None:
    """The hymn, chapter or sukta above a mantra, as an ID prefix. None for the Samaveda."""
    veda, parts = parse_mantra_id(mantra_id)
    if veda == "sama":
        return None
    keep = {"rig": 2, "yajur": 1, "atharva": 2}[veda]
    return "/".join([veda, *(str(p) for p in parts[:keep])])


def reference_items(mantra_ids: Sequence[str]) -> list[ExactItem]:
    """Mantras and hymns of every Veda, each in every style. `mantra_ids` is the whole table."""
    by_veda: dict[str, list[str]] = defaultdict(list)
    for mantra_id in mantra_ids:
        by_veda[parse_mantra_id(mantra_id)[0]].append(mantra_id)
    under: dict[str, list[str]] = defaultdict(list)
    for mantra_id in mantra_ids:
        key = hymn_key(mantra_id)
        if key is not None:
            under[key].append(mantra_id)
    items: list[ExactItem] = []
    for veda in VEDAS:
        chosen = _ranked(by_veda[veda], f"reference|{veda}")[:REFERENCE_MANTRAS_PER_VEDA]
        for mantra_id in sorted(chosen, key=mantra_order):
            for style, (language, text) in reference_styles(veda, typed_numbers(mantra_id)).items():
                items.append(_item("reference", style, language, text, (mantra_id,)))
        hymns = [k for k in _ranked(sorted(under), f"hymn|{veda}") if k.startswith(f"{veda}/")]
        hymns = [k for k in hymns if len(under[k]) <= MAX_HYMN][:HYMNS_PER_VEDA]
        for key in sorted(hymns, key=lambda k: mantra_order(under[k][0])):
            numbers = tuple(int(p) for p in key.split("/")[1:])
            expected = tuple(sorted(under[key], key=mantra_order))
            for style in ("abbr", "name", "hindi_digits"):
                language, text = reference_styles(veda, numbers)[style]
                items.append(_item("reference", f"hymn_{style}", language, text, expected))
    return _numbered(items, "r")


def _item(
    kind: Kind, style: str, language: str, text: str, expected: tuple[str, ...], name: str = ""
) -> ExactItem:
    return ExactItem(
        iid="", kind=kind, style=style, language=language, text=text, expected=expected, name=name
    )


def _numbered(items: Sequence[ExactItem], prefix: str) -> list[ExactItem]:
    return [i.model_copy(update={"iid": f"{prefix}{n:04d}"}) for n, i in enumerate(items, 1)]


# ---------------------------------------------------------------- pasted text and lists

_ASK_AROUND = "इस मंत्र का अर्थ बताइए"
_LIST_QUESTIONS = {
    "deity": "{name} देवता के मंत्र कौन से हैं?",
    "seer": "{name} ऋषि के मंत्र कौन से हैं?",
    "metre": "{name} छन्द के मंत्र कौन से हैं?",
    "word": "'{name}' शब्द किन मंत्रों में आता है?",
}
_SPLIT_NAMES = re.compile(r"\s*[,;|]\s*")
_NOT_WORD = re.compile(r"[\s।॥|.,;:!?()\[\]\"'0-9०-९]+")


def pasted_items(facts: Sequence[MantraFacts]) -> list[ExactItem]:
    """A pasted pada text expects every mantra with the same pada text: nothing in the paste
    can tell them apart. The other variants expect their own mantra, and the check accepts the
    same text elsewhere."""
    from vedic.library.mantras import mantra_key  # session A's key for same-text mantras

    by_veda: dict[str, list[MantraFacts]] = defaultdict(list)
    same_pada: dict[str, list[str]] = defaultdict(list)
    for fact in facts:
        if fact.text.strip():
            by_veda[parse_mantra_id(fact.mantra_id)[0]].append(fact)
        if key := mantra_key(fact.pada):
            same_pada[key].append(fact.mantra_id)
    items: list[ExactItem] = []
    for veda in VEDAS:
        rows = {f.mantra_id: f for f in by_veda[veda]}
        chosen = _ranked(rows, f"pasted|{veda}")[:PASTED_PER_VEDA]
        for mantra_id in sorted(chosen, key=mantra_order):
            fact = rows[mantra_id]
            variants = {
                "plain": fact.text,
                "accented": fact.text_accented,
                "pada": fact.pada,
                "with_question": f"{fact.text} {_ASK_AROUND}",
            }
            for style, text in variants.items():
                if not text.strip():
                    continue
                expected: tuple[str, ...] = (mantra_id,)
                if style == "pada":
                    twins = same_pada.get(mantra_key(text), [])
                    expected = (mantra_id, *sorted(set(twins) - {mantra_id}, key=mantra_order))
                items.append(_item("pasted", style, "sa", text.strip(), expected))
    return _numbered(items, "p")


def names_of(value: str | None) -> list[str]:
    """The names in a stored field: its comma-separated parts, NFC, trimmed."""
    if not value:
        return []
    clean = unicodedata.normalize("NFC", value)
    return [part for part in _SPLIT_NAMES.split(clean) if part.strip()]


def pada_words(pada: str) -> set[str]:
    """The exact word forms of a pada text: its whole tokens, without punctuation or digits."""
    clean = unicodedata.normalize("NFC", pada)
    return {w for w in _NOT_WORD.split(clean) if len(w) >= WORD_MIN_LETTERS}


def shifted_fields(mantra_id: str) -> bool:
    """True for the Atharvaveda kandas 14 to 19, whose seer, deity and metre cells are shifted
    in the export (#62, with the lead as #63). Their names stay out of the lists until then."""
    veda, parts = parse_mantra_id(mantra_id)
    return veda == "atharva" and SHIFTED_KANDAS[0] <= parts[0] <= SHIFTED_KANDAS[1]


def list_items(facts: Sequence[MantraFacts]) -> list[ExactItem]:
    """Lists by a stored name: each name is its own list, so a metre's variants are other
    lists until the lead decides otherwise."""
    items: list[ExactItem] = []
    for kind in ("deity", "seer", "metre"):
        index: dict[str, list[str]] = defaultdict(list)
        for fact in facts:
            if shifted_fields(fact.mantra_id):
                continue
            for name in dict.fromkeys(names_of(getattr(fact, kind))):
                index[name].append(fact.mantra_id)
        frequent = sorted(index, key=lambda n: (-len(index[n]), n))[: NAMES_PER_FIELD // 2]
        others = [n for n in _ranked(index, kind) if len(index[n]) >= 2 and n not in frequent]
        for name in [*frequent, *others[: NAMES_PER_FIELD - len(frequent)]]:
            expected = tuple(sorted(index[name], key=mantra_order))
            text = _LIST_QUESTIONS[kind].format(name=name)
            items.append(_item(kind, "stored_name", "hi", text, expected, name))
    words: dict[str, list[str]] = defaultdict(list)
    for fact in facts:
        for word in pada_words(fact.pada):
            words[word].append(fact.mantra_id)
    usable = [w for w in _ranked(words, "word") if 2 <= len(words[w]) <= WORD_MAX_MANTRAS]
    for word in usable[:WORDS]:
        expected = tuple(sorted(words[word], key=mantra_order))
        text = _LIST_QUESTIONS["word"].format(name=word)
        items.append(_item("word", "pada_form", "hi", text, expected, word))
    return _numbered(items, "l")


# ---------------------------------------------------------------- files


def write_items(items: Sequence[ExactItem], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(i.model_dump_json() + "\n" for i in items), encoding="utf-8")
    return len(items)


def load_items(path: Path) -> list[ExactItem]:
    with path.open(encoding="utf-8") as handle:
        return [ExactItem.model_validate_json(line) for line in handle if line.strip()]


def read_facts(engine: Any = None) -> list[MantraFacts]:
    """Every mantra of the full library, from session A's table, read only."""
    import sqlalchemy as sa

    from vedic.core.database import get_engine
    from vedic.db.lib_tables import mantras as m

    columns = (m.c.mantra_id, m.c.text, m.c.text_accented, m.c.pada, m.c.deity, m.c.seer, m.c.metre)
    with (engine or get_engine()).connect() as conn:
        rows = conn.execute(sa.select(*columns)).all()
    return [MantraFacts(**row._asdict()) for row in rows]


def build(facts: Sequence[MantraFacts], folder: Path | None = None) -> dict[str, int]:
    """Write the three files. Returns the item count of each."""
    target = folder or local_dir()
    ids = sorted((f.mantra_id for f in facts), key=mantra_order)
    return {
        "reference": write_items(reference_items(ids), REFERENCES_FILE),
        "pasted": write_items(pasted_items(facts), target / PASTED_FILE),
        "lists": write_items(list_items(facts), target / LISTS_FILE),
    }


# ---------------------------------------------------------------- the run

# (kind, name) -> the mantra IDs code answers with, in order. Session A's read functions.
ListReader = Callable[[str, str], Sequence[str]]


class Result(BaseModel):
    """One item's result. IDs and counts only: the report may be shared."""

    model_config = ConfigDict(frozen=True)

    iid: str
    kind: str
    style: str
    right: bool | None  # None: the code path for this kind is not built yet
    got: int = 0
    missing: int = 0
    extra: int = 0
    first: str | None = None


def check_reference(item: ExactItem, index: Any) -> Result:
    """`index` is session B's `MantraTextIndex`. The mantras reached by reference only."""
    reached = [m.mantra_id for m in index.lookup([item.text]) if m.tier == "reference"]
    wanted = set(item.expected)
    return Result(
        iid=item.iid,
        kind=item.kind,
        style=item.style,
        right=set(reached) == wanted,
        got=len(reached),
        missing=len(wanted - set(reached)),
        extra=len(set(reached) - wanted),
    )


def check_pasted(item: ExactItem, index: Any) -> Result:
    """Right when the first mantra found is an expected one (the mantra itself, or for a pada
    text one with the same pada text), or has the same text as the mantra."""
    matches = index.lookup([item.text])
    first = matches[0].mantra_id if matches else None
    wanted = item.expected[0]
    right = first is not None and (first in item.expected or index.same_text(first, wanted))
    return Result(
        iid=item.iid, kind=item.kind, style=item.style, right=right, got=len(matches), first=first
    )


def check_list(item: ExactItem, reader: ListReader | None) -> Result:
    if reader is None:
        return Result(iid=item.iid, kind=item.kind, style=item.style, right=None)
    got = list(reader(item.kind, item.name))
    wanted = set(item.expected)
    missing = len(wanted - set(got))
    in_order = [m for m in got if m in wanted] == list(item.expected)
    return Result(
        iid=item.iid,
        kind=item.kind,
        style=item.style,
        right=missing == 0 and in_order,
        got=len(got),
        missing=missing,
        extra=len(set(got) - wanted),
    )


def run_items(
    items: Sequence[ExactItem], index: Any, reader: ListReader | None = None
) -> list[Result]:
    results: list[Result] = []
    for item in items:
        if item.kind == "reference":
            results.append(check_reference(item, index))
        elif item.kind == "pasted":
            results.append(check_pasted(item, index))
        else:
            results.append(check_list(item, reader))
    return results


def report(results: Sequence[Result]) -> dict[str, Any]:
    """Each kind's share right against its target, and each style's, with the failed IDs."""
    kinds: dict[str, Any] = {}
    for kind in KINDS:
        mine = [r for r in results if r.kind == kind]
        if not mine:
            continue
        marked = [r for r in mine if r.right is not None]
        share = round(sum(bool(r.right) for r in marked) / len(marked), 4) if marked else None
        target = TARGETS.get(kind)
        styles: dict[str, Any] = {}
        for style in sorted({r.style for r in marked}):
            part = [r for r in marked if r.style == style]
            styles[style] = {
                "n": len(part),
                "share": round(sum(bool(r.right) for r in part) / len(part), 4),
            }
        kinds[kind] = {
            "n": len(mine),
            "checked": len(marked),
            "share": share,
            "target": target,
            "met": None if share is None or target is None else share >= target,
            "styles": styles,
            "failed": [r.iid for r in marked if not r.right],
        }
    return kinds


def write_report(body: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
