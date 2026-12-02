"""4.2: exact-v0 scores a list answer whole: missing, unexpected, duplicate and wrong-Veda
mantras, the count the reply states, and the first page shown. Invented IDs and names only."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from vedic.answer.lists import FIRST_ROW_SHOWN, list_finder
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


def test_an_extra_in_a_deity_or_seer_list_is_counted_and_named_but_fails_nothing() -> None:
    # The lead's decision of 2 Dec (#265): count only, until session A's proposal is decided.
    for kind in ("deity", "seer"):
        listed = ["rig/1/1/1", "rig/1/1/2", "sama/2"]
        result = exact.check_list(item_of(kind=kind), lambda i, listed=listed: listed)
        assert result.right is True
        assert (result.missing, result.extra) == (0, 1)
        assert result.causes == ("extra",)


def test_an_extra_in_a_metre_or_word_list_still_fails_it() -> None:
    for kind, style in (("metre", "variant"), ("word", "pada_form")):
        result = exact.check_list(
            item_of(kind=kind, style=style), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]
        )
        assert result.right is False and result.causes == ("extra",)


def test_a_count_or_first_page_that_differs_only_by_the_extras_fails_nothing() -> None:
    ids = [f"rig/1/1/{n}" for n in range(1, 61)]
    expected = [m for m in ids if m != "rig/1/1/3"]  # rig/1/1/3 is the extra
    item = item_of(expected)
    with_extra = answer(ids, total=60, pages=[ids[:FIRST_ROW_SHOWN]])
    result = exact.check_list(item, lambda i: with_extra)
    assert result.right is True and result.causes == ("extra",)
    assert result.total_right is True and result.page_right is True
    # A count that matches neither the expected list nor what is listed still fails.
    off = exact.check_list(item, lambda i: answer(ids, total=58, pages=[ids[:FIRST_ROW_SHOWN]]))
    assert off.right is False and off.causes == ("extra", "total")
    # So does a first page that is not the head of the list with its extras.
    later = exact.check_list(item, lambda i: answer(ids, pages=[ids[1 : FIRST_ROW_SHOWN + 1]]))
    assert later.right is False and later.causes == ("extra", "page")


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


def test_the_report_counts_each_cause_over_a_kind() -> None:
    results = [
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"]),
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]),
        exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2"]),
        exact.check_list(item_of(), lambda i: None),
    ]
    deity = exact.report(results)["deity"]
    assert deity["share"] == deity["share_all"] == 0.5  # the list with only an extra is right
    assert deity["causes"] == {"extra": 2, "missing": 1, "not_a_list": 1}
    assert deity["with_extras"] == [results[1].iid, results[2].iid]
    assert deity["extras_fail"] is False and "#265" in deity["extras_note"]


def test_the_report_says_extras_still_fail_a_metre_list() -> None:
    result = exact.check_list(
        item_of(kind="metre", style="variant"), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]
    )
    metre = exact.report([result])["metre"]
    assert metre["extras_fail"] is True and metre["share"] == 0.0


def test_the_command_names_the_lists_with_extras_under_a_share_that_looks_whole() -> None:
    """The lead's "count only" (2 Dec): deity can read 60 of 60 while lists hold extras. The
    printed line says how many, so the full share never hides what waits for #265."""
    from vedic.evals import cli

    with_extra = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"])
    whole = exact.check_list(item_of(), lambda i: ["rig/1/1/1", "sama/2"])
    deity = exact.report([with_extra, whole])["deity"]
    assert deity["share"] == 1.0
    assert cli._extras_line(deity) == (
        "1 list(s) hold an extra mantra: counted and named, not failed, until #265"
    )
    assert cli._extras_line(exact.report([whole])["deity"]) == ""
    metre = exact.check_list(
        item_of(kind="metre", style="variant"), lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"]
    )
    assert cli._extras_line(exact.report([metre])["metre"]) == (
        "1 list(s) hold an extra mantra: each is wrong"
    )
