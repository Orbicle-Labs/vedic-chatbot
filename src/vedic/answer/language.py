"""The language rules of an answer (ARCHITECTURE 8.3, tasks C2.6 and C2.7), all code.

A sentence must be written in the reply's script: quotes in the source language are allowed,
and so is a sentence that is nothing but a word-for-word quote of its cited text. A greeting
or a thank-you on its own gets a fixed reply without a model call.
"""

from __future__ import annotations

import re
import unicodedata

from vedic.answer.script import detect_script, script_of
from vedic.contracts.models import Sentence
from vedic.core.text import search_key

# Text in quotation marks is a quote and may be in any script.
_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|‘[^’]*’|«[^»]*»|'[^']{3,}'")
_PUNCTUATION = re.compile(r"[\s\"'“”‘’«».,;:!?।॥()\[\]\-–—]+")

_GREETINGS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "namaste",
        "namaskar",
        "namaskaar",
        "pranam",
        "pranaam",
        "hari om",
        "नमस्ते",
        "नमस्कार",
        "प्रणाम",
        "हरि ॐ",
    }
)
_THANKS = frozenset(
    {
        "thanks",
        "thank you",
        "thank you very much",
        "dhanyavad",
        "dhanyavaad",
        "shukriya",
        "धन्यवाद",
        "शुक्रिया",
        "बहुत धन्यवाद",
    }
)


def _plain(text: str) -> str:
    return " ".join(_PUNCTUATION.sub(" ", search_key(text)).split())


def small_talk(question: str) -> str | None:
    """ "greeting" or "thanks" when the question is only that, else None."""
    plain = _plain(question)
    if plain in _GREETINGS:
        return "greeting"
    if plain in _THANKS:
        return "thanks"
    return None


_HINDI_TALK = frozenset(
    {
        "namaste",
        "namaskar",
        "namaskaar",
        "pranam",
        "pranaam",
        "hari om",
        "dhanyavad",
        "dhanyavaad",
        "shukriya",
    }
)


def talk_language(question: str) -> tuple[str, str]:
    """(language, script) for the fixed reply to small talk: Hindi for a Hindi word in either
    script, else English."""
    plain = _plain(question)
    if detect_script(question) == "Deva":
        return "hi", "Deva"
    if plain in _HINDI_TALK:
        return "hi", "Latn"
    return "en", "Latn"


def _is_quote(sentence: Sentence) -> bool:
    plain = _plain(sentence.text)
    return bool(plain) and any(plain in _plain(c.cited_text) for c in sentence.citations)


def language_ok(sentence: Sentence, script: str) -> bool:
    """At least half the letters outside quotation marks are in the reply's script, or the
    sentence is a word-for-word quote of its cited text."""
    outside = _QUOTED.sub(" ", unicodedata.normalize("NFC", sentence.text))
    counts: dict[str, int] = {}
    for char in outside:
        if unicodedata.category(char).startswith(("L", "M")):
            found = script_of(char)
            if found is not None:
                counts[found] = counts.get(found, 0) + 1
    total = sum(counts.values())
    if total == 0 or counts.get(script, 0) * 2 >= total:
        return True
    return _is_quote(sentence)
