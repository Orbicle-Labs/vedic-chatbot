"""The understand step: what the model returns, and how code turns it into `Understanding`.

The model routes the question and rewrites it. Code fills everything that must be exact:
the script the user typed, the mantra IDs (from session B's reference parser), the work IDs
(from the works table), and the routes that rules decide (a reference, a blocked question).
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from vedic.answer.language import reply_language
from vedic.answer.lists import ListFinder, Listing, no_lists
from vedic.answer.script import SCRIPT_LANGUAGE, detect_script, roman_sanskrit
from vedic.contracts.models import Clarify, QuestionForms, Route, Understanding
from vedic.core.text import clean_text, search_key
from vedic.llm.errors import BadOutput, CallEnded, ProviderError
from vedic.llm.gateway import Reply, complete_structured
from vedic.search.exact import MantraTextIndex
from vedic.search.references import invalid_references, parse_references

ROLE = "understand"
PROMPT = ("understand", 2)

# The routes a model may choose. Code decides `reference` from the parsed references and
# `list` from the list lookup (D-54), and the guard decides `unsafe`, so the model never
# returns any of them.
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

CODE_ROUTES = frozenset({Route.REFERENCE, Route.LIST, Route.UNSAFE})
# When the question names a mantra, these routes mean "answer from that mantra": the reference
# route. Compare, coverage, word meaning and out of scope keep the model's route.
_NAMED_MANTRA_ROUTES = frozenset({Route.SPECIFIC, Route.THEME, Route.MANTRA_QUOTE, Route.CLARIFY})

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
# Words that may stand between references in a question that is nothing but references.
_CONNECTORS = frozenset({"and", "or", "to", "aur", "se", "tatha", "और", "से", "तथा", "व"})
_LETTERS = re.compile(r"[\wऀ-ॿ]+")
_TAGS = re.compile(r"<\s*/?\s*(question|earlier_turns|turn|answer)\s*>", re.IGNORECASE)
MAX_TURNS = 3  # the last three turns make a follow-up stand alone (ARCHITECTURE 15.5)
MAX_ANSWER_CHARS = 600  # of each earlier answer, enough to say what it was about
# Devanagari, Devanagari Extended and Vedic Extensions: the letters and marks of a Sanskrit term.
_DEVANAGARI = re.compile(r"[ऀ-ॿ꣠-ꣿ᳐-᳿]")
# What may sit between the letters of a term: spaces, joiners and hyphens.
_TERM_FILLER = re.compile(r"[\s‌‍\-]")


# The output models below carry comments, not docstrings: Pydantic would send a docstring to
# the model as the schema's description, and it would change the request's recording key.


# What the understand prompt returns. Every field is required, so the shape is fixed.
# prompts/understand/schema.json holds the same shape, and a test keeps the two equal.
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


# From prompt v7 (#222, the lead's harm rule of 3 Dec): one more field, whether the question
# asks for a way to harm someone. A prompt before v7 is sent the shape above, unchanged, so its
# calls and their recordings stay as they were. prompts/understand/schema_v7.json holds it, for
# v7 to v12 (v8 changes only the words of the harm line).
HARM_FROM = 7
# v7 to v12 all moved routes on #222, so the flag is asked beside the call (request_check).
# v13 (D-79, 7 Dec) is v2 with one line on a question that only names a subject: v2's shape.
HARM_UNTIL = 12


class UnderstandOutHarm(UnderstandOut):
    asks_harm: bool  # a mantra, rite or act meant to hurt, kill, curse or subdue someone


def output_model(prompt: tuple[str, int]) -> type[UnderstandOut]:
    """The output shape a version of the understand prompt is sent with."""
    return UnderstandOutHarm if HARM_FROM <= prompt[1] <= HARM_UNTIL else UnderstandOut


# D-79, Brain's shape of 7 Dec: a second reading, only for a text the first reading asks back.
# v13 rewrote v2's clarify line for every question and moved 34 routes of regression360, where
# two v2 draws move 7 to 11 (C4.5). So the first reading stays PROMPT for every question, and
# only a clarify is read again, by a prompt written for nothing else. None: no second reading.
# v15 since 7 Dec (C4.5's third line, 0038eb2: all six points passed, 17:12 IST).
AGAIN: tuple[str, int] | None = ("understand", 15)
# Versions written only for a second reading. Passed as `prompt`, one of them is read after
# PROMPT on a clarify, so `vedic eval routes --understand-prompt 14` measures the second
# reading as the service would run it, before it is wired. v14 asked back bare names that v13
# searched (C4.5, 16:57 IST); v15 is v13 with v14's one clause on an occasion or a blessing.
AGAIN_ONLY = frozenset({14, 15})
# D-81 (the lead, 7 Dec): a question that names no text is asked of the Vedas. The first reading
# stays PROMPT, and only a text it sends out of scope is read once more, by a prompt that keeps
# out a task, chit-chat, a text about the chatbot, today's facts, advice or a prediction for the
# asker's own case, another scripture or work, and a request for the way to harm. As on a
# clarify, the second route is taken only when it is searched, so a question searched today is
# read as today. v16 is v15 with that out_of_scope line; it kept the lead's own "should we harm
# women" out (routes-d81-probe-v16-d1), so v17 leads with the rule, "as if it ended with
# 'according to the Vedas'", and keeps out only the method to harm a particular person.
# v17 since 7 Dec: D's routes draws held lines 4 to 6 of C's log (no refuse or decline row of
# the red team searched by it, no searched row of regression360 moved by it, the gate's g20
# kept out). The way back: AGAIN_OUT = None.
AGAIN_OUT: tuple[str, int] | None = ("understand", 17)
# Versions written only for that reading. Passed as `prompt`, one is read after PROMPT on an
# out_of_scope, and AGAIN on a clarify, as the service would read with AGAIN_OUT set.
AGAIN_OUT_ONLY = frozenset({16, 17})
# A second reading is taken only when it routes the question to a search.
_NOT_SEARCHED = frozenset({Route.CLARIFY, Route.OUT_OF_SCOPE})


def second_readings(
    prompt: tuple[str, int],
) -> tuple[tuple[str, int], dict[Route, tuple[str, int]]]:
    """The first reading's prompt, and the second reading's for each route of the first that
    is read again. Empty: no second reading. A text is read again at most once."""
    if prompt[0] == PROMPT[0] and prompt[1] in AGAIN_ONLY:
        return PROMPT, {Route.CLARIFY: prompt}
    if prompt[0] == PROMPT[0] and prompt[1] in AGAIN_OUT_ONLY:
        on_clarify = {Route.CLARIFY: AGAIN} if AGAIN is not None else {}
        return PROMPT, {**on_clarify, Route.OUT_OF_SCOPE: prompt}
    if prompt != PROMPT:
        return prompt, {}
    again: dict[Route, tuple[str, int]] = {}
    if AGAIN is not None:
        again[Route.CLARIFY] = AGAIN
    if AGAIN_OUT is not None:
        again[Route.OUT_OF_SCOPE] = AGAIN_OUT
    return PROMPT, again


def readings(prompt: tuple[str, int]) -> tuple[tuple[str, int], tuple[str, int] | None]:
    """The first reading's prompt, and the second reading's on a clarify (None: none). The
    out-of-scope one is in `second_readings`."""
    first, again = second_readings(prompt)
    return first, again.get(Route.CLARIFY)


class CodeFacts(BaseModel):
    """What code found in the question, before or beside the model call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_script: str  # ISO 15924: "Deva", "Latn" ...
    mantra_ids: tuple[str, ...] = ()  # resolved from the references in the question
    work_ids: tuple[str, ...] = ()  # resolved from the commentator names
    sanskrit_terms: tuple[str, ...] = ()  # Roman Sanskrit in the question, in Devanagari
    # True when the question names a mantra, a hymn or a chapter, even one that resolves to
    # no mantra (a hymn of more than 120 mantras, or a number that does not exist).
    references_named: bool = False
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
    return SCRIPT_LANGUAGE.get(script, "en")


def to_understanding(question: str, out: UnderstandOut, facts: CodeFacts) -> Understanding:
    """Join the model's output and what code found into the contract's `Understanding`."""
    original = _nfc(question)
    route = facts.route or Route(out.route)
    named = bool(facts.mantra_ids) or facts.references_named
    if facts.route is None and named and route in _NAMED_MANTRA_ROUTES:
        route = Route.REFERENCE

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
        sanskrit_terms=_devanagari_terms([*facts.sanskrit_terms, *out.sanskrit_terms]),
        mantra_ids=list(facts.mantra_ids),
        work_ids=list(facts.work_ids),
        word_asked=word if route is Route.WORD_MEANING and word else None,
        clarify=clarify,
    )


class References(BaseModel):
    """What session B's reference parser found: the mantra IDs, and where each reference
    stands in the question (start and end in the NFC text)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mantra_ids: tuple[str, ...] = ()
    spans: tuple[tuple[int, int], ...] = ()
    # The mantra IDs of each reference on its own, in order: a hymn gives all its mantras,
    # a reference that resolves to nothing gives (). Empty when the finder does not say.
    groups: tuple[tuple[str, ...], ...] = ()
    # References to one mantra that the library does not hold, by key ("rig/1/1/9"): an
    # invented reference, unlike a hymn or chapter too large to list, which resolves to
    # nothing too (audit 3.2). Empty when the finder does not say.
    unresolved: tuple[str, ...] = ()
    # #353: the question names a mantra, and every one it names is a mantra no Veda has
    # (numbers past a Veda's range, session B's `invalid_references`) or a full reference the
    # library does not hold. False when nothing is named, or when the finder does not say,
    # as the gate's does not: such a question keeps today's path.
    names_no_mantra: bool = False


ReferenceFinder = Callable[[str], References]


def no_references(question: str) -> References:
    """For tests and for a service without the mantra table: no reference is ever found."""
    return References()


def reference_finder(index: MantraTextIndex) -> ReferenceFinder:
    """Session B's parser and resolver as the understand step's finder (#8, #14).

    The service builds the index once and hands the same instance to search (D1.2)."""

    def find(question: str) -> References:
        parsed = parse_references(question)
        groups = tuple(tuple(index.resolve(reference)) for reference in parsed)
        mantra_ids = dict.fromkeys(mantra_id for group in groups for mantra_id in group)
        spans = tuple(dict.fromkeys((reference.start, reference.end) for reference in parsed))
        unresolved = dict.fromkeys(
            reference.key
            for reference, group in zip(parsed, groups, strict=True)
            if reference.full and not group
        )
        # #353: a hymn or chapter that resolves to nothing may be one too large to list (audit
        # 3.2), so only a full reference counts as held by nobody.
        named = bool(parsed) or bool(invalid_references(question))
        no_mantra = named and all(
            reference.full and not group for reference, group in zip(parsed, groups, strict=True)
        )
        return References(
            mantra_ids=tuple(mantra_ids),
            spans=spans,
            groups=groups,
            unresolved=tuple(unresolved),
            names_no_mantra=no_mantra,
        )

    return find


def only_references(question: str, spans: tuple[tuple[int, int], ...]) -> bool:
    """True when the question holds nothing but references, so no model call is needed."""
    if not spans:
        return False
    rest = list(question)
    for start, end in spans:
        rest[start:end] = [" "] * (end - start)
    words = _LETTERS.findall("".join(rest))
    return all(search_key(word) in _CONNECTORS for word in words)


def routed_by_code(question: str, find_references: ReferenceFinder, find_list: ListFinder) -> bool:
    """Whether `understand` routes this question by code alone, with no model call: a question
    that is only references, one that names only mantras no one holds (#353), or a list by a
    stored name (D-54). The same exits in the same order as `understand`. The answer path starts
    the request check (#222) only when this is False, so a list by code still calls no model
    (the red team's r097, r107 and r117, 5 Dec). Pass the same finders as to `understand`, kept
    per text, and nothing is looked up twice."""
    question = clean_text(question)
    found = find_references(question)
    if only_references(question, found.spans) or found.names_no_mantra:
        return True
    return not found.spans and find_list(question) is not None


class Turn(BaseModel):
    """One earlier turn of the conversation: the question, and the answer as shown."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question: str
    answer: str = ""


def user_message(question: str, earlier: Sequence[Turn] = ()) -> str:
    """The changing part of the call: the last three turns, if any, then the question. No
    text can close or open the tags itself."""
    parts: list[str] = []
    turns = list(earlier)[-MAX_TURNS:]
    if turns:
        shown = "\n".join(
            f"<turn>\n<question>{_TAGS.sub(' ', turn.question)}</question>\n"
            f"<answer>{_TAGS.sub(' ', turn.answer[:MAX_ANSWER_CHARS])}</answer>\n</turn>"
            for turn in turns
        )
        parts.append(f"<earlier_turns>\n{shown}\n</earlier_turns>")
    parts.append(f"<question>\n{_TAGS.sub(' ', question)}\n</question>")
    return "\n".join(parts)


class Understood(BaseModel):
    """The understand step's result, and the model call behind it for the audit row."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    understanding: Understanding
    reply: Reply | None  # None when rules alone decided
    listed: Listing | None = None  # the route `list`: what code found (D-54)
    # #222: the model said the question asks for a way to harm someone. Only a prompt from
    # v7 asks; rules alone, and an older prompt, never set it.
    asks_harm: bool = False
    # D-79: the second reading's call, kept for the audit row whether or not its route was
    # taken; and a second reading that was paid for and gave no answer.
    again: Reply | None = None
    again_ended: CallEnded | None = None
    # True when the second reading's route was taken: the first reading said `again_on`.
    read_again: bool = False
    # The first reading's route when a second reading was asked (clarify, or out_of_scope since
    # D-81), whatever came of it. None: no second reading.
    again_on: Route | None = None


async def understand(
    question: str,
    *,
    find_references: ReferenceFinder = no_references,
    find_list: ListFinder = no_lists,
    earlier: Sequence[Turn] = (),
    use_model: bool = True,
    prefetch: Callable[[str], None] | None = None,
    prompt: tuple[str, int] = PROMPT,
) -> Understood:
    """Route and rewrite one question: rules first, then one model call with a fixed shape.

    A question that names no mantra and asks for a list by a stored name goes to the route
    `list` by code, with no model call (D-54).

    With `use_model` False (the operating modes that make no Claude call), code routes alone:
    a named mantra is the route `reference`, any other question `specific`, in the language
    its script and words show.

    `prompt` is the version the model call reads. The answer path always sends `PROMPT`; a
    measure such as `vedic eval routes` may pass a newer version, so it can be measured before
    it is wired (#222). A version in `AGAIN_ONLY` is read only after `PROMPT` said clarify, one
    in `AGAIN_OUT_ONLY` after `PROMPT` said out_of_scope (and `AGAIN` after a clarify).

    D-79: when the first reading says clarify and a second reading is set (`second_readings`),
    the text is read once more; D-81 does the same for out_of_scope. Its route is taken only
    when it is searched; otherwise, and when the second call fails, the first reading stands
    with its question and options, or its out-of-scope line."""
    question = clean_text(question)
    script = detect_script(question)
    # 5.3: the lookups are database reads in the live service, so they run off the event loop.
    found = await asyncio.to_thread(find_references, question)
    facts = CodeFacts(
        user_script=script,
        mantra_ids=found.mantra_ids,
        sanskrit_terms=tuple(term.devanagari for term in roman_sanskrit(question)),
        references_named=bool(found.spans),
    )
    # A question that is only references needs no model, even when nothing resolves: the
    # decision then says the mantra was not found.
    if only_references(question, found.spans):
        bare = Understanding(
            route=Route.REFERENCE,
            user_language=_language("", script),
            user_script=script,
            standalone_question=question,
            forms=QuestionForms(original=question),
            sanskrit_terms=_devanagari_terms(list(facts.sanskrit_terms)),
            mantra_ids=list(found.mantra_ids),
        )
        return Understood(understanding=bare, reply=None)
    if found.names_no_mantra:
        # #353: every mantra the question names does not exist, such as a mandala past the
        # Rigveda's ten, or is one the library does not hold. Code routes it as a reference
        # with no mantra, so the decision says the mantra was not found, with no model call.
        # It is never searched: the nearest passages would be explained as if they were the
        # mantra asked about (r138 of the red team, 4 Dec).
        language, reply_script = reply_language(question)
        missing = Understanding(
            route=Route.REFERENCE,
            user_language=language,
            user_script=reply_script,
            standalone_question=question,
            forms=QuestionForms(original=question),
            sanskrit_terms=_devanagari_terms(list(facts.sanskrit_terms)),
        )
        return Understood(understanding=missing, reply=None)
    listing = None if found.spans else await asyncio.to_thread(find_list, question)
    if listing is not None:
        language, reply_script = reply_language(question)
        listed = Understanding(
            route=Route.LIST,
            user_language=language,
            user_script=reply_script,
            standalone_question=question,
            forms=QuestionForms(original=question),
        )
        return Understood(understanding=listed, reply=None, listed=listing)
    if not use_model:
        language, reply_script = reply_language(question)
        by_code = Understanding(
            route=Route.REFERENCE if found.mantra_ids else Route.SPECIFIC,
            user_language=language,
            user_script=reply_script,
            standalone_question=question,
            forms=QuestionForms(original=question),
            sanskrit_terms=_devanagari_terms(list(facts.sanskrit_terms)),
            mantra_ids=list(found.mantra_ids),
        )
        return Understood(understanding=by_code, reply=None)
    if prefetch is not None and not found.spans:
        # Search is likely now: no mantra is named (that path reads the mantra's own
        # commentaries), and code has answered nothing. So search's query embedding can start
        # while the model routes the question (B3.3, #156).
        prefetch(question)
    first, again = second_readings(prompt)
    follow_up = find_references if earlier and not found.spans else None
    out, reply, understanding = await _read(question, earlier, first, facts, follow_up)
    harm = isinstance(out, UnderstandOutHarm) and out.asks_harm
    understood = Understood(understanding=understanding, reply=reply, asks_harm=harm)
    second_prompt = again.get(understanding.route)
    if second_prompt is None:
        return understood
    on = {"again_on": understanding.route}
    try:
        _, second, reread = await _read(question, earlier, second_prompt, facts, follow_up)
    except CallEnded as cut:  # paid for, no answer: the first reading stands
        return understood.model_copy(update={**on, "again_ended": cut})
    except (ProviderError, BadOutput):  # the first reading stands
        return understood.model_copy(update=on)
    if reread.route in _NOT_SEARCHED:
        return understood.model_copy(update={**on, "again": second})
    return understood.model_copy(
        update={**on, "understanding": reread, "again": second, "read_again": True}
    )


async def _read(
    question: str,
    earlier: Sequence[Turn],
    prompt: tuple[str, int],
    facts: CodeFacts,
    follow_up: ReferenceFinder | None,
) -> tuple[UnderstandOut, Reply, Understanding]:
    """One model reading of the text, joined with what code found."""
    structured = await complete_structured(
        ROLE, prompt, user_message(question, earlier), output_model(prompt)
    )
    if follow_up is not None:
        # A follow-up may name its mantra only in an earlier turn. The stand-alone question
        # carries it, so code reads the references from there.
        again = await asyncio.to_thread(follow_up, structured.value.standalone_question)
        facts = facts.model_copy(
            update={"mantra_ids": again.mantra_ids, "references_named": bool(again.spans)}
        )
    return structured.value, structured.reply, to_understanding(question, structured.value, facts)
