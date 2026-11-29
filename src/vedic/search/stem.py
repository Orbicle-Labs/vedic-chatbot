"""A light Hindi stemmer for keyword search (B2.5, experiment E6).

ARCHITECTURE 7.7: in C2, OpenSearch's Hindi analyzer did better than plain BM25 on Hindi text,
and its stemmer was the reason. This is the same kind of stemmer, written here so it lives in
our own tokenizer: the suffix lists of Ramanathan and Rao, "A Lightweight Stemmer for Hindi"
(2003), which Lucene's Hindi stemmer also uses. It removes the longest listed ending and always
keeps at least two letters, so a short word is never cut to nothing. No dictionary and no
judgement: a fixed list of endings.

Only Devanagari words are stemmed. Every other token passes unchanged. The search key of each
word (`vedic.core.text.search_key`, inside `vedic.search.tokens`) comes first, so accents and
joiners are already gone.
"""

from __future__ import annotations

from vedic.search.tokens import tokens

TOKENIZER = "stem-v1"
MIN_LEFT = 2  # letters (code points) that always stay

# Longest first. Within a length the order does not matter: two endings of one length never both
# match the same word.
_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("ाएंगी", "ाएंगे", "ाऊंगी", "ाऊंगा", "ाइयाँ", "ाइयों", "ाइयां"),
    (
        "ाएगी", "ाएगा", "ाओगी", "ाओगे", "एंगी", "ेंगी", "एंगे", "ेंगे", "ूंगी", "ूंगा",
        "ातीं", "नाओं", "नाएं", "ताओं", "ताएं", "ियाँ", "ियों", "ियां",
    ),
    (
        "ाकर", "ाइए", "ाईं", "ाया", "ेगी", "ेगा", "ोगी", "ोगे", "ाने", "ाना", "ाते", "ाती",
        "ाता", "तीं", "ाओं", "ाएं", "ुओं", "ुएं", "ुआं",
    ),
    (
        "कर", "ाओ", "िए", "ाई", "ाए", "ने", "नी", "ना", "ते", "ीं", "ती", "ता", "ाँ", "ां",
        "ों", "ें",
    ),
    ("ो", "े", "ू", "ु", "ी", "ि", "ा"),
)  # fmt: skip


def _is_devanagari(word: str) -> bool:
    return any("ऀ" <= char <= "ॿ" for char in word)


def hindi_stem(word: str) -> str:
    """The word without its longest listed ending, keeping at least two letters. A word that
    is not Devanagari is returned unchanged."""
    if not _is_devanagari(word):
        return word
    for group in _SUFFIXES:
        for suffix in group:
            if word.endswith(suffix) and len(word) - len(suffix) >= MIN_LEFT:
                return word[: -len(suffix)]
    return word


def stem_tokens(text: str) -> list[str]:
    """The keyword tokens of a text (`vedic.search.tokens`), each Devanagari one stemmed."""
    return [hindi_stem(token) for token in tokens(text)]
