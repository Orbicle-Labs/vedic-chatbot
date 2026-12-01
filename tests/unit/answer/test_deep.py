"""The deep path's helpers for the gap round (C3.4). Invented text only."""

from __future__ import annotations

from vedic.answer.checks import SentenceRules
from vedic.answer.collect import Collected
from vedic.answer.deep import PartSentence, Written, next_mantras, renumbered
from vedic.answer.pipeline import _missing_parts
from vedic.answer.understand import no_references
from vedic.contracts.models import Citation, Passage, Sentence, SentenceChecks, Support

P = Passage(
    passage_id="p1", record_id="r", mantra_id="rig/1/1/1", work_id="w", lang="en", text="A text."
)
RULES = SentenceRules(script="Latn", passages={"p1": P}, find=no_references)


def sentence(ok: bool) -> Sentence:
    citation = Citation(passage_id="p1", cited_text="A text.", start_block=0, end_block=1)
    support = Support.SUPPORTED if ok else Support.NOT_SUPPORTED
    checks = SentenceChecks(id_ok=True, span_ok=True, support=support)
    return Sentence(text="An invented point.", citations=[citation], checks=checks)


def test_a_part_with_nothing_left_to_show_is_a_gap() -> None:
    written = [
        PartSentence(part=1, sentence=sentence(True)),
        PartSentence(part=2, sentence=sentence(False)),
    ]
    assert _missing_parts(written, RULES, 3, attributing=True) == [2, 3]


def test_the_gap_round_takes_each_missing_parts_next_mantras_not_read_yet() -> None:
    collected = Collected(rankings=(("a/1", "a/2", "a/3"), ("b/1", "a/2", "b/2", "b/3")), works={})
    assert next_mantras(collected, [2], {"b/1"}, per_part=2) == ["a/2", "b/2"]
    assert next_mantras(collected, [1, 2], {"a/1", "b/1"}, per_part=1) == ["a/2", "b/2"]
    assert next_mantras(collected, [5], set()) == []  # a part with no search of its own


def test_the_gap_rounds_parts_get_their_numbers_in_the_whole_answer() -> None:
    again = Written(
        sentences=(
            PartSentence(part=1, sentence=sentence(True)),
            PartSentence(part=2, sentence=sentence(True)),
            PartSentence(part=7, sentence=sentence(True)),  # out of range: the last part
        )
    )
    assert [w.part for w in renumbered(again, [2, 4]).sentences] == [2, 4, 4]
