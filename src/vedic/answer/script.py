"""Rules for the understand step: which script a question is typed in, and Sanskrit typed in
Roman letters (IAST, Harvard-Kyoto or ITRANS) turned into Devanagari.

Only words with a mark that plain English and Roman Hindi never have are converted: an IAST
letter with a diacritic, a Harvard-Kyoto capital inside a word, or an ITRANS sign such as
`~n` or `R^i`. Everything else is left to the model, so "Rigveda" or "dharma" stay as typed.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from indic_transliteration import sanscript  # type: ignore[import-untyped]  # ships no types
from pydantic import BaseModel, ConfigDict

RomanScheme = Literal["iast", "hk", "itrans"]

_SCHEMES: dict[RomanScheme, str] = {
    "iast": sanscript.IAST,
    "hk": sanscript.HK,
    "itrans": sanscript.ITRANS,
}

# ISO 15924 codes for the scripts a question may be typed in, by Unicode block.
_BLOCKS: tuple[tuple[int, int, str], ...] = (
    (0x0900, 0x097F, "Deva"),
    (0xA8E0, 0xA8FF, "Deva"),  # Devanagari Extended: Vedic signs
    (0x1CD0, 0x1CFF, "Deva"),  # Vedic Extensions
    (0x0980, 0x09FF, "Beng"),
    (0x0A00, 0x0A7F, "Guru"),
    (0x0A80, 0x0AFF, "Gujr"),
    (0x0B00, 0x0B7F, "Orya"),
    (0x0B80, 0x0BFF, "Taml"),
    (0x0C00, 0x0C7F, "Telu"),
    (0x0C80, 0x0CFF, "Knda"),
    (0x0D00, 0x0D7F, "Mlym"),
    (0x0600, 0x06FF, "Arab"),
    (0x0041, 0x024F, "Latn"),
    (0x1E00, 0x1EFF, "Latn"),  # Latin Extended Additional: the IAST dots
)
NO_SCRIPT = "Zyyy"

# Letters of IAST with a diacritic. Plain English and Roman Hindi do not use them.
_IAST_MARKED = frozenset("āīūṛṝḷḹṅñṭḍṇśṣṃṁḥḻĀĪŪṚṜḶḸṄÑṬḌṆŚṢṂṀḤ")
# Every letter IAST may use, without its Vedic accent marks. A word with any other letter,
# such as the f of "café", is not IAST.
_IAST_LETTERS = frozenset("abcdeghijklmnoprstuvy") | _IAST_MARKED
# A Vedic accent is an acute or grave on a vowel. Only there: in NFD, ś is s with an acute.
_ACCENTS = re.compile("((?:[aeiouAEIOU]|[rlRL](?=̣))[̣̄]*)[̀́]")
# A Vedic ḷ (or ḷh) before a vowel is the consonant ळ, which the IAST table writes as ḻ.
_VEDIC_L = re.compile(r"ḷ(h?)(?=[aāiīuūṛṝeo])")

# Signs that only ITRANS uses. "Sh" counts only inside a word, so "Shiva" stays English.
_ITRANS_SIGNS = re.compile(r"~n|~N|\^i|\^I|\.N|\.a|RRi|RRI|LLi|LLI|(?<=.)Sh")
_ITRANS_LETTERS = re.compile(r"^[a-zA-Z~^.]+$")
# Harvard-Kyoto writes long vowels and retroflex letters as capitals, even inside a word.
# After the first letter, only those capitals may appear, and at least one must. A word may
# start with a capital only where a Sanskrit word can, so "YouTube" is not taken for one.
_HK_WORD = re.compile(r"^[a-zAIURTDS][a-zAIURLMHGJTDNS]*[AIURLMHGJTDNS][a-zAIURLMHGJTDNS]*$")

# A word is a run of letters, marks and the few signs ITRANS uses inside a word.
_WORD = re.compile(r"[\ẁ-ͯ~^.']+")


# The language to assume from the script, when nothing better is known.
SCRIPT_LANGUAGE = {
    "Deva": "hi",
    "Gujr": "gu",
    "Beng": "bn",
    "Guru": "pa",
    "Orya": "or",
    "Taml": "ta",
    "Telu": "te",
    "Knda": "kn",
    "Mlym": "ml",
    "Arab": "ur",
}


class RomanTerm(BaseModel):
    """Sanskrit typed in Roman letters, as found in the question and in Devanagari."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    typed: str
    scheme: RomanScheme
    devanagari: str
    start: int
    end: int


def script_of(char: str) -> str | None:
    code = ord(char)
    for low, high, script in _BLOCKS:
        if low <= code <= high:
            return script
    return None


def detect_script(text: str) -> str:
    """The script that most letters of the text are written in, as an ISO 15924 code."""
    counts: dict[str, int] = {}
    for char in unicodedata.normalize("NFC", text):
        if not unicodedata.category(char).startswith(("L", "M")):
            continue
        script = script_of(char)
        if script is not None:
            counts[script] = counts.get(script, 0) + 1
    if not counts:
        return NO_SCRIPT
    return max(counts, key=lambda script: counts[script])


def _without_accents(word: str) -> str:
    return unicodedata.normalize("NFC", _ACCENTS.sub(r"\1", unicodedata.normalize("NFD", word)))


def _classify(word: str) -> tuple[RomanScheme, bool] | None:
    """The scheme a word may be typed in, and whether the word alone proves it.

    A Vedic accent alone does not prove IAST, because English has "cliché". Such a word
    counts only beside a word with an IAST letter, as in an accented line of a mantra."""
    plain = _without_accents(word)
    if plain != word or _IAST_MARKED.intersection(plain):
        if all(char in _IAST_LETTERS for char in plain.lower()):
            return "iast", bool(_IAST_MARKED.intersection(plain))
        return None
    if _ITRANS_SIGNS.search(word) and _ITRANS_LETTERS.match(word):
        return "itrans", True
    if _HK_WORD.match(word) and not word.isupper():
        return "hk", True
    return None


def roman_scheme(word: str) -> RomanScheme | None:
    """The scheme a single word is surely typed in, or None when nothing proves it."""
    found = _classify(word)
    return found[0] if found is not None and found[1] else None


def to_devanagari(word: str, scheme: RomanScheme) -> str:
    if scheme == "iast":
        word = _VEDIC_L.sub(lambda match: "ḻ" + match.group(1), _without_accents(word).lower())
    text = sanscript.transliterate(word, _SCHEMES[scheme], sanscript.DEVANAGARI)
    return unicodedata.normalize("NFC", text)


def _words(text: str) -> list[tuple[str, int, int]]:
    found: list[tuple[str, int, int]] = []
    for match in _WORD.finditer(text):
        word, start = match.group(), match.start()
        stripped = word.strip(".'")
        if word.endswith(".N"):  # the ITRANS candrabindu, not a full stop
            stripped = word.lstrip(".'")
        if stripped:
            offset = word.index(stripped)
            found.append((stripped, start + offset, start + offset + len(stripped)))
    return found


def roman_sanskrit(text: str) -> list[RomanTerm]:
    """Sanskrit typed in Roman letters. Neighbouring words in one scheme form one term, and
    a term is kept only when at least one of its words proves the scheme."""
    text = unicodedata.normalize("NFC", text)
    runs: list[tuple[RomanScheme, list[tuple[str, int, int]], bool]] = []
    for word, start, end in _words(text):
        found = _classify(word)
        if found is None:
            continue
        scheme, proven = found
        if runs and runs[-1][0] == scheme and not text[runs[-1][1][-1][2] : start].strip():
            last_scheme, words, last_proven = runs[-1]
            runs[-1] = (last_scheme, [*words, (word, start, end)], last_proven or proven)
        else:
            runs.append((scheme, [(word, start, end)], proven))
    return [
        RomanTerm(
            typed=text[words[0][1] : words[-1][2]],
            scheme=scheme,
            devanagari=" ".join(to_devanagari(word, scheme) for word, _, _ in words),
            start=words[0][1],
            end=words[-1][2],
        )
        for scheme, words, proven in runs
        if proven
    ]
