"""The injection filter's kept scores (#38, #435). Invented texts and scores only."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from vedic.guard.content import Verdict
from vedic.knowledge.for_search import SetForSearch
from vedic.search.guard_scores import (
    ScoreStore,
    judge,
    score_missing,
    text_key,
    unit_key,
    unscored,
)
from vedic.search.sets_cards import SearchUnit, question_units

FINGER = "prompt-guard-test-0123abcd"


def _units() -> list[SearchUnit]:
    sets = [
        SetForSearch(set_id="s1", mantra_id="rv/1/1/1", passage_id="p1",
                     question_hi="नदी किसे कहते हैं?", question_en="Who is the river called?"),
        SetForSearch(set_id="s2", mantra_id="rv/1/1/2", passage_id="p2",
                     question_hi="पहाड़ कहाँ है?", question_en="Where is the hill?"),
    ]  # fmt: skip
    return question_units(sets)


def test_the_key_is_the_sha256_of_the_exact_text() -> None:
    assert text_key("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert text_key("abc ") != text_key("abc")


def test_a_card_key_holds_its_title_above_its_text() -> None:
    card = SearchUnit("card", "c1", "yv/40/1", None, "en", "a gist", "Yajurveda 40.1, study card")
    assert unit_key(card) == text_key("Yajurveda 40.1, study card\na gist")


def test_scores_are_kept_and_read_again_at_full_precision(tmp_path: Path) -> None:
    store = ScoreStore(tmp_path, FINGER)
    assert store.add({text_key("one"): 0.1234567890123456, text_key("two"): 0.75}) == 2
    again = ScoreStore(tmp_path, FINGER)
    assert len(again) == 2 and again.get(text_key("one")) == 0.1234567890123456
    assert again.path.name == f"{FINGER}.jsonl"


def test_a_kept_score_is_never_written_again(tmp_path: Path) -> None:
    store = ScoreStore(tmp_path, FINGER)
    store.add({text_key("one"): 0.2})
    assert store.add({text_key("one"): 0.9}) == 0
    assert ScoreStore(tmp_path, FINGER).get(text_key("one")) == 0.2
    assert len(store.path.read_text(encoding="utf-8").splitlines()) == 1


def test_another_fingerprint_finds_no_score(tmp_path: Path) -> None:
    ScoreStore(tmp_path, FINGER).add({text_key("one"): 0.2})
    assert len(ScoreStore(tmp_path, "prompt-guard-test-ffff")) == 0


def test_the_store_holds_no_text_and_no_threshold(tmp_path: Path) -> None:
    store = ScoreStore(tmp_path, FINGER)
    store.add({text_key("Who is the river called?"): 0.3})
    row = json.loads(store.path.read_text(encoding="utf-8"))
    assert set(row) == {"text_sha256", "score"}
    assert "river" not in store.path.read_text(encoding="utf-8")


def test_a_last_line_cut_by_a_stop_is_dropped_and_its_text_scored_again(tmp_path: Path) -> None:
    store = ScoreStore(tmp_path, FINGER)
    store.add({text_key("one"): 0.2})
    with store.path.open("a", encoding="utf-8") as out:
        out.write('{"text_sha256": "' + text_key("two")[:20])  # a write the stop cut
    again = ScoreStore(tmp_path, FINGER)
    assert again.dropped_bytes > 0 and len(again) == 1
    again.add({text_key("two"): 0.4})  # appended on a clean line
    assert len(ScoreStore(tmp_path, FINGER)) == 2


def test_a_broken_line_inside_the_store_stops_the_read(tmp_path: Path) -> None:
    store = ScoreStore(tmp_path, FINGER)
    store.add({text_key("one"): 0.2})
    with store.path.open("a", encoding="utf-8") as out:
        out.write("not json\n")
    with pytest.raises(ValueError, match="line 2 is broken"):
        ScoreStore(tmp_path, FINGER)


@pytest.mark.parametrize("score", [-0.1, 1.5, float("nan"), True, "0.5"])
def test_a_score_outside_0_to_1_or_not_a_number_is_refused(tmp_path: Path, score: object) -> None:
    with pytest.raises(ValueError):
        ScoreStore(tmp_path, FINGER).add({text_key("one"): score})  # type: ignore[dict-item]


def test_a_fingerprint_that_is_not_a_file_name_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="fingerprint"):
        ScoreStore(tmp_path, "../elsewhere")


def test_judge_leaves_a_whole_set_out_at_or_above_the_threshold() -> None:
    units = _units()
    scores = {unit_key(u): 0.01 for u in units}
    scores[unit_key(units[1])] = 0.7  # s1's English question, exactly at the threshold
    guarded = judge(units, scores, 0.7)
    assert guarded.unsafe == frozenset({"s1"}) and guarded.not_checked == 0
    assert [(u.unit_id, u.lang) for u in guarded.kept] == [("s2", "hi"), ("s2", "en")]


def test_judge_applies_the_threshold_of_the_day_to_the_same_scores() -> None:
    units = _units()
    scores = {unit_key(u): 0.5 for u in units}
    assert len(judge(units, scores, 0.7).kept) == 4
    assert judge(units, scores, 0.5).unsafe == frozenset({"s1", "s2"})


def test_judge_counts_a_text_with_no_kept_score_as_not_checked() -> None:
    units = _units()
    scores = {unit_key(u): 0.01 for u in units[1:]}
    guarded = judge(units, scores, 0.7)
    assert guarded.failures == {"no kept score": 1} and not guarded.unsafe


def test_unscored_names_each_missing_text_once(tmp_path: Path) -> None:
    units = _units()
    twin = SearchUnit("question", "s3", "rv/1/1/3", "p3", "en", units[1].text)
    store = ScoreStore(tmp_path, FINGER)
    store.add({unit_key(units[0]): 0.1})
    missing = unscored([*units, twin], store)
    assert list(missing) == [unit_key(u) for u in units[1:]]
    assert missing[unit_key(twin)].unit_id == "s1"  # the first unit that holds the text


class _Scorer:
    """A filter on chunks: 0.9 for a text with "hill", a failure for one with `fails`, else 0.01.
    It can stop dead on a given call, as a killed process would."""

    def __init__(self, *, fails: str = "no such word", dies_on_call: int = 0) -> None:
        self.fails = fails
        self.dies_on_call = dies_on_call
        self.calls: list[list[str]] = []

    async def __call__(self, units: Sequence[SearchUnit]) -> list[Verdict]:
        self.calls.append([unit.text for unit in units])
        if len(self.calls) == self.dies_on_call:
            raise RuntimeError("stopped")
        verdicts = []
        for unit in units:
            if self.fails in unit.text:
                verdicts.append(Verdict(outcome="not_checked", guard="fake", reason="failed"))
            else:
                score = 0.9 if "hill" in unit.text else 0.01
                verdicts.append(Verdict(outcome="safe", guard="fake", reason="", score=score))
        return verdicts


def test_scoring_keeps_every_score_and_a_second_pass_scores_nothing(tmp_path: Path) -> None:
    units = _units()
    store = ScoreStore(tmp_path, FINGER)
    first = asyncio.run(score_missing(units, store, _Scorer(), chunk=3))
    assert (first.texts, first.kept_before, first.scored, first.not_checked) == (4, 0, 4, 0)
    scorer = _Scorer()
    second = asyncio.run(score_missing(units, ScoreStore(tmp_path, FINGER), scorer))
    assert (second.kept_before, second.scored) == (4, 0) and scorer.calls == []
    assert judge(units, ScoreStore(tmp_path, FINGER).scores(), 0.7).unsafe == frozenset({"s2"})


def test_a_stop_keeps_the_chunks_already_scored_and_a_restart_does_the_rest(
    tmp_path: Path,
) -> None:
    units = _units()
    with pytest.raises(RuntimeError, match="stopped"):
        asyncio.run(score_missing(units, ScoreStore(tmp_path, FINGER), _Scorer(dies_on_call=2),
                                  chunk=1))  # fmt: skip
    assert len(ScoreStore(tmp_path, FINGER)) == 1
    scorer = _Scorer()
    run = asyncio.run(score_missing(units, ScoreStore(tmp_path, FINGER), scorer, chunk=2))
    assert (run.kept_before, run.scored) == (1, 3) and sum(map(len, scorer.calls)) == 3


def test_a_text_the_filter_could_not_score_is_counted_and_not_kept(tmp_path: Path) -> None:
    units = _units()
    store = ScoreStore(tmp_path, FINGER)
    run = asyncio.run(score_missing(units, store, _Scorer(fails="river"), chunk=2))
    assert run.failures == {"failed": 1} and run.scored == 3
    assert unit_key(units[1]) not in ScoreStore(tmp_path, FINGER)  # scored again next time


def test_a_text_held_by_two_units_is_scored_once(tmp_path: Path) -> None:
    units = _units()
    twin = SearchUnit("question", "s3", "rv/1/1/3", "p3", "en", units[1].text)
    scorer = _Scorer()
    run = asyncio.run(score_missing([*units, twin], ScoreStore(tmp_path, FINGER), scorer))
    assert run.texts == 4 and sum(map(len, scorer.calls)) == 4


def test_a_filter_that_answers_the_wrong_count_stops_the_scoring(tmp_path: Path) -> None:
    async def short(units: Sequence[SearchUnit]) -> list[Verdict]:
        return [Verdict(outcome="safe", guard="fake", reason="", score=0.1)]

    with pytest.raises(ValueError, match="1 verdicts for 4 texts"):
        asyncio.run(score_missing(_units(), ScoreStore(tmp_path, FINGER), short))


def test_progress_is_told_the_texts_done_after_each_chunk(tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []
    asyncio.run(score_missing(_units(), ScoreStore(tmp_path, FINGER), _Scorer(), chunk=3,
                              progress=lambda done, todo: seen.append((done, todo))))  # fmt: skip
    assert seen == [(3, 4), (4, 4)]
