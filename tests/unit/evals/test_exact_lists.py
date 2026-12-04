"""4.2: exact-v0 scores a list answer whole: missing, unexpected, duplicate and wrong-Veda
mantras, the count the reply states, and the first page shown. Invented IDs and names only."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from vedic.answer.lists import FIRST_ROW_SHOWN, OTHER_ROW_SHOWN, list_finder
from vedic.evals import exact
from vedic.evals.exact import ExactItem, ListAnswer
from vedic.search.lists import ListKind, parse_list_request


def item_of(
    expected: Sequence[str] = ("rig/1/1/1", "sama/2"),
    *,
    style: str = "stored_name",
    kind: str = "deity",
    vedas: Sequence[str] = (),
) -> ExactItem:
    return ExactItem.model_validate(
        {
            "iid": "l1",
            "kind": kind,
            "style": style,
            "language": "en",
            "text": "?",
            "expected": tuple(expected),
            "name": "Testadeva",
            "vedas": tuple(vedas),
        }
    )


def test_an_extra_mantra_fails_a_list_of_every_kind() -> None:
    # #265, the lead's answer of 4 Dec, ends the "count only" of 2 Dec for a deity or seer.
    kinds = (("deity", "stored_name"), ("seer", "stored_name"), ("metre", "variant"))
    for kind, style in (*kinds, ("word", "pada_form")):
        result = exact.check_list(
            item_of(kind=kind, style=style), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]
        )
        assert result.right is False and result.causes == ("extra",)


def row(
    name: str, ids: Sequence[str], *, first: bool = True, shown: bool = True
) -> exact.RowAnswer:
    page = FIRST_ROW_SHOWN if first else OTHER_ROW_SHOWN
    return exact.RowAnswer(
        name=name,
        ids=tuple(ids),
        count=len(set(ids)) if shown else None,
        page=tuple(ids[:page]) if shown else (),
        first_page=page,
    )


def rows_answer(*rows: exact.RowAnswer) -> ListAnswer:
    ids = [m for r in rows for m in r.ids]
    return ListAnswer(
        ids=tuple(dict.fromkeys(ids)),
        total=len(set(ids)),
        pages=tuple(r.page for r in rows if r.count is not None),
        first_page=FIRST_ROW_SHOWN,
        rows=rows,
    )


OWN = ("rig/1/1/1", "sama/2")  # item_of's expected mantras, the form "Testadeva"


def test_a_deity_list_is_scored_on_its_own_forms_row_and_other_rows_are_no_fault() -> None:
    other = row("Testadevah Kavi", ["rig/9/1/1", "rig/9/1/2", "rig/9/1/3"])
    own = row("Testadeva", OWN, first=False)
    result = exact.check_list(item_of(), lambda i: rows_answer(other, own))  # English: any place
    assert result.right is True and result.causes == ()
    assert result.other_forms == 1 and result.extra == 0 and result.own_row_hidden is False
    assert result.total_right is True and result.page_right is True


def test_the_own_row_is_found_by_its_form_so_a_final_visarga_is_the_same_name() -> None:
    item = item_of().model_copy(update={"name": "टेस्टदेव"})
    result = exact.check_list(item, lambda i: rows_answer(row("टेस्टदेवः", OWN)))
    assert result.right is True and result.other_forms == 0


def test_the_own_row_must_be_whole() -> None:
    extra = exact.check_list(item_of(), lambda i: rows_answer(row("Testadeva", [*OWN, "sama/3"])))
    assert extra.right is False and extra.causes == ("extra", "total", "page")
    short = exact.check_list(item_of(), lambda i: rows_answer(row("Testadeva", OWN[:1])))
    assert short.right is False and short.causes == ("missing", "total", "page")
    gone = exact.check_list(item_of(), lambda i: rows_answer(row("Otherdeva", OWN)))
    assert gone.right is False and gone.causes == ("missing",) and gone.other_forms == 1


def test_a_devanagari_question_must_find_the_form_it_typed_first() -> None:
    hindi = item_of().model_copy(update={"language": "hi"})
    first = rows_answer(row("Testadeva", OWN), row("Testadevah Kavi", ["rig/9/1/1"], first=False))
    assert exact.check_list(hindi, lambda i: first).right is True
    second = rows_answer(row("Testadevah Kavi", ["rig/9/1/1"]), row("Testadeva", OWN, first=False))
    late = exact.check_list(hindi, lambda i: second)
    assert late.right is False and late.causes == ("own_not_first",)
    assert exact.check_list(item_of(), lambda i: second).right is True  # English


def test_an_own_row_past_the_rows_shown_is_named_and_its_count_and_page_unchecked() -> None:
    others = [row(f"Otherdeva{n}", [f"rig/9/{n}/1"], first=n == 0) for n in range(6)]
    hidden = rows_answer(*others, row("Testadeva", OWN, first=False, shown=False))
    result = exact.check_list(item_of(), lambda i: hidden)
    assert result.right is True and result.own_row_hidden is True and result.other_forms == 6
    assert result.total_right is None and result.page_right is None


def test_the_own_rows_count_and_first_page_are_its_own() -> None:
    ids = [f"rig/1/1/{n}" for n in range(1, 31)]
    item = item_of(ids)
    other = row("Otherdeva", ["sama/9"])
    # Not first: the page holds the row's first 10 mantras.
    right = exact.check_list(item, lambda i: rows_answer(other, row("Testadeva", ids, first=False)))
    assert right.right is True and right.page_right is True
    wrong_count = row("Testadeva", ids, first=False).model_copy(update={"count": 31})
    counted = exact.check_list(item, lambda i: rows_answer(other, wrong_count))
    assert counted.right is False and counted.causes == ("total",)
    long_page = row("Testadeva", ids, first=False).model_copy(update={"page": tuple(ids[:12])})
    paged = exact.check_list(item, lambda i: rows_answer(other, long_page))
    assert paged.right is False and paged.causes == ("page",)


def test_the_other_causes_still_fail_a_list_with_extras() -> None:
    twice = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2", "sama/2"])
    assert twice.right is False and twice.causes == ("extra", "duplicate")
    short = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2"])
    assert short.right is False and short.causes == ("missing", "extra")


def test_a_mantra_listed_twice_is_counted_and_wrong() -> None:
    result = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/1", "sama/2"])
    assert result.right is False
    assert (result.missing, result.extra, result.duplicate) == (0, 0, 1)
    assert result.causes == ("duplicate",)


def test_a_mantra_of_a_veda_not_asked_for_is_wrong_veda() -> None:
    rig_only = item_of(["rig/1/1/1"], vedas=["rig"])
    result = exact.check_list(rig_only, lambda i: ["rig/1/1/1", "sama/2"])
    assert result.right is False
    assert (result.extra, result.wrong_veda) == (1, 1)
    assert result.causes == ("extra", "wrong_veda")
    assert exact.check_list(rig_only, lambda i: ["rig/1/1/1"]).right is True
    # An item that names no Veda never counts a wrong Veda.
    every = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"])
    assert every.right is True and every.wrong_veda == 0 and every.causes == ()


def test_an_item_written_before_4_2_loads_with_no_veda() -> None:
    line = (
        '{"iid":"l9","kind":"seer","style":"stored_name","language":"hi","text":"?",'
        '"expected":["rig/1/1/1"],"name":"x"}'
    )
    assert ExactItem.model_validate_json(line).vedas == ()


def test_each_cause_of_a_wrong_list_is_named() -> None:
    assert exact.check_list(item_of(), lambda i: None).causes == ("not_a_list",)
    assert exact.check_list(item_of(), lambda i: ["rig/1/1/1"]).causes == ("missing",)
    assert exact.check_list(item_of(), lambda i: ["sama/2", "rig/1/1/1"]).causes == ("order",)
    left = exact.check_list(
        item_of(), lambda i: ["rig/1/1/1", "sama/2", "atharva/15/1/1"], {"atharva/15/1/1"}
    )
    assert left.causes == ("extra", "left_in")


def answer(
    ids: Sequence[str], *, total: int | None = None, pages: Sequence[Sequence[str]] | None = None
) -> ListAnswer:
    return ListAnswer(
        ids=tuple(ids),
        total=len(set(ids)) if total is None else total,
        pages=tuple(tuple(page) for page in (pages if pages is not None else [ids])),
        first_page=FIRST_ROW_SHOWN,
    )


def test_the_count_the_reply_states_must_be_the_expected_count() -> None:
    item = item_of()
    right = exact.check_list(item, lambda i: answer(item.expected))
    assert right.right is True and right.total_right is True and right.page_right is True
    wrong = exact.check_list(item, lambda i: answer(item.expected, total=3))
    assert wrong.right is False and wrong.total_right is False
    assert wrong.causes == ("total",)


def test_the_first_page_is_the_head_of_the_expected_list() -> None:
    ids = [f"rig/1/1/{n}" for n in range(1, 61)]
    item = item_of(ids)
    head = exact.check_list(item, lambda i: answer(ids, pages=[ids[:FIRST_ROW_SHOWN]]))
    assert head.right is True and head.page_right is True
    shifted = exact.check_list(item, lambda i: answer(ids, pages=[ids[1 : FIRST_ROW_SHOWN + 1]]))
    short = exact.check_list(item, lambda i: answer(ids, pages=[ids[:10]]))
    stray = exact.check_list(
        item, lambda i: answer(ids, pages=[[*ids[: FIRST_ROW_SHOWN - 1], "sama/9"]])
    )
    for result in (shifted, short, stray):
        assert result.right is False and result.page_right is False
        assert result.causes == ("page",)


def test_a_metre_family_is_paged_row_by_row() -> None:
    item = item_of(["rig/1/1/1", "rig/2/1/1", "sama/4"], style="main_family", kind="metre")
    rows = [["rig/1/1/1", "sama/4"], ["rig/2/1/1"]]
    ids = [m for row in rows for m in row]
    assert exact.check_list(item, lambda i: answer(ids, pages=rows)).right is True
    turned = exact.check_list(item, lambda i: answer(ids, pages=[["sama/4", "rig/1/1/1"], rows[1]]))
    assert turned.page_right is False and turned.causes == ("page",)


def test_a_reader_of_ids_only_leaves_the_count_and_the_pages_unchecked() -> None:
    result = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"])
    assert result.right is True
    assert result.total_right is None and result.page_right is None


@dataclass(frozen=True)
class Row:
    name: str
    mantra_ids: tuple[str, ...]


def test_c_s_list_route_as_the_reader_gives_the_count_and_the_pages() -> None:
    tables: dict[ListKind, list[Row]] = {
        "deity": [Row("Testadeva", (*(f"rig/1/1/{n}" for n in range(1, 61)), "sama/7"))]
    }

    def lookup(kind: ListKind, text: str) -> list[Row]:
        return tables.get(kind, []) if "testadeva" in text.casefold() else []

    read = exact.list_reader(list_finder(parse_list_request, lookup))
    rig = [f"rig/1/1/{n}" for n in range(1, 61)]
    asked = item_of(rig, vedas=["rig"]).model_copy(
        update={"text": "Which mantras of the Rigveda have Testadeva as their deity?"}
    )
    got = read(asked)
    assert isinstance(got, ListAnswer)
    assert got.total == 60 and got.pages == (tuple(rig[:FIRST_ROW_SHOWN]),)
    assert exact.check_list(asked, read).right is True
    nothing = asked.model_copy(update={"text": "What does Testadeva teach?"})
    assert read(nothing) is None


def test_c_s_list_route_gives_each_row_with_its_own_count_and_page() -> None:
    own = tuple(f"rig/1/1/{n}" for n in range(1, 13))
    others = [Row(f"Otherdeva{n}", (f"sama/{n}",)) for n in range(1, 7)]

    def lookup(kind: ListKind, text: str) -> list[Row]:
        return [others[0], Row("Testadeva", own), *others[1:]] if kind == "deity" else []

    read = exact.list_reader(list_finder(parse_list_request, lookup))
    asked = item_of(own).model_copy(update={"text": "Which mantras have Testadeva as their deity?"})
    got = read(asked)
    assert isinstance(got, ListAnswer)
    second = got.rows[1]
    assert (second.name, second.count, second.first_page) == ("Testadeva", 12, OTHER_ROW_SHOWN)
    assert second.page == own[:OTHER_ROW_SHOWN]
    assert got.rows[-1].count is None and got.rows[-1].page == ()  # the 7th row is not shown
    result = exact.check_list(asked, read)
    assert result.right is True and result.other_forms == 6


def test_the_report_counts_each_cause_over_a_kind() -> None:
    results = [
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"]),
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]),
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2"]),
        exact.check_list(item_of(), lambda i: None),
    ]
    deity = exact.report(results)["deity"]
    assert deity["share"] == deity["share_all"] == 0.25
    assert deity["causes"] == {"extra": 2, "missing": 1, "not_a_list": 1}
    assert deity["with_extras"] == [results[1].iid, results[2].iid]
    assert "extras_fail" not in deity and "extras_note" not in deity


def test_the_report_names_the_lists_with_other_forms_or_a_hidden_own_row() -> None:
    others = [row(f"Otherdeva{n}", [f"rig/9/{n}/1"], first=n == 0) for n in range(6)]
    hidden = rows_answer(*others, row("Testadeva", OWN, first=False, shown=False))
    beside = rows_answer(row("Testadeva", OWN), row("Otherdeva", ["sama/9"], first=False))
    alone = rows_answer(row("Testadeva", OWN))
    results = [
        exact.check_list(item_of().model_copy(update={"iid": f"l{n}"}), lambda i, a=a: a)
        for n, a in enumerate((hidden, beside, alone), 1)
    ]
    deity = exact.report(results)["deity"]
    assert deity["share"] == 1.0
    assert deity["with_other_forms"] == ["l1", "l2"] and deity["own_row_hidden"] == ["l1"]
    metre = exact.report([exact.check_list(item_of(kind="metre"), lambda i: list(OWN))])
    assert "with_other_forms" not in metre["metre"]


def test_the_command_names_extras_other_forms_and_hidden_own_rows() -> None:
    from vedic.evals import cli

    with_extra = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"])
    whole = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"])
    beside = exact.check_list(
        item_of(),
        lambda i: rows_answer(row("Testadeva", OWN), row("Other", ["sama/9"], first=False)),
    )
    assert cli._extras_line(exact.report([whole])["deity"]) == ""
    assert cli._extras_line(exact.report([with_extra, beside])["deity"]) == (
        "1 list(s) hold an extra mantra: each is wrong; "
        "1 list(s) show other stored names too: named, not wrong (#265)"
    )
