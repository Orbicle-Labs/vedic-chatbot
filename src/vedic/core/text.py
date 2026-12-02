"""Text normalisation used everywhere.

Two forms of a text exist and must not be mixed up:
- stored text: what we keep and show. NFC, cleaned, joiners kept.
- search key: what we match on. Stored text with joiners removed, lower-cased, spaces collapsed.

The fuller rules from the C2 benchmark (placeholder cells, accent removal for mantra keys)
are ported from legacy/c2/common/text.py and verses.py by session A.
"""

from __future__ import annotations

import itertools
import re
import unicodedata

# Characters that never belong in stored text.
_NEVER = dict.fromkeys(map(ord, "​﻿⁠­"))  # ZWSP, BOM, word joiner, soft hyphen
# Joiners are legitimate in Indic scripts, so they stay in stored text and leave search keys.
_JOINERS = dict.fromkeys(map(ord, "‌‍"))  # ZWNJ, ZWJ
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Return the form we store: NFC, no control or hidden characters, tidy spacing."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text).translate(_NEVER)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def search_key(text: str) -> str:
    """Return the form we match on. Never show or store this in place of the text."""
    text = clean_text(text).translate(_JOINERS).lower()
    return " ".join(text.split())


# A visitor's e-mail addresses and phone numbers, redacted once at intake (D-67, #229).
EMAIL_MARK = "[e-mail]"
PHONE_MARK = "[phone]"
MIN_PHONE_DIGITS = 8
_DIGIT = "0-9०-९"  # ASCII and Devanagari digits
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Groups of 2 or more digits joined by one space or hyphen. After a leading "+", where a phone
# is plain, up to 6 groups, the first of them a country code of 1 or more digits (+1, +91);
# without one, up to 4, as in "+91 98 76 54 32 10" against "Atharva 20 127 14" (#229). A digit
# next to "/" or "." belongs to a reference (10/129/1, 1.1.1), so no run starts or ends there;
# a full stop that ends a sentence is no digit's neighbour and does not stop a match.
_GROUP = rf"[{_DIGIT}]{{2,}}"
_PHONE = re.compile(
    rf"(?<![{_DIGIT}])(?<![{_DIGIT}][/.])"
    rf"(?:\+[{_DIGIT}]+(?:[ -]{_GROUP}){{0,5}}|{_GROUP}(?:[ -]{_GROUP}){{0,3}})"
    rf"(?![{_DIGIT}])(?![/.][{_DIGIT}])"
)


# The only serial numbers with five digits in the four Vedas are the Rigveda's last ones: they
# begin at 10,000 and end a little above 10,500 in every count, so 10,999 leaves room.
_SERIAL_FROM, _SERIAL_TO = 10_000, 10_999


def _serial_run(groups: list[str]) -> bool:
    """Two to four five-digit numbers, each one a Rigveda serial number and none smaller than
    the one before: a range ("10001-10010") or serials in a row ("10501 10502"). No phone is
    written so: a mobile's two halves are not both between 10,000 and 10,999 and rising. A
    falling pair, a number outside the span or a group of another length is no such run."""
    if len(groups) < 2 or any(len(group) != 5 for group in groups):
        return False
    numbers = [int(group) for group in groups]  # int reads Devanagari digits too
    in_span = all(_SERIAL_FROM <= number <= _SERIAL_TO for number in numbers)
    return in_span and all(a <= b for a, b in itertools.pairwise(numbers))


def _phone(match: re.Match[str]) -> str:
    """A phone has 8 or more digits in all, and one of: a group of 5 or more, a leading "+",
    or a leading 0 with 10 or more digits (D on #230). So a Samaveda range such as
    "1107-1110", verse numbers such as "1107 1108 1109", a year range or a date stay whole.
    A run of five-digit Rigveda serial numbers stays whole too, unless a "+" leads it
    (`_serial_run`; until 2 Dec it became the marker, #229). A bare local number such as
    "2345 6789" is missed; that is the price."""
    text = match.group()
    groups = text.lstrip("+").replace("-", " ").split(" ")
    digits = sum(len(group) for group in groups)
    if digits < MIN_PHONE_DIGITS:
        return text
    if text.startswith("+"):
        return PHONE_MARK
    if _serial_run(groups):
        return text
    trunk = groups[0][0] in ("0", "०") and digits >= 10  # ASCII or Devanagari zero
    if max(len(group) for group in groups) >= 5 or trunk:
        return PHONE_MARK
    return text


def redact_contacts(text: str) -> str:
    """Replace e-mail addresses and phone numbers with fixed markers, before a visitor's
    question is stored or read (D-67). Only the matches change: no normalisation, no spacing,
    so a text without either comes back exactly as it went in. Applied twice, it gives the same
    result, since a marker holds no "@" and no digit. References are never touched: see
    `_PHONE`."""
    return _PHONE.sub(_phone, _EMAIL.sub(EMAIL_MARK, text))
