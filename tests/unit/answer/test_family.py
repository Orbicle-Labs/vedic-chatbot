"""Father and children (D-56): after the selector, the writer reads the selected passages'
brothers too, nearest first, within a limit. Invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.family import DEFAULT_FAMILY, DEFAULT_MAX_CHARS, ReadSettings, with_family
from vedic.answer.pipeline import Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Decision, Passage, Selection, Understanding
from vedic.llm.testing import register_reply, temp_gateway


def piece(record: str, n: int, *, chars: int = 100, mantra: str = "rig/1/1/1") -> Passage:
    work = record.split("|")[0]
    text = f"Invented piece {n} of {record}. ".ljust(chars, "x")
    return Passage(
        passage_id=f"{record}#{n}",
        record_id=record,
        mantra_id=mantra,
        work_id=work,
        lang="en",
        text=text,
    )


RECORD = [piece("wa|r1", n) for n in range(1, 6)]  # five brothers of 100 characters each
OTHER = [piece("wb|r1", n) for n in range(1, 4)]  # another commentator on the same mantra


def ids(passages: Sequence[Passage]) -> list[str]:
    return [p.passage_id for p in passages]


def test_a_selected_middle_passage_brings_its_brothers_in_order_and_stops_at_the_limit() -> None:
    read = with_family([RECORD[2]], RECORD, max_chars=350)
    # 100 for the selected piece, 100 each for its two neighbours; the next ring does not fit.
    assert ids(read) == ["wa|r1#2", "wa|r1#3", "wa|r1#4"]


def test_the_whole_record_is_read_when_it_fits() -> None:
    read = with_family([RECORD[3]], RECORD, max_chars=DEFAULT_MAX_CHARS)
    assert ids(read) == ids(RECORD)


def test_a_brother_that_does_not_fit_closes_its_side_so_nothing_farther_is_read() -> None:
    record = [piece("wa|r2", 1), piece("wa|r2", 2, chars=400), piece("wa|r2", 3), piece("wa|r2", 4)]
    read = with_family([record[2]], record, max_chars=350)
    # Left: the long piece 2 does not fit, so piece 1 beyond it is not read. Right: piece 4.
    assert ids(read) == ["wa|r2#3", "wa|r2#4"]


def test_every_selected_passage_gets_its_near_brothers_before_any_gets_far_ones() -> None:
    long_record = [piece("wa|r3", n) for n in range(1, 8)]
    read = with_family([long_record[0], RECORD[4]], [*RECORD, *long_record], max_chars=400)
    # Ring 1: one brother each (the other sides end), 400 in all. Ring 2 does not fit.
    assert ids(read) == ["wa|r3#1", "wa|r3#2", "wa|r1#4", "wa|r1#5"]


def test_the_selected_passages_are_always_read_whatever_the_limit() -> None:
    read = with_family([RECORD[0], RECORD[4]], RECORD, max_chars=50)
    assert ids(read) == ["wa|r1#1", "wa|r1#5"]


def test_families_come_in_the_order_of_their_first_selected_passage() -> None:
    read = with_family([OTHER[0], RECORD[0]], [*RECORD, *OTHER], max_chars=DEFAULT_MAX_CHARS)
    assert ids(read) == [*ids(OTHER), *ids(RECORD)]


def test_family_mantra_reads_the_record_first_then_the_other_commentators() -> None:
    library = [*RECORD, *OTHER]
    whole = with_family([RECORD[4]], library, family="mantra", max_chars=DEFAULT_MAX_CHARS)
    assert ids(whole) == ids(library)
    # With room for the record only, no other commentator is read.
    record_only = with_family([RECORD[4]], library, family="mantra", max_chars=500)
    assert ids(record_only) == ids(RECORD)
    # Family record never reads the other commentator.
    assert ids(with_family([RECORD[4]], library, max_chars=DEFAULT_MAX_CHARS)) == ids(RECORD)


def test_a_selected_passage_missing_from_the_library_is_read_alone() -> None:
    stray = piece("wc|r9", 1)
    read = with_family([stray, RECORD[0]], RECORD, max_chars=150)
    assert ids(read) == ["wc|r9#1", "wa|r1#1"]


def test_the_read_settings_come_from_the_pipeline_file_or_the_defaults() -> None:
    defaults = ReadSettings(DEFAULT_FAMILY, DEFAULT_MAX_CHARS)
    assert ReadSettings.from_pipeline({"pool": {}}) == defaults
    assert ReadSettings.from_pipeline({"family": {"scope": "mantra", "max_chars": 9000}}) == (
        ReadSettings("mantra", 9000)
    )
    with pytest.raises(ValueError, match="scope"):
        ReadSettings.from_pipeline({"family": {"scope": "work"}})
    with pytest.raises(ValueError, match="max_chars"):
        ReadSettings.from_pipeline({"family": {"max_chars": 0}})


def test_the_pipeline_file_holds_valid_read_settings() -> None:
    ReadSettings.from_pipeline()  # config/pipeline.yaml, with or without its `family` block


# The pipeline: a sentence that cites a brother the selector did not pick passes every check.

QUESTION = "Why is the invented lamp kept burning?"
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


class OneRecordLibrary:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [p for p in RECORD if p.mantra_id in mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=RECORD[2], fused_score=1.0)]


class Selector:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        return Selection(passage_ids=["wa|r1#3"], can_answer=True)


def works(work_ids: Sequence[str]) -> dict[str, WorkNames]:
    return {w: WORKS[w] for w in work_ids if w in WORKS}


async def test_the_writer_reads_the_family_and_a_sentence_citing_a_brother_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = with_family([RECORD[2]], RECORD, max_chars=350)
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    out = UnderstandOut(
        route="specific",
        user_language="en",
        standalone_question=QUESTION,
        devanagari="",
        english=QUESTION,
        sanskrit_terms=[],
        commentators=[],
        word_asked=None,
        clarify_question=None,
        clarify_options=[],
    )
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=out.model_dump_json(),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(read, document_titles(read, WORKS)),
        segments=[("The piece before says so", [("wa|r1#2", 0, 1)]), (".", [])],
    )
    services = Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=OneRecordLibrary(),
        read=ReadSettings(max_chars=350),
    )
    events = [e async for e in answer_question(QUESTION, request_id="r", services=services)]
    shown = [e.sentence for e in events if e.sentence is not None]
    assert len(shown) == 1
    assert shown[0].checks.id_ok and shown[0].checks.span_ok
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.record is not None
    assert done.record.selected_ids == ("wa|r1#3",)
    assert done.record.read_ids == ("wa|r1#2", "wa|r1#3", "wa|r1#4")
    assert "read" in done.record.stage_ms
