"""D-78: a short summary on top of a written answer (the lead's word of 6 Dec, 18:55 IST).

The statements stay as they are written and checked; the page shows them under the summary,
as "who said what". The summary is one more model call, role `summarize`, that reads ONLY the
statements that were checked and shown, each with the titles of the works it cites, never a
passage and never search-only text (rule 7). Each summary sentence names the statements it
rests on by their position, from 1, in the order the page got them. A sentence passes only
when:
- it is one of the first MAX_SENTENCES;
- its positions are statements of this answer;
- it holds no quotation mark (rule 6: the summary quotes nothing);
- it is written in the answer's script;
- the support check, with the statements it names as the cited text, finds it `supported`.
  The summary stands on top of the answer, so it is held tighter than the statements, which
  also show a sentence that was not checked.

**At most one left out** (Brain, 6 Dec: all or nothing after C's trial, then this for v3's
longer form). A reply of LEAVE_ONE_FROM or more sentences may lose exactly one: that one is
left out and the rest is shown, in order, each sentence standing alone (the prompt asks it).
Two failures, or any failure in a shorter reply, means no summary: a summary that lost more
can answer half the question while it stands on top as the answer, and the statements below
it are whole. The one left out is never the first sentence: from v4 on the first sentence is
the answer, so when it fails there is no summary (Brain, for landing 85). When code alone
already decides there is none, no support check is paid for. A
summary that is late, fails, is incomplete or has no sentence is not shown, and the answer goes
out as it would without one. Nothing here raises:
the summary never fails an answer. Reference marks on the summary, when the page draws them,
come from the statements each sentence rests on (rule 5); the model writes none.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal
from xml.sax.saxutils import escape

import structlog
from pydantic import BaseModel, ConfigDict

from vedic.answer.script import detect_script
from vedic.answer.support import PROMPT as SUPPORT_PROMPT
from vedic.answer.support import check_support
from vedic.contracts.models import Citation, Sentence, Support
from vedic.llm import CallEnded, Reply, complete_structured

log = structlog.get_logger("vedic.answer")

ROLE = "summarize"
# v2 after the trial of 6 Dec: v1's two or three sentences ran past 6 s in 2 of 3 answers.
# v3 on the lead's word of 6 Dec, about 20:03 IST, after v2 live: "the summary is too short".
# Three or four sentences, five or six for a deep answer, each standing alone. v4 after v3's
# trial (2 of 6 Hindi replies came in Roman letters; some sentences leaned on the one before;
# normal answers went statement by statement): the script by name, every owner named in full,
# and the summary answers the question first (Brain's line, the lead's wish). v5: v4 still sent
# 2 of 7 Hindi replies in Roman letters, so the language and letters to write in come last, on
# a write_in tag by code after the statements, by name; the works' titles may be in Roman letters.
# v6: v5's trial on the 7 Hindi answers had no Roman letters, but the support check failed
# sentences that joined several owners under the question's own words; a joined sentence now
# says only what each statement says, or which owner gives which part. v7 with the rule that
# a lost first sentence means no summary (Brain, for landing 85): v6's first sentences rested
# on all the statements and failed the support check in 3 of 10, so the first sentence claims
# less and rests only on the statements that plainly say its point.
PROMPT = ("summarize", 7)
# The call and its checks together, never past the request's own deadline. Brain's default was
# 6 s; 9 s after C's trial, since a Hindi summary costs several tokens a word; 14 s for a deep
# answer's longer summary (Brain, for v3).
TIME_LIMIT_S = 9.0
DEEP_TIME_LIMIT_S = 14.0
MIN_STATEMENTS = 3  # fewer statements need no summary
# The prompt asks for three or four sentences, five or six for a deep answer. A sentence past
# this cap is counted as dropped, `length`, like any sentence that does not pass.
MAX_SENTENCES = 6
# A reply of this many sentences or more may lose one and still be shown (Brain, for v3).
LEAVE_ONE_FROM = 4
STATEMENT = "statement-"  # the support check's stand-in passage ID for a statement

# incomplete: the model wrote sentences and more did not pass than LEAVE_ONE_FROM allows, or
# the first one did not pass.
Outcome = Literal["shown", "late", "failed", "empty", "incomplete"]

# Double quotation marks of any kind, and the low and angle single ones, are quotation marks
# wherever they stand. A straight or curly single quote is one unless it stands between two
# letters, where it is an apostrophe ("Sayana's").
_DOUBLE = re.compile('["“”„‟«»‹›‚「」]')
_SINGLE = re.compile("['‘’ʼ]")


@dataclass(frozen=True)
class SummarySettings:
    """`Services.summary`: None is off, which is the default in code, tests and evals."""

    time_limit_s: float = TIME_LIMIT_S
    deep_time_limit_s: float = DEEP_TIME_LIMIT_S
    min_statements: int = MIN_STATEMENTS
    prompt: tuple[str, int] = PROMPT
    support_prompt: tuple[str, int] = SUPPORT_PROMPT


class SummarySentence(BaseModel):
    """One sentence of the summary, as the page and the record get it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    rests_on: tuple[int, ...]  # statements, from 1, in the order the page got them


# What the summarize prompt returns. prompts/summarize/schema.json holds the same shape.
class SummaryOutSentence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    rests_on: list[int]


class SummaryOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sentences: list[SummaryOutSentence]


@dataclass(frozen=True)
class Summary:
    """What the summary step did, for the event and the record."""

    outcome: Outcome
    sentences: tuple[SummarySentence, ...] = ()
    written: int = 0
    dropped: Mapping[str, int] = field(default_factory=dict)
    replies: tuple[Reply, ...] = ()
    ended: tuple[CallEnded, ...] = ()  # paid for and gave no answer: counted in the cost
    ms: int = 0


def due(statements: Sequence[Sentence], settings: SummarySettings | None) -> bool:
    """Whether a written answer gets a summary: the switch is on and it has enough statements.
    The pipeline asks only for a written answer, answered or partial, never an approved one."""
    return settings is not None and len(statements) >= settings.min_statements


def has_quotation_mark(text: str) -> bool:
    if _DOUBLE.search(text):
        return True
    for match in _SINGLE.finditer(text):
        before = text[match.start() - 1] if match.start() > 0 else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if not (before.isalpha() and after.isalpha()):
            return True
    return False


def sources(statement: Sentence, titles: Mapping[str, str]) -> tuple[str, ...]:
    """The titles of the works a statement cites, each once, in citation order."""
    named = (titles.get(c.passage_id, "") for c in statement.citations)
    return tuple(dict.fromkeys(title for title in named if title))


# The script codes of vedic.answer.script by name, for the answer tag: a reply in Hindi once came
# in Roman letters under the code alone (v3's trial).
SCRIPT_NAMES = {
    "Deva": "Devanagari",
    "Latn": "Roman",
    "Beng": "Bengali",
    "Guru": "Gurmukhi",
    "Gujr": "Gujarati",
    "Orya": "Odia",
    "Taml": "Tamil",
    "Telu": "Telugu",
    "Knda": "Kannada",
    "Mlym": "Malayalam",
    "Arab": "Arabic",
}


# Language codes by name, for the write_in tag; an unknown code is sent as it is.
LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "sa": "Sanskrit",
    "mr": "Marathi",
    "ne": "Nepali",
    "gu": "Gujarati",
    "bn": "Bengali",
    "pa": "Punjabi",
    "or": "Odia",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "ur": "Urdu",
}


def _attribute(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def user_message(
    question: str,
    statements: Sequence[Sentence],
    titles: Mapping[str, str],
    *,
    language: str,
    script: str,
    deep: bool,
) -> str:
    """The question, then each statement with its number and the works it cites. All text is
    escaped, so no statement can open or close a tag."""
    lines = [
        f"<question>{escape(question)}</question>",
        f'<answer language="{_attribute(language)}" script="{_attribute(script)}" '
        f'script_name="{_attribute(SCRIPT_NAMES.get(script, script))}" '
        f'kind="{"deep" if deep else "normal"}">',
    ]
    for number, statement in enumerate(statements, start=1):
        cited = _attribute("; ".join(sources(statement, titles)))
        lines.append(
            f'<statement n="{number}" sources="{cited}">{escape(statement.text)}</statement>'
        )
    lines.append("</answer>")
    # Last, so the model reads it just before it writes (v5): the language and letters by name.
    lines.append(
        f'<write_in language="{_attribute(LANGUAGE_NAMES.get(language, language))}" '
        f'letters="{_attribute(SCRIPT_NAMES.get(script, script))}"/>'
    )
    return "\n".join(lines)


def _as_cited(
    rests_on: Sequence[int], statements: Sequence[Sentence], titles: Mapping[str, str]
) -> tuple[list[Citation], dict[str, str]]:
    """The statements a summary sentence rests on, as the support check's cited pieces."""
    citations: list[Citation] = []
    named: dict[str, str] = {}
    for number in rests_on:
        statement = statements[number - 1]
        passage_id = f"{STATEMENT}{number}"
        citations.append(
            Citation(passage_id=passage_id, cited_text=statement.text, start_block=0, end_block=0)
        )
        named[passage_id] = "; ".join(sources(statement, titles))
    return citations, named


def _kept_by_code(
    out: SummaryOut, count: int, script: str, dropped: Counter[str]
) -> list[tuple[int, SummarySentence]]:
    """The sentences that pass code's checks, each with its place in the reply from 0."""
    kept: list[tuple[int, SummarySentence]] = []
    for index, written in enumerate(out.sentences):
        text = written.text.strip()
        if index >= MAX_SENTENCES:
            dropped["length"] += 1
            continue
        rests_on = tuple(dict.fromkeys(written.rests_on))
        if not text or not rests_on or any(n < 1 or n > count for n in rests_on):
            dropped["positions"] += 1
        elif has_quotation_mark(text):
            dropped["quote"] += 1
        elif detect_script(text) != script:
            dropped["script"] += 1
        else:
            kept.append((index, SummarySentence(text=text, rests_on=rests_on)))
    return kept


def left_out_allowed(written: int) -> int:
    """How many of a reply's sentences may fail with the rest still shown: one from
    LEAVE_ONE_FROM sentences up, none below (Brain, for v3)."""
    return 1 if written >= LEAVE_ONE_FROM else 0


def _may_show(written: int, passed: Sequence[tuple[int, SummarySentence]]) -> bool:
    """No more left out than allowed, and never the first sentence: it is the answer (v4 on),
    and without it only the side points would stand on top (Brain, for landing 85)."""
    first_passed = bool(passed) and passed[0][0] == 0
    return first_passed and written - len(passed) <= left_out_allowed(written)


@dataclass
class _Calls:
    """The calls made so far, kept even when the time limit cancels the rest."""

    replies: list[Reply] = field(default_factory=list)
    ended: list[CallEnded] = field(default_factory=list)
    written: int = 0  # sentences the model wrote, known once its reply is in


async def _checked(
    sentence: SummarySentence,
    statements: Sequence[Sentence],
    titles: Mapping[str, str],
    prompt: tuple[str, int],
    calls: _Calls,
) -> bool:
    citations, named = _as_cited(sentence.rests_on, statements, titles)
    judged = await check_support(
        Sentence(text=sentence.text, citations=citations),
        named,
        time_limit_s=TIME_LIMIT_S,  # the summary's own limit around it is the one that counts
        prompt=prompt,
    )
    if judged.reply is not None:
        calls.replies.append(judged.reply)
    if judged.ended is not None:
        calls.ended.append(judged.ended)
    return judged.sentence.checks.support is Support.SUPPORTED


async def _write(
    message: str,
    statements: Sequence[Sentence],
    titles: Mapping[str, str],
    script: str,
    settings: SummarySettings,
    calls: _Calls,
    dropped: Counter[str],
) -> list[SummarySentence]:
    try:
        structured = await complete_structured(ROLE, settings.prompt, message, SummaryOut)
    except CallEnded as ended:
        calls.ended.append(ended)
        raise
    calls.replies.append(structured.reply)
    calls.written = len(structured.value.sentences)
    kept = _kept_by_code(structured.value, len(statements), script, dropped)
    if not _may_show(calls.written, kept):  # decided by code: no check is paid for
        return []
    verdicts = await asyncio.gather(
        *(_checked(s, statements, titles, settings.support_prompt, calls) for _, s in kept)
    )
    dropped["support"] += sum(1 for ok in verdicts if not ok)
    passed = [pair for pair, ok in zip(kept, verdicts, strict=True) if ok]
    return [s for _, s in passed] if _may_show(calls.written, passed) else []


async def summarize(
    question: str,
    statements: Sequence[Sentence],
    titles: Mapping[str, str],
    *,
    language: str,
    script: str,
    deep: bool,
    settings: SummarySettings,
    time_left_s: float | None = None,
) -> Summary:
    """The summary of an answer's shown statements, or the reason there is none. Never raises.
    `time_left_s` is what the request's own deadline leaves; the shorter limit counts."""
    began = time.perf_counter()
    own = settings.deep_time_limit_s if deep else settings.time_limit_s
    limit = own if time_left_s is None else min(own, time_left_s)
    calls = _Calls()
    dropped: Counter[str] = Counter()
    message = user_message(
        question, statements, titles, language=language, script=script, deep=deep
    )
    outcome: Outcome
    kept: list[SummarySentence] = []
    try:
        if limit <= 0:
            raise TimeoutError
        kept = await asyncio.wait_for(
            _write(message, statements, titles, script, settings, calls, dropped), timeout=limit
        )
        outcome = "shown" if kept else "incomplete" if calls.written else "empty"
    except TimeoutError:
        outcome = "late"
        log.warning("summary_late", limit_s=round(limit, 2))
    except Exception as error:  # the summary never fails an answer
        outcome = "failed"
        log.warning("summary_failed", error=type(error).__name__)
    return Summary(
        outcome=outcome,
        sentences=tuple(kept) if outcome == "shown" else (),
        written=calls.written,
        dropped={k: v for k, v in dropped.items() if v},
        replies=tuple(calls.replies),
        ended=tuple(calls.ended),
        ms=int((time.perf_counter() - began) * 1000),
    )
