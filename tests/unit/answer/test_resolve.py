"""Exact resolvers: references, pasted text and list questions. Invented data."""

from __future__ import annotations

from vedic.answer.refs import find_references
from vedic.answer.resolve import resolve
from vedic.search.indexes import Indexes, split_names

KNOWN = {
    "rig/1/1/1",
    "rig/1/164/46",
    "atharva/1/1/1",
    "yajur/40/1",
    "sama/1245",
    "atharva/8/10/4/15",
    "atharva/1/16/0/3",
}


def refs(question: str) -> list[tuple[str, ...]]:
    return [m.mantra_ids for m in find_references(question, KNOWN.__contains__)]


def test_references_in_common_styles_are_found() -> None:
    assert refs("What does RV 1.164.46 say?") == [("rig/1/164/46",)]
    assert refs("Rigveda 1/164/46 ka arth") == [("rig/1/164/46",)]
    assert refs("ऋग्वेद १.१६४.४६ का अर्थ") == [("rig/1/164/46",)]
    assert refs("rig veda mandal 1 sukta 164 mantra 46") == [("rig/1/164/46",)]
    assert refs("Yajurveda 40.1") == [("yajur/40/1",)]
    assert refs("samaveda 1245 meaning") == [("sama/1245",)]
    assert refs("atharva 8.10.4.15") == [("atharva/8/10/4/15",)]


def test_an_atharva_reference_without_its_zero_paryaya_is_found() -> None:
    assert refs("AV 1.16.3") == [("atharva/1/16/0/3",)]
    assert refs("1.16.3 ka arth") == [("atharva/1/16/0/3",)]


def test_a_named_mantra_that_does_not_exist_is_missing() -> None:
    [match] = find_references("RV 9.999.1", KNOWN.__contains__)
    assert match.mantra_ids == () and match.named_veda == "rig"


def test_bare_numbers_are_ambiguous_when_two_vedas_have_them() -> None:
    assert refs("what is 1.1.1 about") == [("rig/1/1/1", "atharva/1/1/1")]
    assert refs("tell me about 1.164.46") == [("rig/1/164/46",)]
    assert refs("on 16.12.2026 we meet") == []


def test_names_in_a_cell_are_split_and_lose_role_words() -> None:
    assert split_names("अग्निः, इन्द्रः") == ["अग्निः", "इन्द्रः"]
    assert split_names("सविता देवता") == ["सविता"]
    assert split_names("") == []


def test_resolver_order_and_outcomes(indexes: Indexes) -> None:
    assert resolve("RV 1.1.2 ka arth kya hai", indexes).mantra_ids == ("rig/1/1/2",)
    ambiguous = resolve("1.1.1 ke bare mein batao", indexes)
    assert ambiguous.kind == "ambiguous"
    assert set(ambiguous.mantra_ids) == {"rig/1/1/1", "atharva/1/1/1"}
    assert resolve("Rigveda 5.5.5 explain", indexes).kind == "missing"
    assert resolve("What is dharma?", indexes).kind == "none"


def test_pasted_mantra_text_finds_its_mantra(indexes: Indexes) -> None:
    found = resolve("इस मन्त्र का अर्थ बताइए: नदीं पर्वतं वायुं गतिम्", indexes)
    assert found.kind == "mantras" and found.mantra_ids == ("rig/1/1/2",)


def test_list_questions_need_a_kind_a_list_cue_and_a_known_name(indexes: Indexes) -> None:
    found = resolve("surya devata ke kaun se mantra hain?", indexes)
    assert found.kind == "list" and found.list_kind == "devata"
    assert found.mantra_ids == ("rig/1/1/1", "atharva/1/1/1")
    assert resolve("Tell me about surya", indexes).kind == "none"  # no list cue
    word = resolve("कमलम् शब्द किन मन्त्रों में है?", indexes)
    assert word.kind == "list" and word.list_kind == "word" and word.mantra_ids == ("rig/1/1/1",)
