"""Lists by code (D-54): the mantras of a deity, a seer or a metre, and the mantras where a
word occurs in its pada form. These are the rules, with no database. `vedic.db.lib_read`
builds a `ListIndex` from `lib.mantras` and asks it.

A name is found in a question by a loose key, so that plain Roman, IAST and Devanagari find
the same stored name. The key takes Devanagari to IAST, drops case, diacritics and everything
that is not a letter, folds common Roman spellings and cuts the case ending. It is for matching
only and is never shown.

The key only finds the name. A deity's or a seer's list comes back as one row per stored form
of that key, each with only its own mantras (D-71 point 11, #265): the form the question named
first, then the most mantras first. A form is a stored name as `exact_form` reads it, so a
final visarga, a colon typed for it and an anusvara before a consonant make no other form. A
seer's full name found by its first word is a row of its own, never counted under another
name. A metre keeps one row per key, its sandhi spellings together (#118), and its family
(D-58).

A loose key can also hit an ordinary word of the question: a Hindi word that differs from a
rare name only in its ending has the same key. Three rules keep that out. A key shorter than
`MIN_LOOSE_KEY` letters matches only its exact Devanagari form. A run of words that holds one
of the question words in `QUESTION_WORDS` is a name only when it is a stored name of several
words, typed exactly. And a name typed in its exact Devanagari form ranks before any loose
match.

The cells are split at commas and semicolons, also inside brackets, as session D's
`exact-v0` expects (#65). A bracket left without its partner is dropped from the name.

A word is matched exactly: the pada form as stored, without accents, the avagraha mark and
joiners.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from indic_transliteration import sanscript  # type: ignore[import-untyped]  # ships no types

from vedic.library.mantras import is_vedic_accent

ListKind = Literal["deity", "seer", "metre", "word"]
NAME_KINDS: tuple[ListKind, ...] = ("deity", "seer", "metre")
LIST_KINDS: tuple[ListKind, ...] = (*NAME_KINDS, "word")

MIN_LOOSE_KEY = 3
MAX_RUN = 12  # the most words a stored name has is 9

_CELL_SPLIT = re.compile(r"[,;]")
_NOT_NAME = re.compile(r"[0-9०-९।॥|]+")  # numbers and dandas left in a few cells
_DEVATA = re.compile(r"(?:र्|\s)देवताः?$")  # "... the deity": the word, not the name
_COLON = re.compile(r"(?<=[ऀ-ॿ]):")  # a colon typed for the visarga
_FOLDS = (
    ("chh", "c"),
    ("ch", "c"),
    ("sh", "s"),
    ("w", "v"),
    ("ri", "r"),
    ("aa", "a"),
    ("ee", "i"),
    ("ii", "i"),
    ("oo", "u"),
    ("uu", "u"),
)
_M_BEFORE_CONSONANT = re.compile(r"m(?=[^aeiou])")
_ENDING = re.compile(r"[aeiou]*h?$")  # the case ending: final vowels and a visarga
_PLURAL_ENDING = re.compile(r"[aeiou]*s?h?$")  # also an English plural s: "Maruts"
_ROMAN_VISARGA = re.compile(r"(?<=[aeiou])h\b")
_ROMAN_INNER_VISARGA = re.compile(r"(?<=[aeiou])h(?=[b-df-gj-np-tv-z])")  # vowel, h, consonant
_ROMAN_DEVATA = re.compile(r"(?<=[a-z]{2})r?devata?$")  # as clean_name does for Devanagari
_RUN_GAP = re.compile(r"[\s\-\u2010\u2013()\[\]]*")  # what may stand between a name's words
_HYPHEN = re.compile(r"[\-\u2010]")
_PADA_SPLIT = re.compile(r"[।॥|.]+|[0-9०-९]+")
_AVAGRAHA = "ऽ"
_JOINERS = "\u200c\u200d"  # ZWNJ, ZWJ
_VIRAMA = "्"
_ANUSVARA = "ं"
_VISARGA = "ः"
_IAST_VISARGA = "ḥ"  # ḥ, decomposed
# The nasal of each class of consonants, for an anusvara written before one, as Hindi does.
_CLASS_NASAL = {
    **dict.fromkeys("कखगघङ", "ङ"),
    **dict.fromkeys("चछजझञ", "ञ"),
    **dict.fromkeys("टठडढण", "ण"),
    **dict.fromkeys("तथदधन", "न"),
    **dict.fromkeys("पफबभम", "म"),
}

# Words a question uses around a name, in English, Roman Hindi and Hindi. None is a name.
_QUESTION_WORDS = """
    a about addressed all an and any appear appears are be by called can chand chanda chandas
    chhand chhanda chhandas composed count deities deity devata devatas do does every find
    for form give god goddess goddesses gods has have having how hymn hymns i in is it its
    list lists mantra mantras many me meter meters metre metres my name named number occur
    occurs of on or please poet revealed rishi rishis sage sages search seen seer seers show
    tell that the these this those to us veda vedas verse verses was were what where which
    who whose with word words you
    comes contain contains found occurring used
    aur bataiye batao dikhao hai hain ka kaun kaunse ke ki kin kis kitne kitni ko kya me mein
    mantron sab sabhi saare sare se vale vali wale wali ya
    aata aate milta
    आप इस उस और कितनी कितने किन किस किसका किसके की के को कौन कौनसे क्या जिनका जिनके जिसका
    जिसके दिखाओ देवता पद बताइए बताइये बताओ ऋषि मंत्र मंत्रों मन्त्र मन्त्रों मुझे में यह या ये
    वह वाली वाले वे वेद शब्द सब सभी सारे सूक्त सूची से हमें है हैं छंद छन्द
    आता आते आया आए मिलता मिलते प्रयोग होता होते जाता जाते
    का नाम पर भी पाता पाते पाती गये गया गए गई गयी
"""
# The last lines of the Hindi: the verbs a word question ends with (4.6), those session B's
# parser reads as cues and the auxiliaries of "... होता है" and "... पाया जाता है", then the
# particles and forms of "X का प्रयोग", "X नाम का शब्द", "... भी आता है", "... किये गये हैं"
# (session A, #262). Some are stored forms too: होता, का, नाम, पाता, गये exactly, आता, पर and
# भी with a visarga. No deity, seer or metre name holds one as a word. A question word is still
# found when it is asked with only question words around it (`ListIndex._best`).
# The word that names what a word question asks for: the word asked stands just before the
# Hindi ones and just after the English one.
_WORD_CUE_BEFORE = frozenset({"शब्द", "पद"})
_WORD_CUE_AFTER = frozenset({"word"})
QUESTION_WORDS = frozenset(_QUESTION_WORDS.split())


_ACCENT_BLOCKS = (range(0x0951, 0x0955), range(0x1CD0, 0x1D00), range(0xA8E0, 0xA900))
_PRIVATE_USE = range(0xE000, 0xF900)  # font glyphs left in the society's cells (#236)
_DROPPED = dict.fromkeys(
    [code for block in _ACCENT_BLOCKS for code in block if is_vedic_accent(chr(code))]
    + list(_PRIVATE_USE)
    + [ord(char) for char in _JOINERS]
)


def _plain(text: str) -> str:
    """NFC, the visarga for a typed colon, no accents, private-use glyphs or joiners."""
    return _COLON.sub("ः", unicodedata.normalize("NFC", text)).translate(_DROPPED)


def clean_name(name: str) -> str:
    """A name as shown: plain, without numbers or dandas, without a trailing word "deity",
    and without a bracket whose partner a comma split off."""
    name = " ".join(_NOT_NAME.sub(" ", _plain(name)).split())
    if name.count("(") != name.count(")"):
        name = " ".join(name.replace("(", " ").replace(")", " ").split())
    without = _DEVATA.sub("", name).strip()
    return without or name


def split_names(cell: str | None) -> list[str]:
    """The names in a deity, seer or metre cell. Commas and semicolons separate them."""
    if not cell:
        return []
    names = (clean_name(part) for part in _CELL_SPLIT.split(cell))
    return list(dict.fromkeys(name for name in names if name))


def _has_devanagari(text: str) -> bool:
    return any("ऀ" <= char <= "ॿ" for char in text)


@lru_cache(maxsize=1 << 16)  # a few thousand names repeat over 20,380 mantras
def name_key(phrase: str, plural: bool = False, inner_visarga: bool = False) -> str:
    """The loose key of a name or of a run of words, in any script. With `plural`, a final
    s goes too, as in an English plural. A stored name never has one, but a stem may end
    in s, so a question tries the key without it first. With `inner_visarga`, a Roman phrase
    also loses an h between a vowel and a consonant inside a word, a visarga typed as h
    ("Kalpahnamah", #306); a question tries that last, since an h may be the name's own."""
    phrase = clean_name(phrase).replace(_VISARGA, "")  # inside a two-word name too
    roman = not _has_devanagari(phrase)
    if not roman:
        phrase = sanscript.transliterate(phrase, sanscript.DEVANAGARI, sanscript.IAST)
    decomposed = unicodedata.normalize("NFD", phrase.lower()).replace(_IAST_VISARGA, "")
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    plain = _ROMAN_VISARGA.sub("", plain)  # "pavamanah somah": a visarga typed as h, any word
    if inner_visarga and roman:
        plain = _ROMAN_INNER_VISARGA.sub("", plain)
    key = re.sub(r"[^a-z]", "", plain)
    for old, new in _FOLDS:
        key = key.replace(old, new)
    key = _M_BEFORE_CONSONANT.sub("n", key)
    key = _ROMAN_DEVATA.sub("", key)  # "Agnirdevata": the word "deity" joined to a name
    return (_PLURAL_ENDING if plural else _ENDING).sub("", key)


_QUALIFIER = re.compile(r"^(nicr|vira|svara|bhur)[dgtk]")
_SANDHI_VOICED = re.compile(r"[dgb](?=[^aeiou])")
_UNVOICED = {"d": "t", "g": "k", "b": "p"}


def metre_fold(key: str) -> str:
    """One metre name in its sandhi spellings falls together (#118): a qualifier written apart
    or joined (निचृत् गायत्री and निचृद्गायत्री), and a voiced stop before a consonant read as
    the voiceless one. Applied to metre keys only, on both sides of a match."""
    key = _QUALIFIER.sub(lambda m: m.group(1) + ("k" if m.group(1) == "bhur" else "t"), key)
    key = _SANDHI_VOICED.sub(lambda m: _UNVOICED[m.group(0)], key)
    return key.replace("jj", "tj")


def _same(key: str) -> str:
    return key


def _nasal_for_anusvara(text: str) -> str:
    chars = list(text)
    for i, char in enumerate(chars[:-1]):
        nasal = _CLASS_NASAL.get(chars[i + 1])
        if char == _ANUSVARA and nasal:
            chars[i] = nasal + _VIRAMA
    return "".join(chars)


def _letters_only(text: str) -> str:
    """Each run of characters that are not letters or marks becomes one space."""
    spaced = "".join(char if unicodedata.category(char)[0] in "LM" else " " for char in text)
    return " ".join(spaced.split())


@lru_cache(maxsize=1 << 16)
def exact_form(phrase: str) -> str:
    """A name as typed in Devanagari, for an exact match: the letters of the name as shown,
    the class nasal for an anusvara before a consonant, and no final visarga."""
    return _nasal_for_anusvara(_letters_only(clean_name(phrase))).removesuffix(_VISARGA)


def is_question_word(word: str) -> bool:
    return unicodedata.normalize("NFC", word).lower() in QUESTION_WORDS


def _is_letter(char: str) -> bool:
    return unicodedata.category(char)[0] in "LM"


def _pada_word(word: str) -> str:
    """A word of a pada item without the punctuation at its edges. A hyphen inside it marks
    the parts of a compound, as the avagraha does elsewhere."""
    start, end = 0, len(word)
    while start < end and not _is_letter(word[start]):
        start += 1
    while end > start and not _is_letter(word[end - 1]):
        end -= 1
    return _HYPHEN.sub(_AVAGRAHA, word[start:end])


def pada_forms(pada: str) -> list[str]:
    """The words of a pada text as stored, in order. Dandas, verse numbers and full stops
    separate them. A form repeated with "iti" in the same item counts once."""
    forms: list[str] = []
    for item in _PADA_SPLIT.split(_plain(pada)):
        words = [word for word in map(_pada_word, item.split()) if word]
        forms += [word for i, word in enumerate(words) if i == 0 or word != "इति"]
    return forms


@lru_cache(maxsize=1 << 17)  # about 51,000 pada forms
def word_key(form: str) -> str:
    """The key of a pada form: exact, but without accents, the avagraha mark and joiners."""
    return _plain(form).replace(_AVAGRAHA, "").strip()


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


def question_tokens(text: str) -> list[Token]:
    """The words of a question: runs of letters and marks, with their place in the text."""
    text = _COLON.sub("ः", text)  # one character for one, so the places stay right
    tokens: list[Token] = []
    start: int | None = None
    for i, char in enumerate([*text, " "]):
        is_word = unicodedata.category(char)[0] in "LM"
        if is_word and start is None:
            start = i
        elif not is_word and start is not None:
            tokens.append(Token(text[start:i], start, i))
            start = None
    return tokens


@dataclass(frozen=True)
class MantraNames:
    """What the index reads of one mantra."""

    mantra_id: str
    deity: str | None
    seer: str | None
    metre: str | None
    pada: str


@dataclass(frozen=True)
class ListMatch:
    kind: ListKind
    name: str  # the stored name, or pada form, shown in the reply
    typed: str  # the words of the question that matched, as typed
    mantra_ids: list[str]  # in the order the index was given its mantras


@dataclass
class _Entry:
    mantra_ids: set[str] = field(default_factory=set)
    spellings: Counter[str] = field(default_factory=Counter)  # names with this key
    aliases: Counter[str] = field(default_factory=Counter)  # names whose first word has it
    # A name's stored forms, by exact form, each with its own mantras: the rows of a deity's or
    # a seer's list (#265). A full name found by its first word is a form with only aliases.
    forms: dict[str, _Entry] = field(default_factory=dict)

    def shown(self) -> str:
        """The spelling that most mantras carry. A name found only as a first word shows
        the full name that most mantras carry."""
        names = self.spellings or self.aliases
        return min(names, key=lambda name: (-names[name], name))


@dataclass
class _NameIndex:
    entries: dict[str, _Entry] = field(default_factory=lambda: defaultdict(_Entry))
    exact: dict[str, str] = field(default_factory=dict)  # a name's exact form: its key
    max_words: int = 1
    fold: Callable[[str], str] = _same  # metre names fold their sandhi spellings (#118)

    def add(self, name: str, mantra_id: str, alias_of: str | None = None) -> None:
        key = self.fold(name_key(name))
        if not key or (alias_of is not None and len(key) < MIN_LOOSE_KEY):
            return
        entry = self.entries[key]
        entry.mantra_ids.add(mantra_id)
        form = entry.forms.setdefault(exact_form(alias_of or name), _Entry())
        form.mantra_ids.add(mantra_id)
        if alias_of is not None:
            entry.aliases[alias_of] += 1
            form.aliases[alias_of] += 1
            return
        form.spellings[name] += 1
        entry.spellings[name] += 1
        self.max_words = min(MAX_RUN, max(self.max_words, len(question_tokens(name))))
        self.exact.setdefault(exact_form(name), key)

    def lookup(self, phrase: str) -> tuple[str, bool] | None:
        """The key of the name the phrase is, and whether it was typed in its exact form."""
        exact = self.exact.get(exact_form(phrase))
        if exact is not None:
            return exact, True
        # A visarga typed as h inside a Roman word is tried last (#306): a name with an h of
        # its own is found first, and no two stored names fall together.
        for inner in (False, True):
            for plural in (False, True):
                key = self.fold(name_key(phrase, plural, inner))
                if len(key) >= MIN_LOOSE_KEY and key in self.entries:
                    return key, False
        return None


# A candidate: its rank (an exact match ranks higher), then the key's length, then the earliest
# start; then the key and the first and last word of the run that matched.
_Best = tuple[int, int, int, str, Token, Token]


def _better(found: _Best, best: _Best | None) -> _Best:
    return found if best is None or found[:3] > best[:3] else best


def _joined_forms(key: str) -> tuple[str, ...]:
    """A metre key, and the forms its start takes when sandhi joins it to the word before
    (D on #78): a + u gives o (as in परोष्णिक्), an a after o or e is elided (पुरोऽनुष्टुप्),
    and t + ś gives cch (निचृच्छक्वरी). Metre keys only."""
    if key.startswith("u"):
        return key, "o" + key[1:]
    if key.startswith("a"):
        return key, "o" + key[1:], "e" + key[1:]
    if key.startswith("s"):
        return key, "c" + key[1:]
    return (key,)


def _next_to_cue(tokens: Sequence[Token], i: int) -> bool:
    """Whether the i-th word stands just before शब्द or पद, or just after "word"."""
    after = i + 1 < len(tokens) and _plain(tokens[i + 1].text) in _WORD_CUE_BEFORE
    before = i > 0 and tokens[i - 1].text.casefold() in _WORD_CUE_AFTER
    return after or before


def _holds(key: str, other: str) -> bool:
    return key != other and any(form in key for form in _joined_forms(other))


def metre_families(keys: Iterable[str]) -> dict[str, list[str]]:
    """D-58: the family of each main metre, by key. A key is a main metre when no other key
    lies inside it, and its family is every other key that holds it, also where sandhi has
    joined it to the word before. A variant that holds two main metres is in both families.
    No judgement about prosody: only the stored names."""
    keys = sorted(set(keys))
    families: dict[str, list[str]] = {}
    for key in keys:
        if not any(_holds(key, other) for other in keys):
            families[key] = [other for other in keys if _holds(other, key)]
    return families


class ListIndex:
    """The names of every kind and the pada forms, with their mantras. Build it once.

    The seer, deity and metre cells of the mantras in `left_out` are not read (D-59); their
    pada is."""

    def __init__(
        self, mantras: Iterable[MantraNames], left_out: frozenset[str] = frozenset()
    ) -> None:
        self._order: dict[str, int] = {}
        self._names: dict[ListKind, _NameIndex] = {
            kind: _NameIndex(fold=metre_fold if kind == "metre" else _same) for kind in NAME_KINDS
        }
        self._words: dict[str, _Entry] = defaultdict(_Entry)
        for mantra in mantras:
            self._order.setdefault(mantra.mantra_id, len(self._order))
            for kind in NAME_KINDS if mantra.mantra_id not in left_out else ():
                for name in split_names(getattr(mantra, kind)):
                    self._names[kind].add(name, mantra.mantra_id)
                    first, *rest = name.split()
                    if kind == "seer" and rest:  # a seer and his family: the seer alone too
                        self._names[kind].add(first, mantra.mantra_id, alias_of=name)
            for form in pada_forms(mantra.pada):
                key = word_key(form)
                if key:
                    self._words[key].mantra_ids.add(mantra.mantra_id)
                    self._words[key].spellings[form] += 1
        self._families = metre_families(self._names["metre"].entries)

    def _row(self, kind: ListKind, entry: _Entry, typed: str) -> ListMatch:
        return ListMatch(
            kind=kind,
            name=entry.shown(),
            typed=typed,
            mantra_ids=sorted(entry.mantra_ids, key=self._order.__getitem__),
        )

    def _match(self, kind: ListKind, key: str, typed: str) -> ListMatch:
        entries = self._words if kind == "word" else self._names[kind].entries
        return self._row(kind, entries[key], typed)

    def _form_rows(
        self, kind: ListKind, key: str, typed: str, named: str | None
    ) -> list[ListMatch]:
        """One row per stored form of the key (#265). The form the question named comes first:
        the exact form typed, else the stored name that most mantras carry. A full name found
        by its first word comes first only when no stored name has the key itself."""
        forms = self._names[kind].entries[key].forms
        rows = {exact: self._row(kind, form, typed) for exact, form in forms.items()}

        def most(exact: str) -> tuple[int, str]:
            return -len(rows[exact].mantra_ids), rows[exact].name

        own = [exact for exact, form in forms.items() if form.spellings]
        first = named if named is not None and named in rows else min(own or list(rows), key=most)
        return [rows[first], *(rows[exact] for exact in sorted(rows.keys() - {first}, key=most))]

    def find(self, kind: ListKind, text: str) -> list[ListMatch]:
        """The stored name of this kind, or the pada form, found in the text, with its
        mantras. A name typed in its exact Devanagari form wins, then the longest key, then
        the earliest place. Empty when nothing is found.

        A deity or a seer: one row per stored form of the name found, the named form first,
        then the most mantras first, then by name (#265). A metre: its own row, and for a main
        metre (D-58) a row for each variant in its family, ordered the same way. A word: one
        row."""
        best = self._best(kind, text)
        if best is None:
            return []
        key, typed = best[3], text[best[4].start : best[5].end]
        if kind in ("deity", "seer"):
            return self._form_rows(kind, key, typed, exact_form(typed) if best[0] else None)
        rows = [self._match(kind, key, typed)]
        if kind == "metre":
            family = [self._match(kind, other, typed) for other in self._families.get(key, [])]
            rows += sorted(family, key=lambda row: (-len(row.mantra_ids), row.name))
        return rows

    def _best(self, kind: ListKind, text: str) -> _Best | None:
        if kind not in LIST_KINDS:
            raise ValueError(f"kind must be one of {LIST_KINDS}, not {kind!r}")
        tokens = question_tokens(text)
        best: _Best | None = None
        if kind == "word":
            asked = False  # the question holds a word that is not a question word
            for i, token in enumerate(tokens):
                question_word = is_question_word(token.text)
                asked = asked or not question_word
                found = self._word(token.text)
                if not found:
                    continue
                key, rank = found
                if question_word:
                    # "में" is a form too. Among question words the one asked is the one next
                    # to the cue, then the earliest; never the longest (session A, #262).
                    near = _next_to_cue(tokens, i)
                    best = _better((0, int(near), -token.start, key, token, token), best)
                else:
                    best = _better((rank, len(key), -token.start, key, token, token), best)
            if best is not None and best[0] == 0 and asked:
                # 4.6: only a question word is stored, and the word asked is not. A missed
                # list goes the normal way; the list of "में" would be a wrong one.
                return None
        else:
            index = self._names[kind]
            for i, first in enumerate(tokens):
                asked = False  # the run holds a question word
                for j in range(i, min(len(tokens), i + index.max_words)):
                    last = tokens[j]
                    if j > i and not _RUN_GAP.fullmatch(text, tokens[j - 1].end, last.start):
                        break
                    asked = asked or is_question_word(last.text)
                    found = index.lookup(text[first.start : last.end])
                    # A run with a question word counts only as a stored name of several
                    # words, typed exactly: "X and Y" may be one name, "and" alone never.
                    if found and (not asked or (found[1] and j > i)):
                        key, exact = found
                        best = _better((int(exact), len(key), -first.start, key, first, last), best)
        return best

    def _word(self, typed: str) -> tuple[str, int] | None:
        """The key of the pada form typed, and its rank: 2 when it is a stored form, 1 when
        it is one only with or without a final visarga, which a reader often drops or adds.
        In this export a colon often stands for the visarga, and some lists drop it."""
        key = word_key(typed)
        if key in self._words:
            return key, 2
        other = key.removesuffix(_VISARGA) if key.endswith(_VISARGA) else key + _VISARGA
        return (other, 1) if other in self._words else None

    def counts(self) -> dict[str, int]:
        """How many keys each kind holds, how many main metres, and how many mantras."""
        found: dict[str, int] = {kind: len(index.entries) for kind, index in self._names.items()}
        return {
            **found,
            "main_metres": len(self._families),
            "word": len(self._words),
            "mantras": len(self._order),
        }
