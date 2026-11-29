"""The understand step: what the model returns, and how code turns it into `Understanding`.

The model routes the question and rewrites it. Code fills everything that must be exact:
the script the user typed, the mantra IDs (from session B's reference parser), the work IDs
(from the works table), and the routes that rules decide (a reference, a blocked question).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from vedic.contracts.models import Clarify, QuestionForms, Route, Understanding
from vedic.core.text import search_key

# The routes a model may choose. Code decides `reference` from the parsed references, and the
# guard decides `unsafe`, so the model never returns either.
ModelRoute = Literal[
    "specific",
    "theme",
    "compare",
    "coverage",
    "word_meaning",
    "mantra_quote",
    "clarify",
    "out_of_scope",
]

CODE_ROUTES = frozenset({Route.REFERENCE, Route.UNSAFE})

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
# Devanagari, Devanagari Extended and Vedic Extensions: the letters and marks of a Sanskrit term.
_DEVANAGARI = re.compile(r"[ऀ-ॿ꣠-ꣿ᳐-᳿]")
# What may sit between the letters of a term: spaces, joiners and hyphens.
_TERM_FILLER = re.compile(r"[\s‌‍\-]")


# The output models below carry comments, not docstrings: Pydantic would send a docstring to
# the model as the schema's description, and it would change the request's recording key.


# What the understand prompt returns. Every field is required, so the shape is fixed.
class UnderstandOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    route: ModelRoute
    user_language: str  # ISO 639-1: "hi" for Hindi in either script, "en", "gu" ...
    standalone_question: str  # a follow-up rewritten so it stands alone
    devanagari: str  # the question in Hindi, in Devanagari
    english: str  # the question in English
    sanskrit_terms: list[str]  # in Devanagari
    commentators: list[str]  # names as the user wrote them. Code finds the work IDs
    word_asked: str | None  # for the route word_meaning
    clarify_question: str | None  # for the route clarify
    clarify_options: list[str]


# What prompt version 1 returns: the C2 rewrite, two forms only. Matches schema.json.
class RewriteOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    devanagari: str
    english: str


class CodeFacts(BaseModel):
    """What code found in the question, before or beside the model call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_script: str  # ISO 15924: "Deva", "Latn" ...
    mantra_ids: tuple[str, ...] = ()  # resolved from the references in the question
    work_ids: tuple[str, ...] = ()  # resolved from the commentator names
    route: Route | None = None  # set when a rule decided the route

    @field_validator("route")
    @classmethod
    def _only_code_routes(cls, route: Route | None) -> Route | None:
        if route is not None and route not in CODE_ROUTES:
            raise ValueError(f"code decides only {sorted(CODE_ROUTES)}, not {route.value!r}")
        return route


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def _is_devanagari_term(term: str) -> bool:
    letters = _TERM_FILLER.sub("", term)
    return bool(letters) and all(_DEVANAGARI.match(char) for char in letters)


def _devanagari_terms(terms: list[str]) -> list[str]:
    """Keep the terms written in Devanagari, once each, in the model's order."""
    kept: list[str] = []
    seen: set[str] = set()
    for term in map(_nfc, terms):
        if _is_devanagari_term(term) and search_key(term) not in seen:
            seen.add(search_key(term))
            kept.append(term)
    return kept


def _words(text: str) -> str:
    """The search key without punctuation, to see whether two forms say the same."""
    key = "".join(char for char in search_key(text) if unicodedata.category(char)[0] != "P")
    return " ".join(key.split())


def _other_form(form: str, original: str) -> str | None:
    """A rewrite that only repeats the question adds no search, so it is left out."""
    form = _nfc(form)
    if not form or _words(form) == _words(original):
        return None
    return form


def _language(code: str, script: str) -> str:
    code = code.strip().lower()
    if _LANGUAGE.match(code):
        return code
    return "hi" if script == "Deva" else "en"


def to_understanding(question: str, out: UnderstandOut, facts: CodeFacts) -> Understanding:
    """Join the model's output and what code found into the contract's `Understanding`."""
    original = _nfc(question)
    route = facts.route or Route(out.route)

    clarify = None
    if route is Route.CLARIFY:
        asked = _nfc(out.clarify_question or "")
        if asked:
            options = [_nfc(option) for option in out.clarify_options if option.strip()]
            clarify = Clarify(question=asked, options=options)
        else:
            route = Route.SPECIFIC  # nothing to ask, so search instead

    word = _nfc(out.word_asked or "")
    return Understanding(
        route=route,
        user_language=_language(out.user_language, facts.user_script),
        user_script=facts.user_script,
        standalone_question=_nfc(out.standalone_question) or original,
        forms=QuestionForms(
            original=original,
            devanagari=_other_form(out.devanagari, original),
            english=_other_form(out.english, original),
        ),
        sanskrit_terms=_devanagari_terms(out.sanskrit_terms),
        mantra_ids=list(facts.mantra_ids),
        work_ids=list(facts.work_ids),
        word_asked=word if route is Route.WORD_MEANING and word else None,
        clarify=clarify,
    )
