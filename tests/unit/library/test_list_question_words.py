"""4.6: a word list is never the list of a word the question asks with. A question word that is
also a stored pada form counts only when nothing else is asked; otherwise a word that is not
stored gives no list, and the question goes the normal way. Invented pada texts only."""

from __future__ import annotations

import pytest

from vedic.library.lists import ListIndex, MantraNames, is_question_word


def mantra(mantra_id: str, pada: str) -> MantraNames:
    return MantraNames(mantra_id=mantra_id, deity=None, seer=None, metre=None, pada=pada)


# Stored forms that are also words of a Hindi question: में, है, and आता with a visarga, which
# the index finds for आता too (a reader often drops the visarga).
INDEX = ListIndex(
    [
        mantra("rig/1/1/1", "में । कलम् ॥"),
        mantra("rig/1/1/2", "है । आताः ॥"),
    ]
)


@pytest.mark.parametrize(
    "question",
    [
        "नवीनम् शब्द किन मंत्रों में है?",
        "नवीनम् शब्द किन मंत्रों में आता है?",
        "शब्द नवीनम् किस मंत्र में आता है?",
        "नवीनम् शब्द के मंत्र कौन से हैं?",
        "Which mantras contain the word नवीनम्?",
    ],
)
def test_a_word_not_stored_gives_no_list_even_when_a_question_word_is_stored(
    question: str,
) -> None:
    assert INDEX.find("word", question) == []


@pytest.mark.parametrize(
    "question",
    ["कलम् शब्द किन मंत्रों में आता है?", "शब्द कलम् किन मंत्रों में है?", "Where does कलम् occur?"],
)
def test_the_word_asked_is_found_whatever_question_words_are_stored(question: str) -> None:
    [row] = INDEX.find("word", question)
    assert (row.name, row.typed, row.mantra_ids) == ("कलम्", "कलम्", ["rig/1/1/1"])


@pytest.mark.parametrize(
    ("question", "form"),
    [("में", "में"), ("है", "है"), ("'में' शब्द किन मंत्रों में है?", "में"), ("आता", "आताः")],
)
def test_a_question_word_asked_with_only_question_words_around_it_is_still_found(
    question: str, form: str
) -> None:
    rows = INDEX.find("word", question)
    assert [row.name for row in rows] == [form]


@pytest.mark.parametrize(
    "word", ["आता", "आते", "आया", "आए", "मिलता", "मिलते", "प्रयोग", "होता", "होते", "जाता", "जाते"]
)
def test_the_verbs_a_word_question_ends_with_are_question_words(word: str) -> None:
    assert is_question_word(word)


# होता is a stored form too, and the commonest Hindi word question ends with it ("... में होता
# है?", "... पाया जाता है?"). Three ways it took the list from the word asked (session A, #262):
VERB = ListIndex(
    [
        mantra("rig/2/1/1", "होता । कलमः ॥"),  # the word asked is stored with a visarga
        mantra("rig/2/1/2", "होता । कल ॥"),  # the word asked has a shorter key than the verb
        mantra("rig/2/1/3", "जाता ॥"),
    ]
)


@pytest.mark.parametrize(
    "question",
    ["नवीनम् शब्द किन मंत्रों में होता है?", "नवीनम् शब्द किन मंत्रों में पाया जाता है?"],
)
def test_a_word_not_stored_never_gets_the_list_of_the_verb_that_ends_the_question(
    question: str,
) -> None:
    assert VERB.find("word", question) == []


def test_a_word_typed_without_its_visarga_beats_the_verb_that_ends_the_question() -> None:
    [row] = VERB.find("word", "कलम शब्द किन मंत्रों में होता है?")
    assert (row.name, row.typed, row.mantra_ids) == ("कलमः", "कलम", ["rig/2/1/1"])


def test_a_word_shorter_than_the_verb_beats_the_verb_that_ends_the_question() -> None:
    [row] = VERB.find("word", "कल शब्द किन मंत्रों में होता है?")
    assert (row.name, row.mantra_ids) == ("कल", ["rig/2/1/2"])


def test_the_verb_asked_with_only_question_words_around_it_is_still_found() -> None:
    for question in ("होता", "होता शब्द किन मंत्रों में है?"):
        [row] = VERB.find("word", question)
        assert (row.name, row.mantra_ids) == ("होता", ["rig/2/1/1", "rig/2/1/2"])
