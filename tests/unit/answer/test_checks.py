"""The sentence checks, the decision table and the fixed replies. Invented text only."""

from __future__ import annotations

import pytest

from vedic.answer.checks import check_sentence, decide, passes
from vedic.answer.replies import fixed_reply
from vedic.answer.writer import documents_for
from vedic.contracts.models import (
    Citation,
    Decision,
    Passage,
    Sentence,
    SentenceChecks,
    Support,
)

TEXT = "दीपक सदा जलता है। वह मार्ग दिखाता है।"
PASSAGE = Passage(
    passage_id="p1", record_id="r", mantra_id="rig/1/1/1", work_id="w", lang="hi", text=TEXT
)
SELECTED = {"p1": PASSAGE}
DOCUMENTS = {doc.passage_id: doc for doc in documents_for([PASSAGE])}


def cited(
    passage_id: str = "p1", text: str = "वह मार्ग दिखाता है।", start: int = 1, end: int = 2
) -> Sentence:
    citation = Citation(passage_id=passage_id, cited_text=text, start_block=start, end_block=end)
    return Sentence(text="It shows the way.", citations=[citation])


def checked(sentence: Sentence) -> Sentence:
    return check_sentence(sentence, SELECTED, DOCUMENTS)


def test_a_sentence_citing_the_selected_passage_word_for_word_passes() -> None:
    result = checked(cited())
    assert result.checks.id_ok and result.checks.span_ok
    assert passes(result)


def test_a_citation_of_a_passage_that_was_not_selected_fails_the_source_check() -> None:
    result = checked(cited(passage_id="p9"))
    assert not result.checks.id_ok
    assert not passes(result)


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("वह मार्ग दिखाता हैं।", 1, 2),  # one letter differs
        ("वह मार्ग दिखाता है।", 0, 1),  # the text of another block
        ("वह मार्ग दिखाता है।", 1, 3),  # a block range past the end
        ("   ", 1, 2),  # nothing quoted
    ],
)
def test_a_quote_that_is_not_the_stored_text_is_dropped(text: str, start: int, end: int) -> None:
    result = checked(cited(text=text, start=start, end=end))
    assert result.checks.id_ok
    assert not result.checks.span_ok
    assert not passes(result)


def test_a_sentence_without_a_citation_has_no_source_and_is_dropped() -> None:
    result = checked(Sentence(text="A claim with no source."))
    assert not result.checks.id_ok
    assert not passes(result)


def test_an_unsupported_sentence_is_dropped_and_an_unchecked_one_is_not() -> None:
    good = checked(cited())
    unsupported = good.model_copy(
        update={"checks": SentenceChecks(id_ok=True, span_ok=True, support=Support.NOT_SUPPORTED)}
    )
    assert passes(good)  # support not checked yet
    assert not passes(unsupported)


def sentences(good: int, bad: int) -> list[Sentence]:
    return [checked(cited())] * good + [checked(Sentence(text="No source."))] * bad


@pytest.mark.parametrize(
    ("can_answer", "good", "bad", "gap", "decision"),
    [
        (False, 3, 0, False, Decision.DECLINED),  # the selector says the pool cannot answer
        (True, 0, 2, False, Decision.DECLINED),  # nothing survives
        (True, 0, 0, False, Decision.DECLINED),  # nothing written
        (True, 1, 2, False, Decision.PARTIAL),  # more than half dropped
        (True, 2, 2, False, Decision.ANSWERED),  # exactly half is not more than half
        (True, 3, 0, True, Decision.PARTIAL),  # the writer reported a gap
        (True, 3, 1, False, Decision.ANSWERED),
    ],
)
def test_the_decision_follows_the_table(
    can_answer: bool, good: int, bad: int, gap: bool, decision: Decision
) -> None:
    outcome = decide(can_answer=can_answer, sentences=sentences(good, bad), gap_reported=gap)
    assert outcome.decision is decision
    assert all(passes(sentence) for sentence in outcome.kept)
    if decision is Decision.DECLINED:
        assert outcome.kept == ()


def test_fixed_replies_follow_language_and_script() -> None:
    assert fixed_reply("not_found", "en", "Latn").startswith("The commentaries")
    assert fixed_reply("not_found", "hi", "Deva").endswith("।")
    assert fixed_reply("not_found", "hi", "Latn").isascii()
    assert fixed_reply("not_found", "gu", "Gujr") == fixed_reply("not_found", "en", "Latn")
