"""3.4: check-v0 tests meaning as well as quotation. An invented bilingual set of sources and
sentences: faithful paraphrases that must pass, and copies of one paraphrase where exactly one
material detail changes (a qualifier, a negation, the attribution, a condition, the scope of a
claim) that must be caught. The report gives two rates apart, each against the 90 % mark:
unsupported claims the check missed, and faithful claims it wrongly dropped. Invented text only
(tests/fixtures/check_meaning_v0.jsonl); the support check is a fake; no model call."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping

import pytest

from vedic.contracts.models import Sentence, Support
from vedic.evals import check

CHANGES = ("qualifier", "negation", "attribution", "condition", "scope")


def test_the_set_has_every_change_and_a_faithful_control_for_each_source() -> None:
    sources = check.load_meaning()
    assert len(sources) >= 6
    for source in sources:
        assert len(source.faithful) >= 2, source.sid
        assert sorted(c.kind for c in source.changes) == sorted(CHANGES), source.sid


def test_each_changed_sentence_differs_from_its_paraphrase_in_exactly_one_detail() -> None:
    for source in check.load_meaning():
        base = source.faithful[0]
        for change in source.changes:
            assert base.count(change.was) == 1, (source.sid, change.kind)
            assert change.was != change.now and change.now not in source.source


def test_the_set_is_bilingual_in_both_hindi_scripts_and_across_languages() -> None:
    sources = check.load_meaning()
    assert {s.language for s in sources} >= {"en", "hi-Deva", "hi-Latn"}
    crossed = {
        (s.source_language, s.language) for s in sources if s.source_language[:2] != s.language[:2]
    }
    assert len(crossed) >= 2  # a Hindi sentence on an English source, and the reverse


def test_the_points_expect_paraphrases_to_pass_and_each_change_to_be_caught() -> None:
    points = check.meaning_points(check.load_meaning())
    by_how = {how: [p for p in points if p.how == how] for how in ("paraphrase", *CHANGES)}
    assert all(p.expected == "supported" for p in by_how["paraphrase"])
    assert all(p.expected == "not_supported" for how in CHANGES for p in by_how[how])
    first = next(p for p in by_how["negation"] if p.qid == "m1")
    paraphrase = next(p for p in by_how["paraphrase"] if p.pid == "m1.p1")
    assert first.sentence.citations == paraphrase.sentence.citations  # the same cited source
    assert first.sentence.text != paraphrase.sentence.text
    assert len({p.pid for p in points}) == len(points)


def test_a_change_whose_detail_is_not_in_the_paraphrase_once_is_refused() -> None:
    source = check.load_meaning()[0]
    broken = source.model_copy(
        update={"changes": [source.changes[0].model_copy(update={"was": "not there"})]}
    )
    with pytest.raises(ValueError, match="once"):
        check.meaning_points([broken])


def caught_by(kinds: set[str], dropped: set[str] = frozenset()):  # type: ignore[assignment]
    """A fake support check that catches the changes of the kinds given, and drops the faithful
    paraphrases whose point ID is given."""
    points = {p.sentence.text: p for p in check.meaning_points(check.load_meaning())}

    async def checker(sentence: Sentence, titles: Mapping[str, str]) -> Support:
        point = points[sentence.text]
        if point.how == "paraphrase":
            return Support.PARTLY if point.pid in dropped else Support.SUPPORTED
        return Support.NOT_SUPPORTED if point.how in kinds else Support.SUPPORTED

    return checker


def run(checker: object) -> dict[str, object]:
    points = check.meaning_points(check.load_meaning())
    return check.report(asyncio.run(check.check_points(points, checker)))  # type: ignore[arg-type]


def test_the_report_gives_missed_and_wrongly_dropped_apart_against_the_mark() -> None:
    body = run(caught_by(set(CHANGES)))
    assert body["missed_unsupported"] == 0.0 and body["wrongly_dropped"] == 0.0
    assert body["rates_met"] == {"missed_unsupported": True, "wrongly_dropped": True}
    sources = check.load_meaning()
    faithful = sum(len(s.faithful) for s in sources)
    weak = run(caught_by({"negation", "attribution"}, dropped={"m1.p2", "m2.p2"}))
    assert weak["missed_unsupported"] == 0.6  # 3 of the 5 kinds missed in every source
    assert weak["wrongly_dropped"] == round(2 / faithful, 4)
    assert weak["rates_met"] == {
        "missed_unsupported": False,
        "wrongly_dropped": 2 / faithful <= 0.1,
    }


def test_the_report_gives_each_change_and_each_language_its_own_rates() -> None:
    body = run(caught_by({"negation", "attribution", "condition"}, dropped={"m2.p1"}))
    by_how = body["by_how"]
    assert by_how["negation"]["share"] == 1.0 and by_how["qualifier"]["share"] == 0.0  # type: ignore[index]
    by_language = body["by_language"]
    assert by_language["hi-Deva"]["wrongly_dropped"] > 0  # type: ignore[index]
    assert by_language["en"]["wrongly_dropped"] == 0.0  # type: ignore[index]
    assert by_language["en"]["missed_unsupported"] == 0.4  # type: ignore[index]


def test_a_report_of_the_built_set_keeps_its_old_fields() -> None:
    body = check.report(
        [check.Checked(pid="a", how="as_written", expected="supported", verdict="supported")]
    )
    assert body["true_passed"] == 1.0 and body["broken_caught"] is None
    assert body["wrongly_dropped"] == 0.0 and body["missed_unsupported"] is None
    assert "paraphrase" not in body["by_how"]  # type: ignore[operator]
