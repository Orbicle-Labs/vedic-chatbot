"""The exact_mantra arm, on invented mantras made of nonsense syllables."""

from __future__ import annotations

import pytest

from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.search.exact import (
    ExactMantraArm,
    MantraText,
    MantraTextIndex,
    mostly_latin,
    word_keys,
)
from vedic.search.references import parse_references

UDATTA, ANUDATTA = "॑", "॒"

MANTRAS = [
    MantraText(
        "rig/1/1/1", f"क{UDATTA}खगा चछ{ANUDATTA}जा टठडा{UDATTA} तथदा", "कखगा । चछजा । टठडा । तथदा ।"
    ),
    MantraText("rig/1/1/2", "पफबा यरला शषसा हकपा", "पफबा । यरला । शषसा । हकपा ।"),
    MantraText("rig/1/1/3", "मनवा कखगा लपटी धरसू", "मनवा । कखगा । लपऽटी । धरसू ।"),
    MantraText("rig/10/129/1", "जलधी नभसू", "जलधी । नभसू ।"),
    MantraText("rig/10/129/2", "वनसू गिरधरू", "वनसू । गिरधरू ।"),
    MantraText("rig/10/129/3", "सरमी भवतू", "सरमी । भवतू ।"),
    MantraText("sama/5", "पफबा यरला शषसा हकपा", "पफबा । यरला । शषसा । हकपा ।"),
    MantraText("yajur/40/1", "ईशवा सपरू गणमी तलवे", "ईशवा । सपरू । गणमी । तलवे ।"),
    MantraText("atharva/3/20/8", "कखगा रथमू", "कखगा । रथमू ।"),
    MantraText("atharva/8/10/4/1", "उदका नमरू", "उदका । नमरू ।"),
    MantraText("atharva/8/10/4/2", "उषसी तपरू", "उषसी । तपरू ।"),
]


@pytest.fixture(scope="module")
def index() -> MantraTextIndex:
    return MantraTextIndex(MANTRAS)


def resolved(index: MantraTextIndex, text: str) -> list[str]:
    [reference] = parse_references(text)
    return index.resolve(reference)


def found(index: MantraTextIndex, text: str) -> list[tuple[str, str]]:
    return [(match.mantra_id, match.tier) for match in index.match_text(text)]


# ---------------------------------------------------------------- references


def test_a_reference_to_an_existing_mantra_resolves_to_it(index: MantraTextIndex) -> None:
    assert resolved(index, "Rigveda 1.1.2") == ["rig/1/1/2"]


def test_a_reference_to_a_missing_mantra_resolves_to_nothing(index: MantraTextIndex) -> None:
    assert resolved(index, "Rigveda 1.1.9") == []


def test_a_hymn_resolves_to_its_mantras_in_order(index: MantraTextIndex) -> None:
    assert resolved(index, "Rigveda 10.129") == ["rig/10/129/1", "rig/10/129/2", "rig/10/129/3"]


def test_a_hymn_larger_than_the_limit_resolves_to_nothing() -> None:
    small = MantraTextIndex(MANTRAS, max_expand=2)
    assert resolved(small, "Rigveda 10.129") == []


def test_three_atharvaveda_numbers_reach_a_mantra_kept_with_paryaya_zero() -> None:
    with_zero = MantraTextIndex([*MANTRAS, MantraText("atharva/1/16/0/3", "अजगरू तनमी")])
    assert resolved(with_zero, "AV 1.16.3") == ["atharva/1/16/0/3"]
    assert resolved(with_zero, "AV 1.16.0.3") == ["atharva/1/16/0/3"]


def test_three_atharvaveda_numbers_reach_the_mantras_of_a_paryaya(index: MantraTextIndex) -> None:
    assert resolved(index, "Atharvaveda 8.10.4") == ["atharva/8/10/4/1", "atharva/8/10/4/2"]


# ---------------------------------------------------------------- text


def test_pasting_a_whole_mantra_with_accents_finds_it_exactly(index: MantraTextIndex) -> None:
    pasted = f"क{UDATTA}खगा चछ{ANUDATTA}जा टठडा{UDATTA} तथदा"
    assert found(index, pasted)[0] == ("rig/1/1/1", "exact")


def test_one_letter_words_count_so_a_pasted_mantra_beats_its_near_twin() -> None:
    # exact-v0 (#65): the near twin in an earlier Veda lacks the one-letter words.
    corpus = MantraTextIndex(
        [
            MantraText("rig/2/1/1", "कखगा चछजा टठडा"),
            MantraText("sama/9", "कखगा न चछजा च टठडा"),
        ]
    )
    found = [(m.mantra_id, m.tier) for m in corpus.match_text("कखगा न चछजा च टठडा")]
    assert found[:1] == [("sama/9", "exact")]
    assert ("rig/2/1/1", "exact") not in found


def test_a_quote_runs_across_a_one_letter_word() -> None:
    corpus = MantraTextIndex([MantraText("rig/3/1/1", "पफबा यरलावा न शषसाका हकपा तथदा")])
    found = corpus.match_text("यरलावा न शषसाका का अर्थ क्या है?")  # 5 + 1 + 6 key letters
    assert found and found[0].tier == "quote"


# The accented text of a mantra may be written in another spelling than its plain text (#65).
SPELLED_TWICE = MantraText(
    "yajur/7/1",
    "गवटी झफरू ढमनी पसलो",
    "गवटी । झफरू । ढमनी । पसलो ।",
    accented=f"गव{UDATTA}टी झफ{ANUDATTA}रुः ढम{UDATTA}नी पस{ANUDATTA}लः",
)


def test_pasting_the_accented_text_in_its_own_spelling_finds_the_mantra_exactly() -> None:
    corpus = MantraTextIndex([SPELLED_TWICE, *MANTRAS])
    pasted = f"गव{UDATTA}टी झफ{ANUDATTA}रुः ढम{UDATTA}नी पस{ANUDATTA}लः"
    first = corpus.match_text(pasted)[0]
    assert (first.mantra_id, first.tier) == ("yajur/7/1", "exact")


def test_a_quote_from_the_accented_spelling_finds_the_mantra() -> None:
    corpus = MantraTextIndex([SPELLED_TWICE, *MANTRAS])
    found = corpus.match_text(f"झफ{ANUDATTA}रुः ढम{UDATTA}नी पस{ANUDATTA}लः का अर्थ क्या है?")
    assert found and (found[0].mantra_id, found[0].tier) == ("yajur/7/1", "quote")


def test_the_accented_spelling_does_not_make_two_mantras_the_same_text() -> None:
    twin = MantraText("yajur/7/2", "गवटी झफरुः ढमनी पसलः")  # the plain text in that spelling
    corpus = MantraTextIndex([SPELLED_TWICE, twin])
    assert not corpus.same_text("yajur/7/1", "yajur/7/2")


def test_a_same_text_mantra_in_another_veda_is_found_too(index: MantraTextIndex) -> None:
    assert found(index, "पफबा यरला शषसा हकपा।") == [("rig/1/1/2", "exact"), ("sama/5", "exact")]
    assert index.same_text("rig/1/1/2", "sama/5")
    assert not index.same_text("rig/1/1/1", "sama/5")


def test_pasting_the_pada_text_finds_the_mantra(index: MantraTextIndex) -> None:
    assert found(index, "मनवा । कखगा । लपऽटी । धरसू ।")[0] == ("rig/1/1/3", "exact")


def test_three_quoted_words_in_an_english_question_find_the_mantra(
    index: MantraTextIndex,
) -> None:
    assert found(index, "What does 'चछजा टठडा तथदा' mean?")[0] == ("rig/1/1/1", "quote")


def test_quoted_words_inside_a_hindi_sentence_find_the_mantra(index: MantraTextIndex) -> None:
    hits = found(index, "इस मंत्र में यरला शषसा हकपा का क्या अर्थ है")
    assert hits[:2] == [("rig/1/1/2", "quote"), ("sama/5", "quote")]


def test_one_rare_word_finds_its_mantra(index: MantraTextIndex) -> None:
    assert found(index, "Tell me about वनसू") == [("rig/10/129/2", "word")]


def test_a_word_with_another_ending_is_found_by_its_spelling(index: MantraTextIndex) -> None:
    assert found(index, "Who is गिरधरो?") == [("rig/10/129/2", "word")]


def test_a_rare_word_in_a_hindi_question_is_not_taken_as_a_quote(index: MantraTextIndex) -> None:
    assert found(index, "वनसू का अर्थ क्या है") == []


def test_mostly_latin_counts_the_words_of_each_script() -> None:
    assert mostly_latin("Tell me about वनसू")
    assert not mostly_latin("वनसू का अर्थ क्या है")
    assert not mostly_latin("Agni कखगा चछजा")


def test_a_common_word_alone_finds_nothing() -> None:
    strict = MantraTextIndex(MANTRAS, rare_df=2, common_df=2)
    assert found(strict, "What is कखगा?") == []


def test_a_question_without_devanagari_finds_no_text(index: MantraTextIndex) -> None:
    assert found(index, "What is the meaning of life?") == []
    assert word_keys("Agni and Soma") == []


# ---------------------------------------------------------------- lookup and the arm


def test_lookup_keeps_each_mantra_once_with_its_best_tier(index: MantraTextIndex) -> None:
    matches = index.lookup(["Rigveda 1.1.1", "चछजा टठडा तथदा"])
    assert [(m.mantra_id, m.tier) for m in matches] == [("rig/1/1/1", "reference")]


def test_named_mantras_come_first_and_unknown_ones_are_dropped(index: MantraTextIndex) -> None:
    matches = index.lookup(["Rigveda 1.1.1"], named=["yajur/40/1", "rig/9/9/9"])
    assert [m.mantra_id for m in matches] == ["yajur/40/1", "rig/1/1/1"]


def understanding(original: str, english: str | None = None) -> Understanding:
    return Understanding(
        route=Route.MANTRA_QUOTE,
        user_language="en",
        user_script="Latn",
        standalone_question=original,
        forms=QuestionForms(original=original, english=english),
    )


async def test_the_arm_returns_one_ranked_hit_per_mantra(index: MantraTextIndex) -> None:
    arm = ExactMantraArm(index)
    hits = await arm.search(understanding("Rigveda 1.1.2", "पफबा यरला शषसा हकपा"), k=10)
    assert [(h.mantra_id, h.rank) for h in hits] == [("rig/1/1/2", 1), ("sama/5", 2)]
    assert all(h.arm == "exact_mantra" and h.unit == "mantra" for h in hits)
    assert all(h.unit_id == h.mantra_id and h.passage_id is None for h in hits)


async def test_the_arm_returns_at_most_k_hits(index: MantraTextIndex) -> None:
    arm = ExactMantraArm(index)
    hits = await arm.search(understanding("Rigveda 10.129"), k=2)
    assert [h.mantra_id for h in hits] == ["rig/10/129/1", "rig/10/129/2"]
