"""Passages for the writer, the writer's line format, and code-built quotes. Invented text."""

from __future__ import annotations

from vedic.answer.cite import build_point, check_point, cited_context, reference_for
from vedic.answer.read import build_read_set, render_passages
from vedic.answer.write import DraftPoint, LineParser
from vedic.contracts import Record, RecordField, Role, Work
from vedic.core.config import ReadConfig

READ = ReadConfig(
    mantras_default=4,
    mantras_broad=6,
    token_budget=10_000,
    role_order=("subject", "purport", "word_meaning"),
    wording_roles=("word_meaning",),
)


def _record(record_id: str, mantra_id: str, lang: str, *fields: tuple[Role, str]) -> Record:
    return Record(
        record_id=record_id,
        work_id=record_id.split("|")[0],
        mantra_id=mantra_id,
        lang=lang,
        fields=tuple(
            RecordField(field_no=n, role=role, lang=lang, column=role.value, text=text)
            for n, (role, text) in enumerate(fields, start=1)
        ),
    )


RECORDS = {
    "rig/1/1/1": [
        _record("A|rig/1/1/1|1", "rig/1/1/1", "en",
                (Role.SUBJECT, "On light."), (Role.PURPORT, "Light removes darkness. It is pure."),
                (Role.WORD_MEANING, "light: the sun.")),
        _record("B|rig/1/1/1|1", "rig/1/1/1", "hi", (Role.PURPORT, "प्रकाश अन्धकार हटाता है।")),
    ],
    "rig/1/1/2": [_record("A|rig/1/1/2|1", "rig/1/1/2", "en", (Role.PURPORT, "Water flows."))],
}  # fmt: skip


def test_sentences_are_numbered_per_passage_in_field_order() -> None:
    read = build_read_set(
        ["rig/1/1/1", "rig/1/1/2"], RECORDS, reply_language="en", wording=False, config=READ
    )
    assert [p.label for p in read.passages] == ["P1", "P2", "P3"]
    assert read.by_label["P1.1"].text == "On light."
    assert read.by_label["P1.3"].text == "It is pure."
    assert "P1.4" not in read.by_label  # word meanings left out: two mantras, not about wording
    assert read.by_label["P3.1"].mantra_id == "rig/1/1/2"


def test_the_reply_language_comes_first_and_one_named_mantra_gets_word_meanings() -> None:
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="hi", wording=False, config=READ)
    assert read.passages[0].record.lang == "hi"
    assert any(s.role == "word_meaning" for s in read.by_label.values())


def test_the_token_budget_is_respected() -> None:
    small = READ.model_copy(update={"token_budget": 6})
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="en", wording=False, config=small)
    assert read.budget_reached and read.tokens <= 6 and len(read.by_label) == 1


def test_the_writer_sees_labels_but_no_hidden_text() -> None:
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="en", wording=True, config=READ)
    text = render_passages(
        read,
        works={"A": Work(work_id="A", title="Work A", lang="en")},
        reference={"rig/1/1/1": "Rigveda 1.1.1"},
        mantra_text={"rig/1/1/1": "invented mantra"},
    )
    assert "[P1] Commentary: Work A (en)" in text
    assert "[P1.2] (purport) Light removes darkness." in text
    assert "Mantra text (not citable): invented mantra" in text


def test_the_line_parser_reads_points_and_ids_as_they_stream() -> None:
    parser = LineParser()
    pieces = ["ANS", "WER\n- First point [P1.", "2]\n2. Second ", "point [P1.1, P2.3]", "\n"]
    done = [point for piece in pieces for point in parser.feed(piece)]
    done += parser.close()
    assert parser.header == "answer"
    assert [(p.claim, p.ids) for p in done] == [
        ("First point", ("P1.2",)),
        ("Second point", ("P1.1", "P2.3")),
    ]


def test_no_support_yields_no_points_and_a_missing_header_is_tolerated() -> None:
    parser = LineParser()
    assert parser.feed("NO_SUPPORT\nSomething anyway [P1.1]\n") == []
    assert parser.header == "no_support"
    loose = LineParser()
    [point] = loose.feed("A point without the header [P1.1]\n")
    assert loose.header == "missing" and point.ids == ("P1.1",)


def test_partial_text_is_available_for_the_tokens_mode() -> None:
    parser = LineParser()
    parser.feed("ANSWER\nHalf a poi")
    assert parser.partial == "Half a poi"


def test_code_checks_drop_unknown_ids_and_wrong_references() -> None:
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="en", wording=False, config=READ)
    exists = {"rig/1/1/1", "rig/1/1/2"}.__contains__
    assert not check_point(DraftPoint(0, "No ids", ()), read, exists).ok
    assert not check_point(DraftPoint(0, "Made up [P9.9]", ("P9.9",)), read, exists).ok
    wrong = DraftPoint(0, "As Rigveda 1.1.2 says, light is pure", ("P1.3",))
    assert not check_point(wrong, read, exists).ok
    assert check_point(DraftPoint(0, "Light is pure", ("P1.3",)), read, exists).ok


def test_quotes_are_the_stored_sentences_with_an_ellipsis_for_gaps() -> None:
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="en", wording=False, config=READ)
    point = build_point(
        DraftPoint(0, "Light is pure and on light", ("P1.3", "P1.1")),
        read,
        works={"A": Work(work_id="A", title="Work A", lang="en")},
        language="en",
        url_pattern="https://example.org/{veda}/{parts}",
    )
    [quote] = point.quotes
    assert quote.text == "On light. … It is pure."
    assert quote.commentator == "Work A"
    assert quote.reference.display == "Rigveda 1.1.1"
    assert quote.reference.url == "https://example.org/rig/1-1-1"


def test_the_support_check_sees_neighbours() -> None:
    read = build_read_set(["rig/1/1/1"], RECORDS, reply_language="en", wording=False, config=READ)
    context = cited_context(DraftPoint(0, "x", ("P1.3",)), read, neighbours=1)
    assert "[P1.3] It is pure." in context and "(before: Light removes darkness.)" in context


def test_references_in_hindi() -> None:
    assert reference_for("atharva/8/10/4/15", language="hi").display == "अथर्ववेद 8.10.4.15"
