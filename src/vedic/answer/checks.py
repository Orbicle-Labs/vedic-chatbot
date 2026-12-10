"""The checks on each written sentence, and the decision (ARCHITECTURE 8.3 and 8.4).

All of it is code. A model never decides whether a sentence is shown or whether the reply
is an answer or "not found".
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from vedic.answer.language import language_ok
from vedic.answer.references import WorkNames
from vedic.answer.understand import ReferenceFinder
from vedic.contracts.models import Decision, Passage, Sentence, SentenceChecks, Support
from vedic.core.text import search_key
from vedic.llm import Document

# A sentence the support check found unsupported, or only partly supported, is dropped
# (C2.1). "Not checked" passes: the check has a time limit, and the sentence has passed the
# source and exact-quote checks.
DROPPED_SUPPORT = frozenset({Support.NOT_SUPPORTED, Support.PARTLY})


def check_sentence(
    sentence: Sentence,
    selected: Mapping[str, Passage],
    documents: Mapping[str, Document],
) -> Sentence:
    """The sentence with its source and exact-quote checks filled in.

    Source: every cited passage was in the selected set. Exact quote: every cited text is
    the text of the blocks it points at, as we sent them, and is found word for word in the
    stored passage. A sentence with no citation fails both, so it is never shown.
    """
    id_ok = bool(sentence.citations) and all(
        citation.passage_id in selected for citation in sentence.citations
    )
    span_ok = id_ok and all(
        _exact(citation.cited_text, citation.start_block, citation.end_block, passage, document)
        for citation in sentence.citations
        for passage, document in [
            (selected[citation.passage_id], documents.get(citation.passage_id))
        ]
    )
    checks = SentenceChecks(id_ok=id_ok, span_ok=span_ok, support=sentence.checks.support)
    return sentence.model_copy(update={"checks": checks})


def _exact(
    cited_text: str, start: int, end: int, passage: Passage, document: Document | None
) -> bool:
    if not cited_text.strip() or document is None:
        return False
    if not 0 <= start < end <= len(document.blocks):
        return False
    return "".join(document.blocks[start:end]) == cited_text and cited_text in passage.text


def cites_what_it_names(
    sentence: Sentence, passages: Mapping[str, Passage], find: ReferenceFinder
) -> bool:
    """D-54: a sentence that names a mantra must cite it, or it is dropped.

    A mantra counts as cited when a cited passage is a commentary on it, or when a cited text
    itself names it (a commentator's own cross-reference, quoted). A reference to a hymn is
    cited when one of its mantras is. A reference that resolves to no mantra is not judged
    here: `names_unknown_mantra` drops a sentence that names one mantra the library lacks."""
    named = find(sentence.text)
    groups = named.groups or tuple((mantra_id,) for mantra_id in named.mantra_ids)
    if not any(groups):
        return True
    cited = {
        passages[c.passage_id].mantra_id for c in sentence.citations if c.passage_id in passages
    }
    for citation in sentence.citations:
        cited.update(find(citation.cited_text).mantra_ids)
    return all(cited.intersection(group) for group in groups if group)


def names_unknown_mantra(sentence: Sentence, find: ReferenceFinder) -> bool:
    """Audit 3.2: the sentence names a mantra the library does not hold, such as a number
    the writer made up, alone or beside real ones. Such a reference once passed as if the
    sentence named none. It may stand when a cited text names the same reference itself: the
    commentary's own cross-reference, repeated. A hymn or chapter that resolves to nothing is
    left alone, as the finder cannot tell one that does not exist from one too large to list."""
    named = find(sentence.text).unresolved
    if not named:
        return False
    quoted = {key for c in sentence.citations for key in find(c.cited_text).unresolved}
    return any(key not in quoted for key in named)


# Words at the start of a sentence that point back to a source instead of naming it: he, they,
# there, this commentary, in the same context (C4.2, docs/experiments/attribution.md). A
# word must end there, so "वेद" is not "वे". "उसमें" (in that) joined "इसमें" on 4 Dec: in D's
# judged runs, 6 of the 11 answers with a sentence that opened with it and cited a passage the
# sentence before did not were marked wrong, M2's by_part q1066 among them.
# D's baseline of 4 Dec (regression360, C4.2): 33 of the 40 wrong answers lost at the writer
# gave a view to the wrong commentator after a word the list did not know: "his", "it", "for
# him", "in his", "उसके", and Roman Hindi spelled with w ("wahan", "wahi bhashya"). Replayed
# over the shown sentences, these words touch 38 of the 53 wrong answers and 12 of the 217
# fully right. Words no data showed ("her", "their", "wah") stay out. "its" joined on 4 Dec
# (C4.2 gap 2): in the 8 judged runs of that day it opened a sentence that gave a view to the
# wrong work in 2 wrong answers, and touched no right one. Roman "uske", "uska" and "uski", as
# "उसके" already was, joined on 5 Dec: over the shown sentences of D's three judged full runs
# (baseline-20261204, full360-20261205, full360-v1-20261205) they touch 1 wrong answer (q3039,
# a view given to the commentator named before) and no right one.
_POINTERS = re.compile(
    r"^\W*(?:"
    r"वे|वह|यह|ये|यही|वही|वहीं|उन्होंने|उनके|उनका|उनकी|उनमें|उन्हीं|इन्होंने|वहाँ|वहां|यहाँ|यहां|इसी|उसी|"
    r"इसमें|उसमें|उसके|उसका|उसकी|(?:इस|यह)\s+(?:भाष्य|टीका|अनुवाद)|"
    r"he|she|they|his|its|it|for\s+him|in\s+his|there|here|the\s+same|in\s+the\s+same|"
    r"according\s+to\s+(?:him|her|them)|this\s+(?:commentary|translation|work|bhashya)|"
    r"ve|unke|unka|unki|unhone|uske|uska|uski|"
    r"vahan|vahaan|wahan|wahaan|vahi|wahi|vahin|wahin|yahan|isi|usi|"
    r"(?:us|is)\s+(?:bhashya|tika|anuvad)"
    r")(?![\wऀ-ॿ])",
    re.IGNORECASE,
)
# The same fault when a person is pointed at a little later, after an opening phrase such as
# "in the context of God, he says". It counts only when nothing before the pointing word names
# a work or a view, as "in the invented commentary, they ..." does. In D's judged runs on mini,
# 4 of the 5 such sentences gave a view to the wrong commentator (C4.2, q1005). Roman Hindi
# "wah", "vah", "woh" and "wo" joined on 4 Dec (C4.2 gap 2b, q3072 and q3024).
_PERSONS = re.compile(
    r"(?<![\wऀ-ॿ])(?:"
    r"वे|उन्होंने|उनके|उनका|उनकी|उनमें|उन्हीं|इन्होंने|"
    r"he|she|they|ve|unhone|unke|unka|unki|wah|vah|woh|wo"
    r")(?![\wऀ-ॿ])",
    re.IGNORECASE,
)
_NAMES_A_SOURCE = re.compile(
    r"भाष्य|टीका|अनुवाद|अनुसार|commentar|translat|according|bhashya|anusar", re.IGNORECASE
)
_WORD = re.compile(r"[\wऀ-ॿ]+")
OPENING_WORDS = 6
# Pointing words that point at a commentator or a work, not at a place in it: "he says",
# "this translation". The same work is then the same source, whatever its mantra. In D's runs
# with the check off, 7 of 41 such sentences went on with the same work on another mantra.
_AT_A_PERSON_OR_WORK = re.compile(
    r"^\W*(?:"
    r"वे|उन्होंने|उनके|उनका|उनकी|उनमें|उन्हीं|इन्होंने|उसके|उसका|उसकी|"
    r"(?:इस|इसी|यह|उस|उसी)\s+(?:भाष्य|टीका|अनुवाद)|"
    r"he|she|they|his|its|it|for\s+him|in\s+his|according\s+to\s+(?:him|her|them)|"
    r"this\s+(?:commentary|translation|work|bhashya)|"
    r"ve|unke|unka|unki|unhone|uske|uska|uski|(?:vahi|wahi)\s+bhashya|"
    r"(?:us|usi|is|isi)\s+(?:bhashya|tika|anuvad)"  # Roman "उस भाष्य" (4 Dec, q3042)
    r")(?![\wऀ-ॿ])",
    re.IGNORECASE,
)
# "Further on" (C4.2 gap 2, 4 Dec): "aage kaha gaya hai" gives what follows to the work just
# cited, so it needs the same work, as "this commentary" does. It counts only when the opening
# words name no source, so "next, in the invented commentary ..." may cite another work. In
# the 8 judged runs of 4 Dec it touched 2 wrong answers and no right one.
_FURTHER_ON = re.compile(r"^\W*(?:aage|aagey|आगे)(?![\wऀ-ॿ])", re.IGNORECASE)

# The mend of 10 Dec (`attribution` "mend", C's reading of 27 asks on the server, the lead's
# word of 10 Dec): "the same commentary" or "the same translator" points at a work or its
# author, not at a place, so it needs the same work, not the same mantra too. The asks dropped
# it as a place on another mantra of the same work. A person on another work of the same
# author ("His other translation") is left as it is: the works table names no author, so code
# cannot tell that two works have one.
_THE_SAME_WORK = re.compile(
    r"^\W*(?:in\s+)?the\s+same\s+"
    r"(?:commentary|commentator|translation|translator|author|work|bhashya|bhashyam)"
    r"(?![\wऀ-ॿ])",
    re.IGNORECASE,
)


def _opening(text: str) -> str:
    """The sentence up to the end of its first `OPENING_WORDS` words."""
    words = list(_WORD.finditer(text))[:OPENING_WORDS]
    return text[: words[-1].end()] if words else ""


def _points_later(text: str) -> bool:
    """A person pointed at within the opening words, after a phrase that names no source."""
    opening = _opening(text)
    person = _PERSONS.search(opening)
    return person is not None and not _NAMES_A_SOURCE.search(opening[: person.start()])


def _further_on(text: str) -> bool:
    """The sentence opens with "further on", and its opening words name no source."""
    return bool(_FURTHER_ON.match(text)) and not _NAMES_A_SOURCE.search(_opening(text))


def sources(sentence: Sentence, passages: Mapping[str, Passage]) -> frozenset[tuple[str, str]]:
    """The (work, mantra) pairs a sentence cites: one source each, as a reference counts it."""
    return frozenset(
        (passages[c.passage_id].work_id, passages[c.passage_id].mantra_id)
        for c in sentence.citations
        if c.passage_id in passages
    )


def points_elsewhere(
    sentence: Sentence,
    previous: Sentence,
    passages: Mapping[str, Passage],
    *,
    mend: bool = False,
) -> bool:
    """C4.2: the sentence opens with a pointing word, or points at a person a little later, but
    cites a source the sentence before it did not. Read in order, it would give its view to the
    wrong commentator or mantra. A word that points at a person or a work ("he", "this
    translation") needs only the same work; one that points at a place ("there", "in the same
    context") needs the same work on the same mantra. "Further on" needs the same work.
    `mend` (`attribution` "mend"): "the same commentary" needs only the same work too."""
    text = sentence.text
    later = _points_later(text) or _further_on(text)
    if not (later or _POINTERS.match(text)):
        return False
    if later or _AT_A_PERSON_OR_WORK.match(text) or (mend and _THE_SAME_WORK.match(text)):
        cited = {work for work, _ in sources(sentence, passages)}
        return not cited <= {work for work, _ in sources(previous, passages)}
    return not sources(sentence, passages) <= sources(previous, passages)


# Words of a work's title that name nothing in particular: the Vedas, kinds of work,
# languages, titles of respect. They never tell which work a sentence names. The works table
# gives no author: its titles hold the author's name, in Roman letters.
_GENERIC_WORDS = (
    "commentary commentaries commentator translation translator translated translatedto "
    "bhashya bhashyam bhasya bhasyam bhasha tika anuvad tarjuma vyakhya adhyatmik samhita "
    "sanhita sukta veda vedas vedam vedic rigveda rigved samaveda samveda samved saama "
    "yajur yajurveda yajurved atharva atharvaveda atharvaved based basedon from with holy "
    "english hindi sanskrit bengali marathi gujarati tamil urdu hinglish "
    "swami pandit acharya maharshi maharishi shri saraswati vidya martand martanda "
    "vidyamartanda vidyamartand "
    # Ordinary words, deities and a Rigveda division that titles in the table hold: a sentence
    # may say them without naming the work.
    "ancient hindu hymns collection acollectionof made easy verbatim inspirations parichay "
    "sandesh bhajan darshan yagya praveshika satya mata devi chand arya deep dharma deva "
    "mandal vishvedeva yama yami another"
)
_GENERIC = frozenset(_GENERIC_WORDS.split())
MIN_NAME_LETTERS = 4


def _name_words(text: str, *, capitals: bool = False) -> set[str]:
    """The words of `text` that may name a work, as search keys. With `capitals`, only words
    written with a capital letter, as a name is: "the ancient hymns" names nothing."""
    words = _WORD.findall(text)
    if capitals:
        words = [word for word in words if word[0].isupper()]
    found = (search_key(word) for word in words)
    return {word for word in found if len(word) >= MIN_NAME_LETTERS and word not in _GENERIC}


def named_works(
    text: str, passages: Mapping[str, Passage], works: Mapping[str, WorkNames]
) -> set[str]:
    """The works the writer read that `text` names: by a word of the work's title, such as its
    author's name, written with a capital letter, that the title of no other work the writer
    read holds. A name written in another script than the table's (the table is in Roman
    letters) names nothing: code does not guess a spelling."""
    words: dict[str, set[str]] = {}
    for work_id in {passage.work_id for passage in passages.values()}:
        names = works.get(work_id)
        if names is not None:
            words[work_id] = _name_words(names.title) | _name_words(names.author or "")
    said = _name_words(text, capitals=True)
    named: set[str] = set()
    for work_id, own in words.items():
        others = set().union(*(o for w, o in words.items() if w != work_id))
        if said & (own - others):
            named.add(work_id)
    return named


def borrowed(
    sentence: Sentence,
    following: Sentence,
    passages: Mapping[str, Passage],
    works: Mapping[str, WorkNames],
) -> Sentence | None:
    """The mend of 10 Dec: a sentence with no citation that names a work, followed by a
    sentence that cites passages of that work only, takes those citations. The writer often
    opens a commentator's part so ("X's commentary explains ...") and cites in the next
    sentence; code dropped the first as uncited, and the "he says" after it then pointed at
    nothing shown (29 of the 56 attribution drops in the 27 asks, and 16 more compared with
    another commentator's sentence). The sentence borrowed from is not changed. With its
    citations the sentence gets every check, its own support check too, so it is shown only
    when the cited passages bear it. None: nothing is borrowed, because the sentence cites
    something, the next cites nothing or a passage the writer did not read, the next cites
    more than one work, or the sentence names no work the code is sure of, another work, or
    more than one."""
    if sentence.citations or not following.citations:
        return None
    if any(c.passage_id not in passages for c in following.citations):
        return None
    cited = {passages[c.passage_id].work_id for c in following.citations}
    if len(cited) != 1 or named_works(sentence.text, passages, works) != cited:
        return None
    return sentence.model_copy(update={"citations": list(following.citations)})


@dataclass(frozen=True)
class SentenceRules:
    """The code checks of a written sentence, in the order they drop it, and what they need
    beside the sentence. The normal and the deep path share them."""

    script: str
    passages: Mapping[str, Passage]  # what the writer read
    find: ReferenceFinder
    # Audit 3.1: a sentence the support check gave no verdict (time-out, failure, a verdict
    # left out) is dropped as "unchecked". False keeps D-57: it is shown as not checked.
    withhold_unchecked: bool = False
    # The mend of 10 Dec (`attribution` "mend"): the wording fix of `points_elsewhere`. False,
    # the default: the check as before.
    mend: bool = False

    def dropped_by(
        self, sentence: Sentence, previous: Sentence | None = None, *, judged: bool = True
    ) -> str | None:
        """The first check the sentence fails, or None when it may be shown. `previous` is the
        sentence shown just before it, for the attribution check; None skips that check.
        `judged` False asks before the support check: its verdict is not judged yet, so a
        sentence is not withheld for having none, and is sent to be checked."""
        checks = sentence.checks
        if not checks.id_ok:
            return "source"
        if not checks.span_ok:
            return "quote"
        if not language_ok(sentence, self.script):
            return "language"
        if names_unknown_mantra(sentence, self.find):
            return "unknown_mantra"
        if not cites_what_it_names(sentence, self.passages, self.find):
            return "uncited_mantra"
        if previous is not None and points_elsewhere(
            sentence, previous, self.passages, mend=self.mend
        ):
            return "attribution"
        if not judged:
            return None
        if checks.support in DROPPED_SUPPORT:
            return "support"
        if self.withhold_unchecked and checks.support is Support.NOT_CHECKED:
            return "unchecked"
        return None


def passes(sentence: Sentence) -> bool:
    """A sentence is shown only when every check it has so far passed."""
    checks = sentence.checks
    return checks.id_ok and checks.span_ok and checks.support not in DROPPED_SUPPORT


class Outcome(BaseModel):
    """The decision, and the sentences that are shown."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: Decision
    kept: tuple[Sentence, ...]
    dropped: int


def decide(
    *,
    can_answer: bool,
    sentences: Sequence[Sentence],
    gap_reported: bool = False,
    also: Callable[[Sentence], bool] = lambda sentence: True,
) -> Outcome:
    """The decision table of ARCHITECTURE 8.4, in code.

    - The selector says the pool cannot answer: not found.
    - No sentence survives the checks: not found.
    - More than half the sentences were dropped: partial.
    - The writer reported a part it could not answer, and something survived: partial.
    - Otherwise: answered.

    `also` is a further code rule a kept sentence must pass, such as the language check.
    """
    if not can_answer:
        return Outcome(decision=Decision.DECLINED, kept=(), dropped=len(sentences))
    kept = tuple(sentence for sentence in sentences if passes(sentence) and also(sentence))
    dropped = len(sentences) - len(kept)
    if not kept:
        return Outcome(decision=Decision.DECLINED, kept=(), dropped=dropped)
    if dropped * 2 > len(sentences) or gap_reported:
        return Outcome(decision=Decision.PARTIAL, kept=kept, dropped=dropped)
    return Outcome(decision=Decision.ANSWERED, kept=kept, dropped=dropped)
