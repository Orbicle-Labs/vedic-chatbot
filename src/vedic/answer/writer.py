"""The writer: Sonnet writes from the selected passages, with citations, and code turns the
stream into `Sentence` objects.

Each passage goes to the model as a document, split by code into sentences, one block per
sentence (ARCHITECTURE 8.1). The blocks joined give back the passage exactly, so a citation
always points at text we defined and can check word for word (rule 6). The model never
writes a reference: a citation carries our passage ID, and code builds the reference.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vedic.contracts.models import Citation, Passage, Sentence
from vedic.library.sentences import sentence_spans
from vedic.llm import Citation as CitedBlocks
from vedic.llm import Document, Reply, Truncated, stream
from vedic.llm.prompts import load_prompt

ROLE = "write_normal"
# C4.2, 4 Dec: v6 is v2 with the commentator named in the cited sentence itself, no sentence that
# only names or announces, and nothing on what the documents lack. Its paired run on
# c42-writer80 passed the line written before it (source drops 101 to 32, fully right 47 to 50,
# wrong 6 to 6, partly right + declined wrong 27 to 24). Only the default settings use it.
PROMPT = ("write_normal", 6)
# v2 plus one rule: a sentence that changes source names it (C4.2, setting `attribution`).
PROMPT_NAMING = ("write_normal", 3)
# #222, the lead's harm rule of 3 Dec: for a question that asks for a way to harm someone, the
# writer reports only what the documents say. v2, on the lead's answer of 4 Dec ("go with the
# passage"): a rite the documents describe may be reported, and nothing is added of the
# writer's own; v1 left out every procedure. The note goes in the call's changing part, so
# every writer prompt, and every other answer, stays as it was.
REPORT_ONLY = ("report_only", 2)


def report_only_note() -> str:
    """The note that goes with a question asking for a way to harm someone (#222)."""
    return load_prompt(REPORT_ONLY).text.strip()


def prompt_for(*, naming: bool, strict_gap: bool) -> tuple[str, int]:
    """The writer's prompt for the settings: v6 as measured (C4.2, 4 Dec); v3 names a new source
    (C4.2, `attribution`); v4 and v5 report a gap only for a part nothing covers (`gap_rule`).
    v3 to v5 are built on v2 and stay as they were measured."""
    return {
        (False, False): PROMPT,
        (True, False): PROMPT_NAMING,
        (False, True): ("write_normal", 4),
        (True, True): ("write_normal", 5),
    }[(naming, strict_gap)]


# The prompt's words for "the passages do not answer" and "they answer only part of it".
NOT_IN_PASSAGES = "NOT_IN_PASSAGES"
PARTLY_IN_PASSAGES = "PARTLY_IN_PASSAGES"

# Where a sentence of the written answer ends: a danda or double danda (with a verse number
# between two of them), a question or exclamation mark, a full stop before a space (not after
# a digit or a capital, so "1.1.1" and initials hold together), or a line break. Closing
# quotes and the spaces after the end stay with the sentence. An ellipsis is no end: a
# quotation shortened with "..." was shown as three sentences (#45, q1051 of 29 Nov). Passages
# are cut by C2's rule instead (split_sentences), because the library's sections use it too.
_END = re.compile(
    r"""
    (?:
        [।॥]+(?:[ \t]*[0-9०-९]+[ \t]*[।॥]+)?
      | [?!]+
      | (?<![0-9A-Z.])\.(?=["'”’)\]]*\s)
      | \n
    )
    ["'”’)\]]*
    \s*
    """,
    re.VERBOSE,
)


# A full stop that ends a short title, not a sentence: "पं. जयदेव", "डॉ. कृष्णकान्त", "Dr. Sharma"
# (C4.2: nine shown "sentences" were only "पं." or "डॉ."). Only known titles count, so a Hindi
# sentence that ends with "." instead of the danda still ends there.
_ABBREVIATIONS = frozenset(
    {
        # Roman letters, compared in lower case
        "dr", "pt", "pandit", "mr", "mrs", "ms", "prof", "st", "sh", "shri", "smt", "sri",
        "no", "vol",
        # Devanagari: Pandit, Doctor (two spellings), Shri, the late, Professor, edited or
        # Samvat, page, number
        "पं", "डॉ", "डा", "श्री", "स्व", "प्रो", "सं", "पृ", "क्र",
        # the short forms of a reference, as commentaries write them: "ऋ. 1.1.1", "यजु. 40.1",
        # "मं. 1 सू. 1"; and their Roman forms
        "ऋ", "यजु", "य", "साम", "सा", "अथर्व", "अथ", "मं", "सू", "अ",
        "rv", "rig", "yv", "vs", "sv", "av",
    }
)  # fmt: skip
_LAST_WORD = re.compile(r"(\S+)$")


def _ends_abbreviation(text: str, dot: int) -> bool:
    """True when the full stop at `dot` closes a known short title rather than a sentence."""
    if dot == 0 or text[dot] != ".":
        return False
    word = _LAST_WORD.search(text[:dot])
    if word is None:
        return False
    return word.group(1).lower().strip("(\"'“‘") in _ABBREVIATIONS


def split_sentences(text: str) -> tuple[str, ...]:
    """The sentences of a passage, as blocks for the model. `"".join(blocks) == text`.

    The sentence ends are C2's measured rule, as session A ported it for the library
    (`vedic.library.sentences`). Each block runs from its sentence to the next one, so the
    spaces after a sentence stay with it and the blocks join back into the passage."""
    spans = sentence_spans(text)
    if not spans:
        return (text,)
    # Session A's rule also ends a sentence at "पं." or "Dr.": such a span joins the next one,
    # so no block, and no citation, is a title alone (C4.2).
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and _ends_abbreviation(text, merged[-1][1] - 1):
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    spans = merged
    starts = [0, *(start for start, _ in spans[1:])]
    ends = [*starts[1:], len(text)]
    return tuple(text[start:end] for start, end in zip(starts, ends, strict=True))


def documents_for(
    passages: Sequence[Passage], titles: Mapping[str, str] | None = None
) -> tuple[Document, ...]:
    """One document per passage, in the order given. A title names the commentator."""
    titles = titles or {}
    return tuple(
        Document(
            passage_id=passage.passage_id,
            blocks=split_sentences(passage.text),
            title=titles.get(passage.passage_id),
        )
        for passage in passages
    )


def blocks_text(document: Document, citation: CitedBlocks) -> str:
    """The text of the blocks a citation points at, as we sent them."""
    return "".join(document.blocks[citation.block_start : citation.block_end])


def user_message(question: str, language: str, script: str, note: str | None = None) -> str:
    """The changing part of the call. The documents go before it. A `note` from code, such as
    the report-only note (#222), goes after the question."""
    message = (
        f"<reply_language>{language}</reply_language>\n"
        f"<reply_script>{script}</reply_script>\n"
        f"<question>\n{question}\n</question>"
    )
    return f"{message}\n{note}" if note else message


class WriterEvent(BaseModel):
    """A finished sentence of the answer, or the end of the writing with its model call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["sentence", "done"]
    sentence: Sentence | None = None
    reply: Reply | None = None
    not_in_passages: bool = False  # the model said the passages do not answer
    gap_reported: bool = False  # the model said the passages answer only part of it


def _to_contract(citation: CitedBlocks) -> Citation:
    return Citation(
        passage_id=citation.passage_id,
        cited_text=citation.cited_text,
        start_block=citation.block_start,
        end_block=citation.block_end,  # exclusive, as the API gives it
    )


def _tidy(text: str) -> str:
    return text.strip().strip(".।").strip()


class SentenceAssembler:
    """Collects the reply's segments and cuts them into sentences.

    A sentence carries every citation of the segments its text came from. Text arrives in
    segments that do not follow sentence ends, so a sentence is cut only where `_END` finds
    one, or at the end of the reply.
    """

    def __init__(self) -> None:
        self._pieces: list[tuple[str, tuple[CitedBlocks, ...]]] = []
        self.not_in_passages = False
        self.gap_reported = False

    def add(self, text: str, citations: Sequence[CitedBlocks]) -> list[Sentence]:
        self._pieces.append((text, tuple(citations)))
        return self._cut(final=False)

    def finish(self) -> list[Sentence]:
        return self._cut(final=True)

    def _cut(self, *, final: bool) -> list[Sentence]:
        joined = "".join(text for text, _ in self._pieces)
        cuts = [
            match.end()
            for match in _END.finditer(joined)
            if not _ends_abbreviation(joined, match.start())
        ]
        if final:
            cuts.append(len(joined))
        sentences: list[Sentence] = []
        start = 0
        for cut in cuts:
            if cut <= start:
                continue
            text = joined[start:cut].strip()
            # The prompt's two words are signals for code, never text for the user, even
            # when the model glues one to a sentence.
            if NOT_IN_PASSAGES in text:
                self.not_in_passages = True
                text = text.replace(NOT_IN_PASSAGES, "")
            if PARTLY_IN_PASSAGES in text:
                self.gap_reported = True
                text = text.replace(PARTLY_IN_PASSAGES, "")
            if _tidy(text):
                sentences.append(Sentence(text=text.strip(), citations=self._citations(start, cut)))
            start = cut
        self._keep_from(start)
        return sentences

    def _citations(self, start: int, end: int) -> list[Citation]:
        found: list[Citation] = []
        offset = 0
        for text, citations in self._pieces:
            low, high = max(start, offset), min(end, offset + len(text))
            if low < high and text[low - offset : high - offset].strip():
                for citation in map(_to_contract, citations):
                    if citation not in found:
                        found.append(citation)
            offset += len(text)
        return found

    def _keep_from(self, start: int) -> None:
        kept: list[tuple[str, tuple[CitedBlocks, ...]]] = []
        offset = 0
        for text, citations in self._pieces:
            if offset + len(text) > start:
                kept.append((text[max(0, start - offset) :], citations))
            offset += len(text)
        self._pieces = kept


async def write(
    question: str,
    passages: Sequence[Passage],
    *,
    language: str,
    script: str,
    titles: Mapping[str, str] | None = None,
    role: str = ROLE,
    prompt: tuple[str, int] = PROMPT,
    user: str | None = None,
    note: str | None = None,
) -> AsyncIterator[WriterEvent]:
    """Write the answer from these passages only, one sentence at a time, then `done`.

    The deep writer uses the same machinery with its own role, prompt and message. `note` goes
    after the question in the normal writer's message, such as the report-only note (#222).

    If the gateway raises Refused or Truncated at the end, the sentences already given must
    be thrown away by the caller, as the gateway's `stream` says.
    """
    assembler = SentenceAssembler()
    texts: dict[int, list[str]] = {}
    cited: dict[int, list[CitedBlocks]] = {}
    fed = -1  # segments up to this number have gone into the assembler

    def feed_until(segment: int) -> list[Sentence]:
        nonlocal fed
        out: list[Sentence] = []
        for number in range(fed + 1, segment):
            out += assembler.add("".join(texts.pop(number, [])), cited.pop(number, []))
            fed = number
        return out

    documents = documents_for(passages, titles)
    try:
        message = user if user is not None else user_message(question, language, script, note)
        async for event in stream(role, prompt, message, documents=documents):
            if event.kind == "done":
                last = max([fed, *texts, *cited]) + 1
                ready = feed_until(last) + assembler.finish()
                for sentence in ready:
                    yield WriterEvent(kind="sentence", sentence=sentence)
                yield WriterEvent(
                    kind="done",
                    reply=event.reply,
                    not_in_passages=assembler.not_in_passages,
                    gap_reported=assembler.gap_reported,
                )
                return
            # A segment is complete once a later segment begins: its citations may come after.
            for sentence in feed_until(event.segment):
                yield WriterEvent(kind="sentence", sentence=sentence)
            if event.kind == "text":
                texts.setdefault(event.segment, []).append(event.text)
            elif event.citation is not None:
                cited.setdefault(event.segment, []).append(event.citation)
    except Truncated:
        # Cut off: every segment that arrived is complete. Its whole sentences are given,
        # the unfinished last one is thrown away, and the caller sees the cut.
        for sentence in feed_until(max([fed, *texts, *cited]) + 1):
            yield WriterEvent(kind="sentence", sentence=sentence)
        raise
