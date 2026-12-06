"""Rule 6 read strictly: quotation marks in a written sentence's own words.

Rule 6 says a quoted span is shown only after it matches the stored passage word for word.
The checks hold every citation's span to that (`checks._exact`), but a writer may also put
words of its own sentence in quotation marks. Brain's ANSWER of 5 Dec 23:50 IST took the strict
reading as the written default, and C's line of 23:55 (track, 94540af) says what is built:

- A segment is the text between a pair of quotation marks that holds Devanagari and no Latin
  letter. Each kind of mark is read on its own, so one kind inside another is still seen.
- It is found when it stands as whole words in a source: a cited passage's text, the text or
  pada of the mantra a cited passage comments on, or the question. Both sides are compared as
  `key` makes them. A segment with an ellipsis is split, and each piece must be found.
- A segment found in no source loses its pair of marks. No word, citation or claim changes,
  and no sentence is dropped. Applying it twice changes nothing more.

Roman-script and other-script segments are left as written (the line says why). The service
switch is `pipeline.Services.unquote_unfound`: on in the service since D-77, off by default
for a hand-built `Services`."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from vedic.contracts.models import Sentence
from vedic.core.text import search_key

# Each kind of mark, as (opening, closing) patterns around one line of text. A straight single
# quote next to a Latin letter is an apostrophe (the god's, the gods'), and a curly closing
# one followed by a Latin letter is one too, so neither opens or closes a segment. A straight
# single quote right after a Devanagari sign opens nothing, and one right before a sign closes
# nothing: such a stray mark would pair with the next real one (D's note on #392). It
# touched none of the 120 straight pairs in the three recorded runs.
_PAIRS = (
    re.compile(r"(?<![A-Za-zऀ-ॿ])'([^'\n]+)'(?![A-Za-zऀ-ॿ])"),
    re.compile(r'"([^"\n]+)"'),
    re.compile(r"‘([^’\n]+)’(?![A-Za-z])"),
    re.compile(r"“([^”\n]+)”"),
)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")
# Vedic accent marks: the four of the Devanagari block, the Vedic Extensions block and the
# combining marks of Devanagari Extended. A writer may quote a mantra with or without them.
_ACCENTS = dict.fromkeys([*range(0x0951, 0x0955), *range(0x1CD0, 0x1D00), *range(0xA8E0, 0xA8F2)])
_PUNCTUATION = re.compile(r"""[।॥,;:.!?()\[\]{}\-–—=/|'"‘’“”]""")
_ELLIPSIS = re.compile(r"\.{3,}|…")


def key(text: str) -> str:
    """The form a segment and a source are compared in: the search key (NFC, no joiners,
    spaces collapsed), with no accent marks, and punctuation such as the danda read as a space."""
    text = search_key(text).translate(_ACCENTS)
    return " ".join(_PUNCTUATION.sub(" ", text).split())


def is_devanagari(segment: str) -> bool:
    """A segment this code judges: it holds Devanagari and no Latin letter."""
    return bool(_DEVANAGARI.search(segment)) and not _LATIN.search(segment)


def marked(text: str) -> list[str]:
    """Every segment between a pair of quotation marks, of every kind and script."""
    return [match.group(1) for pair in _PAIRS for match in pair.finditer(text)]


def found(segment: str, sources: Sequence[str]) -> bool:
    """Whether every piece of the segment stands as whole words in one of the sources, each
    given as `key` makes it. A segment with nothing left to compare counts as found."""
    padded = [f" {source} " for source in sources]
    pieces = (key(piece) for piece in _ELLIPSIS.split(segment))
    return all(any(f" {piece} " in source for source in padded) for piece in pieces if piece)


@dataclass(frozen=True)
class Unquoted:
    text: str
    removed: int  # pairs of quotation marks taken off


def unquote(text: str, sources: Iterable[str]) -> Unquoted:
    """The text with the marks taken off every Devanagari segment found in no source."""
    keys = [key(source) for source in sources]
    removed = 0

    def take_off(match: re.Match[str]) -> str:
        nonlocal removed
        segment = match.group(1)
        if not is_devanagari(segment) or found(segment, keys):
            return match.group(0)
        removed += 1
        return segment

    for pair in _PAIRS:
        text = pair.sub(take_off, text)
    return Unquoted(text=text, removed=removed)


def unquote_sentence(sentence: Sentence, sources: Iterable[str]) -> Sentence:
    """The sentence with `unquote` applied to its text; its citations and checks as they were."""
    done = unquote(sentence.text, sources)
    return sentence.model_copy(update={"text": done.text}) if done.removed else sentence
