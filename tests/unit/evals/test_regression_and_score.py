"""The regression set's mapping to new IDs, and the scorer ported from C2. Invented rows only,
except where a test reads the committed question files, which hold IDs and AI-written questions."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from vedic.evals.regression import (
    C2_FILE,
    MAPPED_FILE,
    RegressionQuestion,
    load_questions,
    map_file,
    map_row,
)
from vedic.evals.score import Ranked, first_rank, measures, score_run


def c2_row(**changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "qid": "q1",
        "group": "en",
        "question": "An invented question?",
        "gold_chunk_id": "abc123",
        "record_id": "rig.InventedWorkEnglish#12",
        "verse_id": "rig/1/2/3",
        "char_start": 0,
        "char_end": 40,
        "chunk_lang": "en",
        "q_lang": "en",
        "style": "direct",
        "verse_group": "rig/1/2/3",
        "collection": "rig",
        "author_id": "InventedWorkEnglish",
        "gen_model": "model-h",
    }
    row.update(changes)
    return row


# ---------------------------------------------------------------- mapping


def test_a_c2_row_gets_the_new_mantra_and_record_ids() -> None:
    question = map_row(c2_row())
    assert question.mantra_id == "rig/1/2/3"
    assert question.work_id == "InventedWorkEnglish"
    assert question.record_id == "InventedWorkEnglish|rig/1/2/3|1"
    assert question.occurrence_checked is False  # only session A's tables can confirm the 1
    assert (question.c2_record_id, question.c2_chunk_id) == ("rig.InventedWorkEnglish#12", "abc123")


def test_a_work_across_vedas_keeps_its_work_id() -> None:
    row = c2_row(
        record_id="multi.InventedWorkEnglish#5", collection="atharva", verse_id="atharva/1/2/3"
    )
    assert map_row(row | {"verse_group": "atharva/1/2/3"}).record_id.startswith(
        "InventedWorkEnglish|"
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"record_id": "rig.AnotherWork#12"},  # the record belongs to another work
        {"char_start": 40, "char_end": 40},  # an empty span
        {"verse_id": "rig/1/2"},  # a Rigveda mantra has three parts
        {"verse_group": "veda/1"},  # not a mantra ID
    ],
)
def test_a_row_that_does_not_fit_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises((ValueError, ValidationError)):
        map_row(c2_row(**changes))


def test_the_committed_file_is_exactly_the_mapping_of_the_c2_file(tmp_path: Path) -> None:
    fresh = tmp_path / "regression360.jsonl"
    assert map_file(C2_FILE, fresh) == 360
    assert fresh.read_text(encoding="utf-8") == MAPPED_FILE.read_text(encoding="utf-8")
    questions = load_questions()
    assert len({q.qid for q in questions}) == 360
    assert {q.group for q in questions} == {"hi", "en", "hi_roman", "sa_quote"}


# ---------------------------------------------------------------- scoring


def question(
    qid: str, mantra: str, group: str = "en", twin: str | None = None
) -> RegressionQuestion:
    return map_row(c2_row(qid=qid, group=group, verse_id=mantra, verse_group=twin or mantra))


def hit(mantra: str, work: str = "InventedWorkEnglish") -> Ranked:
    return Ranked(mantra_id=mantra, record_id=f"{work}|{mantra}|1")


def test_the_mantra_level_counts_a_twin_and_the_record_level_does_not() -> None:
    q = question("q1", "rig/1/2/3", twin="rig/1/2/3")
    results = [hit("sama/10"), hit("rig/1/2/3", work="OtherWork"), hit("rig/1/2/3")]
    twins = {"sama/10": "rig/1/2/3"}  # the same mantra text in the Samaveda
    assert first_rank(q, results, "mantra", twins) == 1
    assert first_rank(q, results, "record", twins) == 3
    assert first_rank(q, [], "mantra", twins) is None


def test_the_measures_follow_c2() -> None:
    values = measures([1, 3, None, 12])
    assert values["recall_5"] == 0.5
    assert values["recall_10"] == 0.5
    assert values["recall_20"] == 0.75
    assert values["mrr_10"] == pytest.approx((1 + 1 / 3) / 4)
    assert values["ndcg_10"] == pytest.approx((1 + 1 / math.log2(4)) / 4)
    with pytest.raises(ValueError):
        measures([])


def test_scores_come_per_group_and_all_leaves_out_real_questions() -> None:
    questions = [
        question("q1", "rig/1/1/1", group="en"),
        question("q2", "rig/1/1/2", group="hi"),
        question("q3", "rig/1/1/3", group="real"),
    ]
    ranked = {"q1": [hit("rig/1/1/1")], "q3": [hit("rig/1/1/3")]}  # q2 has no results: a miss
    rows = {(row.group, row.level): row for row in score_run(questions, ranked)}
    assert rows[("all", "mantra")].n == 2
    assert rows[("all", "mantra")].recall_10 == 0.5
    assert rows[("real", "record")].recall_10 == 1.0
    assert rows[("hi", "mantra")].recall_10 == 0.0
