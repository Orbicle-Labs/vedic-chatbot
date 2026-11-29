"""A loose key that matches a name across scripts and spellings.

Devanagari is transliterated to plain Latin, aspiration and vowel length are dropped, and
a short inflectional ending is stripped, so "Agni", "agni", "अग्निम्" and "अग्निः" share
one key. Ported from the C2 benchmark (legacy/c2/D/terms.py), where it was measured.
"""

from __future__ import annotations

import re
import unicodedata

_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ॠ": "ri",
    "ऌ": "li", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऍ": "e", "ऑ": "o",
}  # fmt: skip
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "ॄ": "ri", "ॢ": "li",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o",
}  # fmt: skip
_CONSONANTS = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n", "च": "c", "छ": "c", "ज": "j",
    "झ": "j", "ञ": "n", "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n", "त": "t",
    "थ": "t", "द": "d", "ध": "d", "न": "n", "प": "p", "फ": "p", "ब": "b", "भ": "b",
    "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v", "श": "s", "ष": "s",
    "स": "s", "ह": "h", "ऱ": "r", "ऴ": "l",
}  # fmt: skip
_VIRAMA, _NUKTA = "्", "़"
_SIGNS = {"ं": "m", "ँ": "n", "ः": "h", "ऽ": ""}
_LATIN_RULES = (
    ("ksh", "ks"), ("chh", "c"), ("ch", "c"), ("sh", "s"), ("kh", "k"), ("gh", "g"),
    ("jh", "j"), ("th", "t"), ("dh", "d"), ("ph", "p"), ("bh", "b"), ("w", "v"),
    ("ee", "i"), ("oo", "u"), ("x", "ks"), ("z", "j"), ("q", "k"), ("f", "p"),
    ("jn", "gy"), ("jny", "gy"),
)  # fmt: skip


def is_devanagari(text: str) -> bool:
    return any("ऀ" <= char <= "ॿ" for char in text)


def deva_to_latin(text: str) -> str:
    """Plain Latin letters for Devanagari. Accents, digits and other signs are dropped."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).replace(_NUKTA, ""))
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        char = text[i]
        if char in _CONSONANTS:
            out.append(_CONSONANTS[char])
            following = text[i + 1] if i + 1 < n else ""
            if following == _VIRAMA:
                i += 2
                continue
            if following in _MATRAS:
                out.append(_MATRAS[following])
                i += 2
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
        i += 1
    return "".join(out)


def loose_key(word: str) -> str:
    """The loose cross-script key of one word."""
    text = unicodedata.normalize("NFC", word).strip()
    if is_devanagari(text):
        text = deva_to_latin(text)
    elif len(text) > 4 and text[-1] in "sS" and text[-2] not in "sS":
        text = text[:-1]  # English plural: Ashvins, Maruts
    text = text.casefold().replace("ṛ", "ri").replace("ṝ", "ri").replace("ḷ", "li")
    text = "".join(
        char for char in unicodedata.normalize("NFD", text) if unicodedata.category(char) != "Mn"
    )
    text = re.sub(r"[^a-z]", "", text)
    for old, new in _LATIN_RULES:
        text = text.replace(old, new)
    text = re.sub(r"(.)\1+", r"\1", text)  # aa -> a, tt -> t
    return re.sub(r"(?<=[^aeiou])h", "", text)  # leftover aspiration


def stem(key: str) -> str:
    """Strip a case ending: a final m, h or n after a vowel, then one final vowel.

    agnim, agnih, agni, agne -> agn; soma, somah -> som. At least two letters stay.
    """
    if len(key) > 3 and key[-1] in "hmn" and key[-2] in "aeiou":
        key = key[:-1]
    if len(key) > 2 and key[-1] in "aeiou":
        key = key[:-1]
    return key


def name_key(name: str) -> str:
    """The key of a possibly multi-word name: each word's stem, joined by spaces."""
    return " ".join(stem(loose_key(word)) for word in name.split() if loose_key(word))
