"""A loose Roman key, so a word in Devanagari and the same word typed in Roman letters meet.

Ported from C2's cross-script key (`legacy/c2/D/terms.py`, `deva_to_latin`, `loose` and
`skeleton`), for the Roman copy and the `kw_roman` arm (task B2.4, experiment E5):

- Devanagari becomes plain Latin, one consonant at a time with its vowel sign. A consonant
  without a sign carries the short "a"; the virama removes it. Accents, digits and the nukta go.
- Then the Latin word is folded: diacritics go, common Roman spellings meet (`sh` and `s`,
  `ch` and `c`, `ee` and `i`, `jn` and `gy`, `w` and `v` ...), doubled letters and leftover
  aspiration go.
- Last, every short "a" goes, as in C2's `skeleton`, so Hindi's dropped vowel does not matter:
  कमल and "kamal", देवता and "devta" share a key.

One change from C2: the nasal sign (anusvara and chandrabindu) becomes "n", not "m", because a
Roman typist writes मंत्र as "mantra". C2 used the key on names; here it keys every word.
"""

from __future__ import annotations

import re
import unicodedata

from vedic.search.tokens import tokens

_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ॠ": "ri",
    "ऌ": "li", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऍ": "e", "ऑ": "o",
}  # fmt: skip
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "ॄ": "ri", "ॢ": "li",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o",
}  # fmt: skip
_CONSONANTS = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n", "च": "c", "छ": "c", "ज": "j", "झ": "j",
    "ञ": "n", "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n", "त": "t", "थ": "t", "द": "d",
    "ध": "d", "न": "n", "प": "p", "फ": "p", "ब": "b", "भ": "b", "म": "m", "य": "y", "र": "r",
    "ल": "l", "ळ": "l", "व": "v", "श": "s", "ष": "s", "स": "s", "ह": "h", "ऱ": "r", "ऴ": "l",
}  # fmt: skip
_SIGNS = {"ं": "n", "ँ": "n", "ः": "h", "ऽ": ""}
_VIRAMA, _NUKTA = "्", "़"
_LATIN_RULES = (
    ("ksh", "ks"), ("chh", "c"), ("ch", "c"), ("sh", "s"), ("kh", "k"), ("gh", "g"),
    ("jh", "j"), ("th", "t"), ("dh", "d"), ("ph", "p"), ("bh", "b"), ("w", "v"), ("ee", "i"),
    ("oo", "u"), ("x", "ks"), ("z", "j"), ("q", "k"), ("f", "p"), ("jny", "gy"), ("jn", "gy"),
)  # fmt: skip
_NOT_LETTER = re.compile(r"[^a-z]")
_REPEAT = re.compile(r"(.)\1+")
_ASPIRATION = re.compile(r"(?<=[^aeiou])h")


def _is_devanagari(word: str) -> bool:
    return any("ऀ" <= char <= "ॿ" for char in word)


def deva_to_latin(word: str) -> str:
    """Devanagari as plain Latin letters: the short "a" after a bare consonant, none after a
    virama. Accents, digits and other signs go."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFD", word).replace(_NUKTA, ""))
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char in _CONSONANTS:
            out.append(_CONSONANTS[char])
            following = text[index + 1] if index + 1 < len(text) else ""
            if following == _VIRAMA:
                index += 2
                continue
            if following in _MATRAS:
                out.append(_MATRAS[following])
                index += 2
                continue
            out.append("a")
        elif char in _VOWELS:
            out.append(_VOWELS[char])
        elif char in _MATRAS:
            out.append(_MATRAS[char])
        elif char in _SIGNS:
            out.append(_SIGNS[char])
        elif not ("ऀ" <= char <= "ॿ" or "꣠" <= char <= "ꣿ"):
            out.append(char)
        index += 1
    return "".join(out)


def roman_key(word: str) -> str:
    """The loose key of one word, typed in Devanagari, Roman or IAST letters. May be empty."""
    latin = deva_to_latin(word) if _is_devanagari(word) else word
    latin = latin.casefold().replace("ṛ", "ri").replace("ṝ", "ri").replace("ḷ", "li")
    latin = "".join(
        c for c in unicodedata.normalize("NFD", latin) if unicodedata.category(c) != "Mn"
    )
    latin = _NOT_LETTER.sub("", latin)
    for before, after in _LATIN_RULES:
        latin = latin.replace(before, after)
    latin = _REPEAT.sub(r"\1", latin)
    latin = _ASPIRATION.sub("", latin)
    return _REPEAT.sub(r"\1", latin.replace("a", ""))


def roman_keys(text: str) -> list[str]:
    """The loose keys of the words of a text, in order. Words whose key is empty are left out."""
    keys = (roman_key(word) for word in tokens(text))
    return [key for key in keys if key]


def latin_roman_keys(text: str) -> list[str]:
    """The loose keys of the Latin words of a text only: what a Roman typist wrote."""
    keys = (roman_key(word) for word in tokens(text) if not _is_devanagari(word))
    return [key for key in keys if key and not key.isdigit()]
