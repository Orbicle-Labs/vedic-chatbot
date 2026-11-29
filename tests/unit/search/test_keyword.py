"""Keyword indexes and their routing by script, on invented passages."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.search.keyword import (
    KeywordIndex,
    KeywordPassageArm,
    PassageRow,
    build_indexes,
    load_indexes,
    split_by_script,
)

ROWS = [
    PassageRow("p01", "rig/1/1/1", "hi", "नदी के किनारे एक पुराना पेड़ है।"),
    PassageRow("p02", "rig/1/1/2", "sa", "जलधी नभसू वनसू गिरधरू"),
    PassageRow("p03", "rig/1/1/3", "hi", "पर्वत ऊँचा है और नदी बहती है।"),
    PassageRow("p04", "rig/1/1/1", "en", "The river flows past an old tree by the bank."),
    PassageRow("p05", "rig/1/1/2", "en", "A mountain stands high above the valley."),
    PassageRow("p06", "yajur/40/1", "en", "Morning light falls on the courtyard."),
    PassageRow("p07", "rig/1/1/3", "gu", "નદી વહે છે"),
]


def understanding(
    original: str, devanagari: str | None = None, english: str | None = None
) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi",
        user_script="Deva",
        standalone_question=original,
        forms=QuestionForms(original=original, devanagari=devanagari, english=english),
    )


@pytest.fixture(scope="module")
def indexes() -> dict[str, KeywordIndex]:
    return {"deva": KeywordIndex.build(ROWS, "deva"), "latn": KeywordIndex.build(ROWS, "latn")}


class SpyIndex:
    """Wraps an index and remembers every query it was asked."""

    def __init__(self, index: KeywordIndex) -> None:
        self.index = index
        self.queries: list[list[str]] = []

    def search(self, words: list[str], k: int) -> object:
        self.queries.append(list(words))
        return self.index.search(words, k)


# ---------------------------------------------------------------- routing


def test_a_devanagari_text_has_only_a_devanagari_side() -> None:
    assert split_by_script("नदी कहाँ बहती है?") == {"deva": ["नदी", "कहाँ", "बहती", "है"]}


def test_a_latin_text_has_only_a_latin_side() -> None:
    assert split_by_script("Where does the River flow?") == {
        "latn": ["where", "does", "the", "river", "flow"]
    }


def test_a_mixed_text_searches_each_index_with_its_own_words() -> None:
    assert split_by_script("What does नदी mean here?") == {
        "deva": ["नदी"],
        "latn": ["what", "does", "mean", "here"],
    }


def test_digits_join_every_side_that_has_words() -> None:
    assert split_by_script("मंत्र 12 river") == {"deva": ["मंत्र", "12"], "latn": ["river", "12"]}
    assert split_by_script("12 34") == {}


def test_words_in_other_scripts_search_nothing() -> None:
    assert split_by_script("નદી નદી river") == {"latn": ["river"]}


def test_iast_letters_count_as_latin() -> None:
    assert split_by_script("ṛgveda agni") == {"latn": ["ṛgveda", "agni"]}


def test_a_devanagari_form_never_searches_the_english_index(
    indexes: dict[str, KeywordIndex],
) -> None:
    deva, latn = SpyIndex(indexes["deva"]), SpyIndex(indexes["latn"])
    arm = KeywordPassageArm({"deva": deva, "latn": latn})  # type: ignore[dict-item]
    forms = ["नदी कहाँ बहती है?", "पर्वत ऊँचा है १२", "ऋग्वेद 1.1.1 में नदी"]
    for form in forms:
        asyncio.run(arm.search(understanding(form, devanagari=form), k=5))
    assert latn.queries == []
    assert len(deva.queries) == len(forms)


def test_a_question_reaches_both_indexes_through_its_forms(
    indexes: dict[str, KeywordIndex],
) -> None:
    deva, latn = SpyIndex(indexes["deva"]), SpyIndex(indexes["latn"])
    arm = KeywordPassageArm({"deva": deva, "latn": latn})  # type: ignore[dict-item]
    asyncio.run(arm.search(understanding("nadi kahan hai", "नदी कहाँ है", "where is the river"), k=5))
    assert deva.queries == [["नदी", "कहाँ", "है"]]
    assert latn.queries == [["nadi", "kahan", "hai"], ["where", "is", "the", "river"]]


# ---------------------------------------------------------------- the indexes


def test_each_index_holds_only_its_languages(indexes: dict[str, KeywordIndex]) -> None:
    assert indexes["deva"].passage_ids == ["p01", "p02", "p03"]
    assert indexes["latn"].passage_ids == ["p04", "p05", "p06"]
    assert indexes["deva"].manifest["langs"] == ["hi", "sa"]


def test_the_passage_with_the_word_ranks_first(indexes: dict[str, KeywordIndex]) -> None:
    hits = indexes["latn"].search(["mountain", "valley"], k=3)
    assert [(h.passage_id, h.mantra_id) for h in hits] == [("p05", "rig/1/1/2")]
    deva_hits = indexes["deva"].search(["नदी", "पेड़"], k=3)
    assert [h.passage_id for h in deva_hits] == ["p01", "p03"]


def test_unknown_words_find_nothing(indexes: dict[str, KeywordIndex]) -> None:
    assert indexes["latn"].search(["zebra", "quasar"], k=3) == []
    assert indexes["latn"].search([], k=3) == []


def test_an_index_with_no_passages_is_refused() -> None:
    with pytest.raises(ValueError, match="no passages"):
        KeywordIndex.build([ROWS[0]], "latn")


def test_a_saved_build_loads_and_answers_the_same(tmp_path: Path) -> None:
    built = build_indexes(ROWS, tmp_path)
    assert set(built) == {"deva", "latn", "roman"}
    loaded = load_indexes(tmp_path)
    fresh = KeywordIndex.build(ROWS, "latn")
    assert loaded["latn"].search(["river", "tree"], k=3) == fresh.search(["river", "tree"], k=3)
    assert loaded["deva"].manifest["documents"] == 3


def test_a_new_build_becomes_current(tmp_path: Path) -> None:
    build_indexes(ROWS[:3] + ROWS[3:5], tmp_path)
    build_indexes(ROWS, tmp_path)
    assert load_indexes(tmp_path)["latn"].passage_ids == ["p04", "p05", "p06"]


def test_the_arm_returns_passage_hits_ranked_per_list(indexes: dict[str, KeywordIndex]) -> None:
    arm = KeywordPassageArm(indexes)  # type: ignore[arg-type]
    hits = asyncio.run(arm.search(understanding("नदी", english="river"), k=5))
    assert all(h.arm == "kw_passage" and h.unit == "passage" for h in hits)
    assert all(h.passage_id == h.unit_id for h in hits)
    assert [(h.passage_id, h.rank) for h in hits] == [("p01", 1), ("p03", 2), ("p04", 1)]


# ---------------------------------------------------------------- the Roman copy (B2.4)


def test_the_roman_copy_holds_the_hindi_and_sanskrit_passages_as_loose_keys(
    indexes: dict[str, KeywordIndex],
) -> None:
    roman = KeywordIndex.build(ROWS, "roman")
    assert roman.passage_ids == ["p01", "p02", "p03"]
    assert roman.manifest["tokenizer"] == "roman-v1"


def test_a_word_typed_in_roman_letters_finds_the_devanagari_passage() -> None:
    from vedic.search.keyword import KeywordRomanArm

    arm = KeywordRomanArm(KeywordIndex.build(ROWS, "roman"))
    hits = asyncio.run(arm.search(understanding("nadee aur parvat"), k=5))
    assert hits and hits[0].arm == "kw_roman"
    assert {h.passage_id for h in hits} <= {"p01", "p03"}  # नदी and पर्वत, typed in Roman


def test_with_stemming_another_form_of_a_hindi_word_finds_the_passage() -> None:
    plain = {"deva": KeywordIndex.build(ROWS, "deva")}
    stemmed = {**plain, "deva_stem": KeywordIndex.build(ROWS, "deva_stem")}
    question = understanding("बहते", devanagari="बहते")  # the passage has बहती
    assert asyncio.run(KeywordPassageArm(plain).search(question, k=5)) == []
    hits = asyncio.run(KeywordPassageArm(stemmed, stem=True).search(question, k=5))  # type: ignore[arg-type]
    assert [h.passage_id for h in hits] == ["p03"]


def test_the_stemmed_index_is_not_built_unless_asked(tmp_path: Path) -> None:
    assert "deva_stem" not in build_indexes(ROWS, tmp_path)
    assert KeywordIndex.build(ROWS, "deva_stem").manifest["tokenizer"] == "stem-v1"


def test_asking_for_stemming_without_the_stemmed_index_searches_as_before(
    indexes: dict[str, KeywordIndex],
) -> None:
    arm = KeywordPassageArm(indexes, stem=True)  # type: ignore[arg-type]
    hits = asyncio.run(arm.search(understanding("नदी", devanagari="नदी"), k=5))
    assert [h.passage_id for h in hits] == ["p01", "p03"]


def test_the_roman_arm_reads_only_latin_words() -> None:
    from vedic.search.keyword import KeywordRomanArm

    arm = KeywordRomanArm(KeywordIndex.build(ROWS, "roman"))
    assert asyncio.run(arm.search(understanding("नदी पर्वत"), k=5)) == []
