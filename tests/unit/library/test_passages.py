"""Cutting records into passages. Tests use invented text only."""

from __future__ import annotations

import re

from vedic.library.passages import TARGET_CHARS, PassageCut, cut_passages, passage_id
from vedic.library.records import RecordText, join_sections

RID = "RiverNotesHindi|rig/1/1/1|1"


def _sentence(n: int, size: int) -> str:
    """An invented English sentence of exactly `size` characters, ending with a full stop."""
    body = f"Line {n} tells of the river and the hill and the wide plain below"
    body = (body + " and more") * (size // len(body) + 1)
    return body[: size - 1].rstrip().ljust(size - 1, "x") + "."


def _column(sizes: list[int], start: int = 0) -> str:
    return " ".join(_sentence(start + i, size) for i, size in enumerate(sizes))


def _record(*parts: tuple[str, str, str]) -> RecordText:
    return join_sections(list(parts))


def _check_invariants(record: RecordText, passages: list[PassageCut]) -> None:
    previous_end = 0
    for passage in passages:
        assert record.text[passage.start : passage.end] == passage.text
        assert passage.text == passage.text.strip()
        assert passage.start >= previous_end
        previous_end = passage.end
    covered = "".join(passage.text for passage in passages)
    assert re.sub(r"\s", "", covered) == re.sub(r"\s", "", record.text)


def test_the_same_record_always_gives_the_same_passages_and_ids() -> None:
    record = _record(("Meaning", "en", _column([120] * 9)), ("Purport", "en", _column([90] * 3)))
    first = cut_passages(RID, record)
    second = cut_passages(
        RID, _record(*[(s.column, s.lang, record.text[s.start : s.end]) for s in record.sections])
    )
    assert first == second
    _check_invariants(record, first)


def test_every_passage_is_the_exact_text_at_its_position() -> None:
    hindi = " ".join(f"वाक्य {n} नदी और पर्वत की कथा कहता है ॥{n}॥" for n in range(40))
    record = _record(("Meaning", "hi", hindi), ("Notes", "hi", "छोटी टिप्पणी।"))
    passages = cut_passages(RID, record)
    assert len(passages) > 1
    _check_invariants(record, passages)


def test_short_columns_of_one_language_share_a_passage() -> None:
    record = _record(
        ("A", "en", _sentence(1, 80)), ("B", "en", _sentence(2, 80)), ("C", "en", _sentence(3, 80))
    )
    passages = cut_passages(RID, record)
    assert len(passages) == 1
    assert passages[0].sections == ("A", "B", "C")
    assert passages[0].text == record.text


def test_a_change_of_language_always_starts_a_new_passage() -> None:
    record = _record(("Meaning", "hi", "छोटा अर्थ।"), ("Purport", "en", "A short purport."))
    passages = cut_passages(RID, record)
    assert [(p.lang, p.sections) for p in passages] == [("hi", ("Meaning",)), ("en", ("Purport",))]


def test_a_long_column_breaks_at_sentence_ends() -> None:
    record = _record(("Meaning", "en", _column([120] * 12)))
    passages = cut_passages(RID, record)
    assert len(passages) > 2
    for passage in passages:
        assert len(passage.text) <= TARGET_CHARS
        assert passage.text.endswith(".")
    _check_invariants(record, passages)


def test_a_full_passage_ends_at_a_column_boundary_and_the_next_column_starts_fresh() -> None:
    record = _record(("A", "en", _column([200, 200])), ("B", "en", _column([200, 200])))
    passages = cut_passages(RID, record)
    assert [p.sections for p in passages] == [("A",), ("B",)]


def test_a_small_passage_takes_the_first_sentences_of_the_next_column() -> None:
    record = _record(("A", "en", _sentence(1, 60)), ("B", "en", _column([150] * 6)))
    passages = cut_passages(RID, record)
    assert passages[0].sections == ("A", "B")
    assert passages[0].start == 0
    assert len(passages[0].text) <= TARGET_CHARS
    _check_invariants(record, passages)


def test_a_sentence_longer_than_the_target_is_cut_between_words() -> None:
    words = " ".join(f"word{n}" for n in range(400))  # one sentence, no full stop
    record = _record(("Meaning", "en", words))
    passages = cut_passages(RID, record)
    assert len(passages) > 1
    for passage in passages:
        assert len(passage.text) <= TARGET_CHARS * 1.3
        assert passage.end == len(record.text) or record.text[passage.end].isspace()
        assert passage.start == 0 or record.text[passage.start - 1].isspace()
    _check_invariants(record, passages)


def test_a_word_longer_than_the_target_is_never_split() -> None:
    long_word = "न" * 700
    record = _record(("Meaning", "hi", f"{long_word} और कुछ शब्द"))
    passages = cut_passages(RID, record)
    assert passages[0].text == long_word
    _check_invariants(record, passages)


def test_a_small_last_passage_joins_the_one_before_when_both_fit() -> None:
    record = _record(("A", "en", _column([166, 166, 166])), ("B", "en", _sentence(9, 100)))
    passages = cut_passages(RID, record)
    assert len(passages) == 1
    assert passages[0].sections == ("A", "B")
    assert len(passages[0].text) <= TARGET_CHARS * 1.3


def test_a_small_last_passage_stays_apart_when_both_would_not_fit() -> None:
    record = _record(("A", "en", _column([166, 166, 166])), ("B", "en", _sentence(9, 149)))
    assert len(record.text) > TARGET_CHARS * 1.3
    passages = cut_passages(RID, record)
    assert [p.sections for p in passages] == [("A",), ("B",)]


def test_a_small_last_passage_in_another_language_stays_apart() -> None:
    record = _record(("A", "en", _column([166, 166, 166])), ("B", "hi", "छोटी बात।"))
    assert [p.lang for p in cut_passages(RID, record)] == ["en", "hi"]


def test_a_passage_id_is_twenty_hex_characters_from_text_and_record() -> None:
    record = _record(("A", "en", "The same words."))
    [passage] = cut_passages(RID, record)
    assert re.fullmatch(r"[0-9a-f]{20}", passage.passage_id)
    assert passage.passage_id == passage_id(RID, "The same words.")
    [elsewhere] = cut_passages("OtherWorkEnglish|rig/1/1/1|1", record)
    assert elsewhere.passage_id != passage.passage_id


def test_the_same_text_twice_in_one_record_gets_two_ids() -> None:
    record = _record(
        ("A", "hi", "दोहराया वाक्य।"), ("B", "en", "Between."), ("C", "hi", "दोहराया वाक्य।")
    )
    passages = cut_passages(RID, record)
    assert passages[0].text == passages[2].text
    assert len({p.passage_id for p in passages}) == 3


def test_a_passage_keeps_its_id_when_text_before_it_changes() -> None:
    before = _record(("A", "hi", "पुराना पहला भाग।"), ("B", "en", "The second part stays."))
    after = _record(
        ("A", "hi", "नया और बहुत लंबा पहला भाग जो बदल गया।"), ("B", "en", "The second part stays.")
    )
    old, new = cut_passages(RID, before)[1], cut_passages(RID, after)[1]
    assert old.start != new.start
    assert old.passage_id == new.passage_id


def test_a_record_without_sections_has_no_passages() -> None:
    assert cut_passages(RID, RecordText("", ())) == []
