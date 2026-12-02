"""`exact-v0` (task D2.9, decisions D-54 and D-55): the answers that code gives, with no model.

Each item is a question and the mantras code must reach. Six kinds:

    reference  a mantra or a hymn named by its numbers, in a common style. Right when the
               mantras the question reaches by reference are exactly the expected ones.
               Target: 99%.
    pasted     a mantra's text pasted: plain, accented, its pada text, or with a few Hindi
               words around it. Right when the first mantra found is it, or the same text
               elsewhere, or for a pada text a mantra with the same pada text. Target: 95%.
    deity, seer, metre
               a list of mantras by a name, asked in Hindi, English and Roman Hindi. Expected:
               every mantra whose stored field, split at its commas, holds exactly that name.
               For a metre (D-58), a main metre expects its whole family, every stored name
               that holds it, and a variant expects itself only. The Atharvaveda kandas 14 to
               19 are left out (D-59): their name cells are shifted in the export (#62), and a
               list that holds one of their mantras is wrong.
    word       where a word occurs. Expected: every mantra whose pada text holds that exact form.

A list item goes through session C's list route (`ListReader`), so the question's wording is
tested as well as session A's reader. A list is right only when it is whole (4.2): no expected
mantra missing, none unexpected (another spelling of a name too, until the lead rules that one
belongs), none listed twice, none of a Veda the item does not ask for, in Veda and reference
order. With the route's count and pages (`ListAnswer`), the count the reply states and the
first page shown are checked too. Each wrong list names its causes.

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
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vedic.core.config import REPO_ROOT, get_settings
from vedic.core.ids import VEDAS, parse_mantra_id
from vedic.library.lists import metre_families as metre_key_families
from vedic.library.lists import metre_fold, name_key, pada_forms, split_names, word_key
from vedic.library.shifted import DetailCells, shifted_mantras

SET_NAME = "exact-v0"
REFERENCES_FILE = REPO_ROOT / "evals" / "sets" / "exact_v0_references.jsonl"
PASTED_FILE = "pasted.jsonl"
LISTS_FILE = "lists.jsonl"
KINDS = ("reference", "pasted", "deity", "seer", "metre", "word")
LIST_KINDS = ("deity", "seer", "metre", "word")
TARGETS: dict[str, float] = {"reference": 0.99, "pasted": 0.95}
# Styles run and reported, but not counted against their kind's target, with the reason.
OUTSIDE_TARGET: dict[str, dict[str, str]] = {
    "pasted": {
        "accented": (
            "the export spells the Yajurveda's accented column differently from its plain "
            "one (session A on #65); counted when session B decides how to match it"
        ),
    },
}
REFERENCE_MANTRAS_PER_VEDA = 25
HYMNS_PER_VEDA = 10
PASTED_PER_VEDA = 50
NAMES_PER_FIELD = 20  # the 10 most frequent names, and 10 more by hash
WORDS = 60
MAX_HYMN = 120  # session B's exact index returns no hymn longer than this
WORD_MIN_LETTERS = 3
WORD_MAX_MANTRAS = 100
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
    vedas: tuple[str, ...] = ()  # the Vedas a list item's question names (4.1); () is all four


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
# (kind, language) -> the question. {name}: as stored; {roman} and {Roman}: in Roman letters.
_LIST_QUESTIONS = {
    ("deity", "hi"): "{name} देवता के मंत्र कौन से हैं?",
    ("deity", "en"): "Which mantras have {Roman} as their deity?",
    ("deity", "hi_roman"): "{roman} devta ke mantra kaun se hain?",
    ("seer", "hi"): "{name} ऋषि के मंत्र कौन से हैं?",
    ("seer", "en"): "Which mantras have {Roman} as their seer?",
    ("seer", "hi_roman"): "{roman} rishi ke mantra kaun se hain?",
    ("metre", "hi"): "{name} छन्द के मंत्र कौन से हैं?",
    ("metre", "en"): "Which mantras are in the {Roman} metre?",
    ("metre", "hi_roman"): "{roman} chhand ke mantra kaun se hain?",
    ("word", "hi"): "'{name}' शब्द किन मंत्रों में आता है?",
    # A word in a Roman-letter question: see `word_in_roman`.
    ("word", "en"): "Which mantras contain the word {word}?",
    ("word", "hi_roman"): "{word} shabd kin mantron mein aata hai?",
}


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
    """The names in a stored field as session A's lists read them (`split_names`): split at
    commas and semicolons, NFC, a joined word for "deity" cut."""
    return split_names(unicodedata.normalize("NFC", value)) if value else []


def pada_words(pada: str) -> set[str]:
    """The word keys of a pada text as session A's word lists match them: each stored pada
    form (`pada_forms`) by its key (`word_key`, no accents, no avagraha), at least
    WORD_MIN_LETTERS long. A question asks for the key, so the expected list is every mantra
    with a form of that key."""
    keys = (word_key(form) for form in pada_forms(unicodedata.normalize("NFC", pada)))
    return {key for key in keys if len(key) >= WORD_MIN_LETTERS}


def shifted_ids(facts: Sequence[MantraFacts]) -> set[str]:
    """D-59: the mantras whose seer, deity and metre cells are shifted, by session A's rule
    over the whole library (`shifted_mantras`, the 663 of #62). Their names stay out of the
    lists, and a list that holds one is wrong."""
    cells = [DetailCells(f.mantra_id, f.seer, f.deity, f.metre) for f in facts]
    return set(shifted_mantras(cells))


def iast_name(name: str) -> str:
    """A stored Devanagari word in IAST with its marks, such as "agnīm"."""
    from indic_transliteration import sanscript  # type: ignore[import-untyped]  # no types

    iast = str(sanscript.transliterate(name, sanscript.DEVANAGARI, sanscript.IAST))
    return unicodedata.normalize("NFC", iast)


def word_in_roman(name: str) -> str:
    """How a person who asks for an exact word writes it in a Roman-letter question (C on #78):
    in IAST with its marks, or, when its IAST has no mark and so reads as plain English, the
    Devanagari word in quotes. A word in plain Roman letters is no exact form."""
    iast = iast_name(name)
    return iast if any(ord(char) > 127 for char in iast) else f"'{name}'"


def roman_name(name: str) -> str:
    """A stored Devanagari name as people type it in Roman letters: IAST without its marks,
    such as "vasistha" for वसिष्ठ."""
    from indic_transliteration import sanscript  # untyped: the ignore sits on the first import

    iast = str(sanscript.transliterate(name, sanscript.DEVANAGARI, sanscript.IAST))
    return "".join(c for c in unicodedata.normalize("NFD", iast) if not unicodedata.combining(c))


def _questions(kind: str, name: str) -> list[tuple[str, str]]:
    """The question for a list in each language: (language, text). A word is asked for in its
    Devanagari form, which is how session A matches words."""
    roman = roman_name(name)
    word = word_in_roman(name) if kind == "word" else ""
    return [
        (
            language,
            template.format(name=name, roman=roman, Roman=roman[:1].upper() + roman[1:], word=word),
        )
        for (k, language), template in _LIST_QUESTIONS.items()
        if k == kind
    ]


def name_index(
    facts: Sequence[MantraFacts], kind: str, shifted: Container[str] = frozenset()
) -> dict[str, list[str]]:
    """Each stored name of a field -> its mantras, in the order of `facts`. The shifted
    mantras are left out (D-59)."""
    index: dict[str, list[str]] = defaultdict(list)
    for fact in facts:
        if fact.mantra_id in shifted:
            continue
        for name in dict.fromkeys(names_of(getattr(fact, kind))):
            index[name].append(fact.mantra_id)
    return index


def metre_key(name: str) -> str:
    """A metre name as session A's lists match it: its loose key, sandhi spellings folded."""
    return metre_fold(name_key(name))


def metre_keys(names: Iterable[str]) -> dict[str, list[str]]:
    """Each key -> its stored spellings. Two spellings of one key are one name to A's lists,
    such as an anusvara and the nasal consonant."""
    keyed: dict[str, list[str]] = defaultdict(list)
    for name in sorted(set(names)):
        keyed[metre_key(name)].append(name)
    return keyed


def metre_families(names: Iterable[str]) -> dict[str, list[str]]:
    """D-58 as session A's lists apply it (`metre_families` over `metre_key`, A's bf7f82b):
    each main metre, by its first stored spelling -> every stored name of its family, its own
    spellings first. A name that sandhi joined to the word before still holds the main."""
    keyed = metre_keys(names)
    return {
        keyed[main][0]: [*keyed[main], *(n for key in members for n in keyed[key])]
        for main, members in metre_key_families(keyed).items()
    }


def _ids(index: Mapping[str, Sequence[str]], names: Iterable[str]) -> tuple[str, ...]:
    found = {m for name in names for m in index[name]}
    return tuple(sorted(found, key=mantra_order))


def list_items(facts: Sequence[MantraFacts]) -> list[ExactItem]:
    """Lists by a stored name, each asked in Hindi, English and Roman Hindi. Deity and seer
    names are exact. A metre (D-58): a main metre's question expects its whole family, and a
    variant's question expects that variant only."""
    items: list[ExactItem] = []
    shifted = shifted_ids(facts)

    def add(kind: Kind, style: str, name: str, expected: tuple[str, ...]) -> None:
        for language, text in _questions(kind, name):
            items.append(_item(kind, style, language, text, expected, name))

    for kind in ("deity", "seer"):
        index = name_index(facts, kind, shifted)
        frequent = sorted(index, key=lambda n: (-len(index[n]), n))[: NAMES_PER_FIELD // 2]
        others = [n for n in _ranked(index, kind) if len(index[n]) >= 2 and n not in frequent]
        for name in [*frequent, *others[: NAMES_PER_FIELD - len(frequent)]]:
            add(kind, "stored_name", name, _ids(index, [name]))

    index = name_index(facts, "metre", shifted)
    keyed = metre_keys(index)
    families = metre_key_families(keyed)  # main key -> the keys that hold it

    def metre_ids(keys: Iterable[str]) -> tuple[str, ...]:
        return _ids(index, [name for key in keys for name in keyed[key]])

    half = NAMES_PER_FIELD // 2
    by_size = sorted(families, key=lambda m: (-len(metre_ids([m, *families[m]])), m))
    grown = [m for m in _ranked(families, "family") if families[m]]
    mains = list(dict.fromkeys([*by_size[: half // 2], *grown]))[:half]
    for main in mains:
        add("metre", "main_family", keyed[main][0], metre_ids([main, *families[main]]))
    variants = {key for members in families.values() for key in members}
    chosen = [k for k in _ranked(variants, "variant") if len(metre_ids([k])) >= 2][:half]
    for key in chosen:
        add("metre", "variant", keyed[key][0], metre_ids([key]))

    words: dict[str, list[str]] = defaultdict(list)
    for fact in facts:
        for word in pada_words(fact.pada):
            words[word].append(fact.mantra_id)
    usable = [w for w in _ranked(words, "word") if 2 <= len(words[w]) <= WORD_MAX_MANTRAS]
    for word in usable[:WORDS]:
        add("word", "pada_form", word, tuple(sorted(words[word], key=mantra_order)))
    return _numbered(items, "l")


# ---------------------------------------------------------------- files


def write_items(items: Sequence[ExactItem], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    # "\n" on every system: the reference items are in Git, and Windows would write "\r\n" (#86)
    text = "".join(i.model_dump_json() + "\n" for i in items)
    path.write_text(text, encoding="utf-8", newline="\n")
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


class ListAnswer(BaseModel):
    """What the list route shows for an item (4.2): every mantra in the order shown, the count
    the reply states, and each row's first page, row by row (D-58)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ids: tuple[str, ...]
    total: int
    pages: tuple[tuple[str, ...], ...]
    first_page: int  # how many mantras the route shows on a full first page


# A list item -> the mantra IDs the list route answers with, in the order shown, or with the
# count and the pages as a `ListAnswer`, or None when the question does not reach the list
# route. `list_reader` makes one from session C's list route.
ListReader = Callable[[ExactItem], Sequence[str] | ListAnswer | None]

# Why a list is wrong, in the order a result names them.
LIST_CAUSES = (
    "not_a_list",  # the question did not reach the list route
    "missing",  # an expected mantra is not listed
    "extra",  # a mantra is listed that is not expected
    "duplicate",  # a mantra is listed twice
    "wrong_veda",  # a mantra of a Veda the question does not ask for
    "order",  # not in Veda and reference order
    "left_in",  # a mantra left out by D-59 and D-66
    "total",  # the count the reply states is not the expected count
    "page",  # a first page is not the head of its row, in order
)
# The lead's decision of 2 Dec 2026 on #265, "count only": until session A's proposal (one row
# for each stored form) is decided, an extra mantra in a deity or seer list is counted and
# named, but does not mark the list wrong. Its count and first page are then judged with the
# extras taken in. Every other cause fails a list as before; a metre or word list's extras too.
EXTRAS_COUNT_ONLY = frozenset({"deity", "seer"})
EXTRAS_NOTE = (
    "extras in a deity or seer list are counted and named but do not fail it until #265 is "
    "decided (the lead's decision of 2 Dec 2026)"
)


class Result(BaseModel):
    """One item's result. IDs and counts only: the report may be shared."""

    model_config = ConfigDict(frozen=True)

    iid: str
    kind: str
    style: str
    language: str = ""
    right: bool | None  # None: the code path for this kind is not built yet
    got: int = 0
    missing: int = 0
    extra: int = 0
    duplicate: int = 0  # listed more than once
    wrong_veda: int = 0  # listed from a Veda the item does not ask for
    left_in: int = 0  # mantras of the shifted kandas in a deity, seer or metre list (D-59)
    total_right: bool | None = None  # None: the reader gave no count
    page_right: bool | None = None  # None: the reader gave no pages
    causes: tuple[str, ...] = ()  # why a list is wrong, from LIST_CAUSES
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


def check_list(
    item: ExactItem, reader: ListReader | None, left_out: Container[str] | None = None
) -> Result:
    """Right when the list is whole (4.2): every expected mantra and no other, each once, none
    of a Veda the item does not ask for, in Veda and reference order, and no mantra of the
    shifted kandas in a deity, seer or metre list. A metre family comes row by row, so only
    its members are checked, not their order across rows. With a `ListAnswer`, the count the
    reply states and each row's first page are checked too. A question that does not reach
    the list route is wrong."""
    if reader is None:
        return Result(iid=item.iid, kind=item.kind, style=item.style, right=None)
    answered = reader(item)
    if answered is None:
        return Result(
            iid=item.iid, kind=item.kind, style=item.style, right=False, causes=("not_a_list",)
        )
    shown: ListAnswer | None = None
    if isinstance(answered, ListAnswer):
        shown = answered
        got = list(answered.ids)
    else:
        got = list(answered)
    unique = list(dict.fromkeys(got))
    wanted = set(item.expected)
    missing = len(wanted - set(unique))
    extra = len(set(unique) - wanted)
    duplicate = len(got) - len(unique)
    asked = set(item.vedas)
    wrong_veda = sum(parse_mantra_id(m)[0] not in asked for m in unique) if asked else 0
    family = item.style == "main_family"
    listed = set(unique)  # the order of the expected mantras that are listed; missing is apart
    ordered = family or [m for m in unique if m in wanted] == [
        m for m in item.expected if m in listed
    ]
    # D-59: with session A's set of the left-out mantras, a deity, seer or metre list that
    # holds one is wrong. Without the set nothing is counted.
    named = item.kind != "word" and left_out is not None
    left_in = sum(m in left_out for m in unique) if named and left_out is not None else 0
    # #265: in a deity or seer list the extras are taken in for the count and the first page,
    # so a list that differs only by its extras fails through neither.
    count_only = item.kind in EXTRAS_COUNT_ONLY
    known = wanted | (listed - wanted) if count_only else wanted
    total_right = shown.total == len(known) if shown is not None else None
    page_right = _pages_right(item, shown, family, known) if shown is not None else None
    failed = {
        "missing": missing > 0,
        "extra": extra > 0,
        "duplicate": duplicate > 0,
        "wrong_veda": wrong_veda > 0,
        "order": not ordered,
        "left_in": named and left_in > 0,
        "total": total_right is False,
        "page": page_right is False,
    }
    causes = tuple(cause for cause in LIST_CAUSES if failed.get(cause))
    failing = [cause for cause in causes if not (count_only and cause == "extra")]
    return Result(
        iid=item.iid,
        kind=item.kind,
        style=item.style,
        right=not failing,
        got=len(got),
        missing=missing,
        extra=extra,
        duplicate=duplicate,
        wrong_veda=wrong_veda,
        left_in=left_in,
        total_right=total_right,
        page_right=page_right,
        causes=causes,
    )


def _pages_right(item: ExactItem, shown: ListAnswer, family: bool, known: set[str]) -> bool:
    """Every row's page holds known mantras only (the expected ones, and for #265 a deity or
    seer list's extras), once each, in Veda and reference order. For one name, the page is the
    head of the known list in that order: its first `first_page` mantras, or all of them when
    there are fewer. A family's rows are not known here, only its members, so each of its
    pages is checked for order and membership."""
    for page in shown.pages:
        if not set(page) <= known or list(page) != sorted(set(page), key=mantra_order):
            return False
    if family:
        return True
    head = sorted(known, key=mantra_order)[: shown.first_page]
    return len(shown.pages) == 1 and list(shown.pages[0]) == head


def list_reader(find: Callable[[str], Any]) -> ListReader:
    """Session C's list route (`find_list`, as the service wires it) as exact-v0's reader: the
    mantras in the order shown, the count the reply states, and each row's first page as the
    page shows it."""
    from vedic.answer.lists import FIRST_ROW_SHOWN, shown_list

    def read(item: ExactItem) -> ListAnswer | None:
        listing = find(item.text)
        if listing is None:
            return None
        shown = shown_list(listing, script="Latn")
        return ListAnswer(
            ids=tuple(listing.ids()),
            total=shown.total,
            pages=tuple(tuple(r.mantra_id for r in row.references) for row in shown.rows),
            first_page=FIRST_ROW_SHOWN,
        )

    return read


def run_items(
    items: Sequence[ExactItem],
    index: Any,
    reader: ListReader | None = None,
    left_out: Container[str] | None = None,
) -> list[Result]:
    results: list[Result] = []
    for item in items:
        if item.kind == "reference":
            result = check_reference(item, index)
        elif item.kind == "pasted":
            result = check_pasted(item, index)
        else:
            result = check_list(item, reader, left_out)
        results.append(result.model_copy(update={"language": item.language}))
    return results


def report(results: Sequence[Result]) -> dict[str, Any]:
    """Each kind's share right against its target, and each style's, with the failed IDs."""
    kinds: dict[str, Any] = {}
    for kind in KINDS:
        mine = [r for r in results if r.kind == kind]
        if not mine:
            continue
        marked = [r for r in mine if r.right is not None]
        outside = OUTSIDE_TARGET.get(kind, {})
        counted = [r for r in marked if r.style not in outside]
        share = round(sum(bool(r.right) for r in counted) / len(counted), 4) if counted else None
        target = TARGETS.get(kind)
        kinds[kind] = {
            "n": len(mine),
            "checked": len(marked),
            "share": share,  # without the styles outside the target
            "share_all": round(sum(bool(r.right) for r in marked) / len(marked), 4)
            if marked
            else None,
            "outside_target": dict(outside),
            "target": target,
            "met": None if share is None or target is None else share >= target,
            "styles": _split(marked, "style"),
            "languages": _split(marked, "language"),
            "failed": [r.iid for r in marked if not r.right],
        }
        if kind in LIST_KINDS:  # 4.2: how many lists carry each cause
            counted_causes = Counter(cause for r in marked for cause in r.causes)
            kinds[kind]["causes"] = {c: counted_causes[c] for c in LIST_CAUSES if counted_causes[c]}
            kinds[kind]["with_extras"] = [r.iid for r in marked if "extra" in r.causes]
            kinds[kind]["extras_fail"] = kind not in EXTRAS_COUNT_ONLY
            if kind in EXTRAS_COUNT_ONLY:
                kinds[kind]["extras_note"] = EXTRAS_NOTE
    return kinds


def _split(results: Sequence[Result], field: str) -> dict[str, Any]:
    """The share right for each value of a field, such as each style or each language."""
    split: dict[str, Any] = {}
    for value in sorted({getattr(r, field) for r in results}):
        part = [r for r in results if getattr(r, field) == value]
        split[value] = {
            "n": len(part),
            "share": round(sum(bool(r.right) for r in part) / len(part), 4),
        }
    return split


def write_report(body: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
