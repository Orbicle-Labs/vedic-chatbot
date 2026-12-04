"""`exact-v0` (task D2.9): drawing the items, checking them against session B's exact index, and
the report. Invented mantras with invented Devanagari syllables; no library, no model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.evals import cli, exact, runner
from vedic.evals.exact import ExactItem, MantraFacts
from vedic.search.exact import MantraText, MantraTextIndex

app_runner = CliRunner()
# As on GitHub's runner: colour on and a narrow screen, where Typer's usage box would colour
# and wrap an error. Every message a test reads must come through as plain text.
GITHUB_LIKE = {"FORCE_COLOR": "1", "COLUMNS": "60", "TERM": "xterm-256color"}

SYLLABLES = "कखगघचछजझटठडढतथदधनपफबभमयरलवशसह"


def invented_text(seed: int, words: int = 6) -> str:
    """Invented Devanagari words, different for every seed."""
    out = []
    for w in range(words):
        letters = [SYLLABLES[(seed * 7 + w * 3 + i * 5) % len(SYLLABLES)] for i in range(4)]
        out.append("".join(letters))
    return " ".join(out) + " ।"


def facts() -> list[MantraFacts]:
    ids = [
        *(f"rig/1/{s}/{m}" for s in (1, 2) for m in (1, 2, 3)),
        "sama/1",
        "sama/2",
        "yajur/1/1",
        "yajur/1/2",
        "atharva/1/1/0/1",
        "atharva/1/1/0/2",
        # A paryaya mantra outside kands 14 to 18: D-66 (#224, #225) leaves out every
        # Atharvaveda mantra of those kands by its ID, and these lists expect it listed.
        "atharva/13/1/1/1",
    ]
    rows = []
    for n, mantra_id in enumerate(ids):
        text = invented_text(n)
        rows.append(
            MantraFacts(
                mantra_id=mantra_id,
                text=text,
                text_accented=text,
                pada=text.replace(" ", " । ", 1),
                deity="कलप, खगम" if n % 2 else "कलप",
                seer="तथद" if n < 4 else "पफब",
                metre="मयर",
            )
        )
    # sama/2 repeats rig/1/1/1's text: a same-text twin
    rows[7] = rows[7].model_copy(
        update={"text": rows[0].text, "text_accented": rows[0].text, "pada": rows[0].pada}
    )
    return rows


def index_of(rows: list[MantraFacts]) -> MantraTextIndex:
    return MantraTextIndex(MantraText(r.mantra_id, r.text, r.pada) for r in rows)


# ---------------------------------------------------------------- references


def test_a_typed_reference_leaves_out_an_atharvaveda_paryaya_of_zero() -> None:
    assert exact.typed_numbers("atharva/1/1/0/2") == (1, 1, 2)
    assert exact.typed_numbers("atharva/15/1/1/1") == (15, 1, 1, 1)
    assert exact.typed_numbers("rig/10/129/1") == (10, 129, 1)


def test_the_styles_write_a_reference_as_people_type_it() -> None:
    styles = exact.reference_styles("rig", (1, 2, 3))
    assert styles["abbr"] == ("en", "What does RV 1.2.3 say?")
    assert styles["hindi_digits"] == ("hi", "ऋग्वेद १.२.३ का अर्थ क्या है?")
    assert styles["hindi_ke_ka"] == ("hi", "ऋग्वेद के मंडल १ के सूक्त २ का मंत्र ३ क्या कहता है?")
    assert styles["roman_hindi"] == ("hi_roman", "rigved mandal 1 sukt 2 mantra 3 ka arth kya hai?")
    assert "hindi_ke_ka" not in exact.reference_styles("sama", (12,))


def test_session_bs_index_reaches_the_mantra_of_the_main_styles() -> None:
    rows = facts()
    index = index_of(rows)
    items = exact.reference_items([r.mantra_id for r in rows])
    results = {(i.style, i.expected): exact.check_reference(i, index) for i in items}
    for style in ("abbr", "name", "labels_en", "hindi_digits", "hindi_labels"):
        assert results[(style, ("atharva/1/1/0/2",))].right, style
        assert results[(style, ("rig/1/2/3",))].right, style


def test_reference_items_hold_every_veda_and_whole_hymns_and_are_drawn_the_same_way_twice() -> None:
    ids = [r.mantra_id for r in facts()]
    items = exact.reference_items(ids)
    assert items == exact.reference_items(list(reversed(ids)))
    single = {i.expected[0].split("/")[0] for i in items if len(i.expected) == 1}
    assert single == {"rig", "sama", "yajur", "atharva"}
    hymn = [i for i in items if i.style == "hymn_abbr" and i.expected[0].startswith("rig/1/2/")]
    assert hymn and hymn[0].expected == ("rig/1/2/1", "rig/1/2/2", "rig/1/2/3")
    assert hymn[0].text == "What does RV 1.2 say?"
    assert [i.iid for i in items[:2]] == ["r0001", "r0002"]


# ---------------------------------------------------------------- pasted text and lists


def test_pasted_text_finds_its_mantra_first_or_the_same_text_elsewhere() -> None:
    rows = facts()
    index = index_of(rows)
    items = exact.pasted_items(rows)
    assert {i.style for i in items} == {"plain", "accented", "pada", "with_question"}
    results = exact.run_items(items, index)
    assert all(r.right for r in results), [r for r in results if not r.right]
    twin = next(r for r, i in zip(results, items, strict=True) if i.expected == ("sama/2",))
    assert twin.first == "rig/1/1/1"  # the same text, found first in the Rigveda


def test_a_pasted_pada_text_expects_every_mantra_with_the_same_pada_text() -> None:
    rows = facts()
    rows[9] = rows[9].model_copy(update={"pada": rows[8].pada})  # yajur/1/2 shares yajur/1/1's
    index = index_of(rows)
    items = [i for i in exact.pasted_items(rows) if i.style == "pada"]
    shared = next(i for i in items if i.expected[0] == "yajur/1/2")
    assert shared.expected == ("yajur/1/2", "yajur/1/1")
    result = exact.check_pasted(shared, index)
    assert result.right and result.first == "yajur/1/1"
    own = next(i for i in items if i.expected[0] == "rig/1/2/1")
    assert own.expected == ("rig/1/2/1",)


def test_a_list_holds_every_mantra_whose_field_names_it_exactly() -> None:
    items = exact.list_items(facts())
    deity = {i.name: i for i in items if i.kind == "deity"}
    assert set(deity) == {"कलप", "खगम"}
    assert len(deity["कलप"].expected) == 13  # every mantra: none is shifted by A's rule
    assert deity["खगम"].expected[0] == "rig/1/1/2"
    seer = {i.name: i.expected for i in items if i.kind == "seer"}
    assert seer["तथद"] == ("rig/1/1/1", "rig/1/1/2", "rig/1/1/3", "rig/1/2/1")
    assert all(2 <= len(i.expected) <= exact.WORD_MAX_MANTRAS for i in items if i.kind == "word")


def test_a_deity_item_is_one_stored_form_with_the_mantras_of_each_of_its_spellings() -> None:
    # #265: a final visarga is no other form to session A's reader, so it is one row and one
    # item, asked by its commonest spelling. Invented names.
    rows = [
        *facts(),
        MantraFacts(mantra_id="rig/2/1/1", deity="कलपः"),
        MantraFacts(mantra_id="rig/2/1/2", deity="कलपः"),
    ]
    deity = {i.name: i.expected for i in exact.list_items(rows) if i.kind == "deity"}
    assert set(deity) == {"कलप", "खगम"}
    assert {"rig/2/1/1", "rig/2/1/2"} <= set(deity["कलप"]) and len(deity["कलप"]) == 15
    assert exact.name_forms({"कलपः": ["a"], "कलप": ["b", "c"]}) == {"कलप": ["कलप", "कलपः"]}


def test_lists_leave_out_the_mantras_session_a_finds_shifted() -> None:
    # Session A's rule leaves out the two kand-14 mantras both ways: D-59 by their signs (a
    # deity cell holding a metre name, a metre cell holding a seer name; "मयर" is a metre 13
    # times, "तथद" a seer 4 times), and D-66 by their kand (14 to 18). Kand 20 stays listed.
    rows = [
        *facts(),
        MantraFacts(mantra_id="atharva/14/1/1", deity="मयर", seer="घङच", metre="तथद"),
        MantraFacts(mantra_id="atharva/14/1/2", deity="मयर", seer="घङच", metre="तथद"),
        MantraFacts(mantra_id="atharva/20/1/1", deity="कलप"),
    ]
    assert exact.shifted_ids(rows) == {"atharva/14/1/1", "atharva/14/1/2"}
    items = exact.list_items(rows)
    deity = {i.name: i.expected for i in items if i.kind == "deity"}
    assert "मयर" not in deity  # its only deity mantras are the shifted ones
    assert "atharva/20/1/1" in deity["कलप"]
    assert "घङच" not in {i.name for i in items if i.kind == "seer"}
    assert "atharva/14/1/1" not in {m for i in items if i.kind != "word" for m in i.expected}


def test_a_left_out_mantra_counts_under_the_fields_a_second_source_confirms() -> None:
    # D-70 on 4 Dec (#283), as session A's lists read it: a left-out mantra's confirmed field
    # holds the corrected value; one with no confirmed field stays out of every name list.
    from vedic.library.corrections import Correction

    rows = [
        *facts(),
        MantraFacts(mantra_id="atharva/14/1/1", deity="मयर", seer="घङच", metre="तथद"),
        MantraFacts(mantra_id="atharva/14/1/2", deity="मयर", seer="घङच", metre="तथद"),
    ]
    fix = Correction("atharva/14/1/1", "deity", "कलप", "Rishi", "invented-record")
    listed, left_out = exact.listed_facts(rows, [fix])
    assert left_out == {"atharva/14/1/2"}
    fixed = next(f for f in listed if f.mantra_id == "atharva/14/1/1")
    assert (fixed.deity, fixed.seer, fixed.metre) == ("कलप", None, None)
    items = exact.list_items(rows, [fix])
    deity = {i.name: i.expected for i in items if i.kind == "deity"}
    assert "atharva/14/1/1" in deity["कलप"]
    named = {m for i in items if i.kind != "word" for m in i.expected}
    assert "atharva/14/1/2" not in named
    # Without a fix both stay out, as before D-70.
    assert exact.listed_facts(rows)[1] == {"atharva/14/1/1", "atharva/14/1/2"}


def test_the_fixes_are_asked_with_the_name_words_of_the_mantras_outside_the_left_out_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #313: session A's `detail_corrections` takes the word keys of the stored names outside
    # the left-out mantras, as `lib_read.list_index` builds them. A left-out mantra's own cells
    # never count among them.
    import vedic.db.lib_read as lib_read
    from vedic.library.corrections import known_words
    from vedic.library.shifted import DetailCells

    rows = [
        *facts(),
        MantraFacts(mantra_id="atharva/14/1/1", deity="मयर", seer="घङच", metre="तथद"),
    ]
    monkeypatch.setattr(exact, "shifted_ids", lambda facts: {"atharva/14/1/1"})
    asked: list[tuple[list[str], object]] = []

    def detail_corrections(engine: object, mantras: list[MantraFacts], known: object) -> list[str]:
        asked.append(([m.mantra_id for m in mantras], known))
        return []

    monkeypatch.setattr(lib_read, "detail_corrections", detail_corrections)
    assert exact.read_fixes(rows, engine=object()) == []
    outside = [DetailCells(f.mantra_id, f.seer, f.deity, f.metre) for f in facts()]
    assert asked == [(["atharva/14/1/1"], known_words(outside))]


def test_every_list_is_asked_in_hindi_english_and_roman_hindi() -> None:
    items = exact.list_items(facts())
    asked = {(i.kind, i.language) for i in items}
    for kind in ("deity", "seer", "metre"):
        assert {lang for k, lang in asked if k == kind} == {"hi", "en", "hi_roman"}
    assert {lang for k, lang in asked if k == "word"} == {"hi", "en", "hi_roman"}
    english = next(i for i in items if i.kind == "deity" and i.language == "en" and i.name == "कलप")
    assert english.text == "Which mantras have Kalapa as their deity?"
    assert exact.roman_name("खगम") == "khagama"
    # a word in Roman letters keeps its IAST marks, so it is an exact form (C on #78);
    # a word whose IAST has no mark is asked in Devanagari, in quotes
    assert exact.word_in_roman("खगीम्") == "khagīm"
    assert exact.word_in_roman("कलप") == "'कलप'"
    word = next(i for i in items if i.kind == "word" and i.language == "en")
    assert word.text == f"Which mantras contain the word {exact.word_in_roman(word.name)}?"


def test_a_main_metre_expects_its_family_and_a_variant_itself_only() -> None:
    # D-58 by session A's keys: a main metre's family is every stored name that holds it
    families = exact.metre_families(["कखग", "चछकखग", "कखगजझ", "टठड", "कख"])
    assert set(families) == {"कख", "टठड"}
    assert families["कख"][0] == "कख" and set(families["कख"]) == {"कख", "कखग", "कखगजझ", "चछकखग"}
    assert families["टठड"] == ["टठड"]
    # two stored spellings of one name, an anusvara and the nasal consonant, are one key
    assert exact.metre_key("कंक") == exact.metre_key("कङ्क")
    rows = [
        MantraFacts(mantra_id="rig/1/1/1", metre="कख"),
        MantraFacts(mantra_id="rig/1/1/2", metre="चछकख"),
        MantraFacts(mantra_id="rig/1/1/3", metre="चछकख"),
        MantraFacts(mantra_id="sama/4", metre="कख"),
    ]
    items = [i for i in exact.list_items(rows) if i.kind == "metre"]
    main = {i.expected for i in items if i.style == "main_family"}
    assert main == {("rig/1/1/1", "rig/1/1/2", "rig/1/1/3", "sama/4")}
    variant = {(i.name, i.expected) for i in items if i.style == "variant"}
    assert variant == {("चछकख", ("rig/1/1/2", "rig/1/1/3"))}


def item_of(style: str = "stored_name", kind: str = "deity") -> ExactItem:
    return ExactItem.model_validate(
        {
            "iid": "l1",
            "kind": kind,
            "style": style,
            "language": "hi",
            "text": "?",
            "expected": ("rig/1/1/1", "sama/2"),
            "name": "कलप",
        }
    )


def test_a_list_is_right_when_it_holds_the_expected_mantras_in_order_and_no_other() -> None:
    item = item_of()
    assert exact.check_list(item, None).right is None
    assert exact.check_list(item, lambda i: ["rig/1/1/1", "sama/2"]).right
    # #265, the lead's answer of 4 Dec: a mantra not expected makes a deity list wrong too.
    more = exact.check_list(item, lambda i: ["rig/1/1/1", "rig/1/1/2", "sama/2"])
    assert not more.right and more.extra == 1 and more.causes == ("extra",)
    turned = exact.check_list(item, lambda i: ["sama/2", "rig/1/1/1"])
    assert not turned.right
    short = exact.check_list(item, lambda i: ["rig/1/1/1"])
    assert not short.right and short.missing == 1
    not_a_list = exact.check_list(item, lambda i: None)
    assert not_a_list.right is False


def test_a_family_may_come_row_by_row_but_never_with_a_shifted_mantra() -> None:
    family = exact.check_list(item_of("main_family", "metre"), lambda i: ["sama/2", "rig/1/1/1"])
    assert family.right
    held = ["rig/1/1/1", "sama/2", "atharva/15/1/1"]
    left_out = {"atharva/15/1/1"}  # session A's left-out set (D-59, D-66), given here
    shifted = exact.check_list(item_of(), lambda i: held, left_out)
    assert not shifted.right and shifted.left_in == 1
    # Without A's set no left-out mantra is counted; the mantra is still one not expected (4.2).
    counted = exact.check_list(item_of(), lambda i: held)
    assert counted.left_in == 0 and counted.causes == ("extra",)
    word = exact.check_list(
        item_of(kind="word"), lambda i: ["rig/1/1/1", "sama/2", "atharva/15/1/1"], left_out
    )
    assert word.left_in == 0 and "left_in" not in word.causes  # D-59 leaves pada words alone


def test_the_report_gives_each_kind_against_its_target_and_the_failed_ids() -> None:
    results = [
        exact.Result(iid="r1", kind="reference", style="abbr", right=True),
        exact.Result(iid="r2", kind="reference", style="iast", right=False),
        exact.Result(iid="p1", kind="pasted", style="plain", right=True),
        exact.Result(iid="l1", kind="deity", style="stored_name", right=None),
    ]
    kinds = exact.report(results)
    assert kinds["reference"]["share"] == 0.5 and kinds["reference"]["met"] is False
    assert kinds["reference"]["failed"] == ["r2"]
    assert kinds["reference"]["styles"]["iast"] == {"n": 1, "share": 0.0}
    assert kinds["pasted"]["met"] is True
    assert kinds["deity"]["checked"] == 0 and kinds["deity"]["share"] is None


def test_accented_pastes_are_reported_but_kept_outside_the_target() -> None:
    results = [
        exact.Result(iid="p1", kind="pasted", style="plain", right=True),
        exact.Result(iid="p2", kind="pasted", style="accented", right=False),
    ]
    pasted = exact.report(results)["pasted"]
    assert pasted["share"] == 1.0 and pasted["met"] is True
    assert pasted["share_all"] == 0.5 and pasted["failed"] == ["p2"]
    assert "#65" in pasted["outside_target"]["accented"]


# ---------------------------------------------------------------- vedic eval exact


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[MantraFacts]:
    rows = facts()
    monkeypatch.setattr(exact, "REFERENCES_FILE", tmp_path / "exact_v0_references.jsonl")
    monkeypatch.setattr(exact, "local_dir", lambda: tmp_path / "exact-v0")
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "reports" / "runs")
    monkeypatch.setattr(exact, "read_facts", lambda engine=None: rows)
    monkeypatch.setattr(exact, "read_fixes", lambda facts, engine=None: [])
    import vedic.search.build as search_build

    monkeypatch.setattr(search_build, "exact_index", lambda scope: index_of(rows))
    monkeypatch.setattr(cli, "_list_reader", lambda scope: None)  # C's route not yet wired
    return rows


def test_with_c_s_list_route_the_list_items_are_checked_too(
    built: list[MantraFacts], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reader(item: ExactItem) -> list[str] | None:
        return list(item.expected) if item.language == "hi" else None  # Hindi only, invented

    monkeypatch.setattr(cli, "_list_reader", lambda scope: reader)
    app_runner.invoke(cli.app, ["exact-build", "--max-usd", "0"], env=GITHUB_LIKE)
    result = app_runner.invoke(cli.app, ["exact", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    [path] = (tmp_path / "reports" / "exact").glob("*.json")
    deity = json.loads(path.read_text(encoding="utf-8"))["kinds"]["deity"]
    assert deity["checked"] == deity["n"] == 6
    assert deity["languages"] == {
        "en": {"n": 2, "share": 0.0},
        "hi": {"n": 2, "share": 1.0},
        "hi_roman": {"n": 2, "share": 0.0},
    }


def test_exact_build_and_run_need_no_model_and_write_a_report_of_ids_only(
    built: list[MantraFacts], tmp_path: Path
) -> None:
    result = app_runner.invoke(cli.app, ["exact-build", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    assert "From 13 mantras" in result.output
    result = app_runner.invoke(cli.app, ["exact", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    assert "pasted" in result.output and "target 0.95" in result.output
    assert "waits for C's list route on main" in result.output
    [path] = (tmp_path / "reports" / "exact").glob("*.json")
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["kinds"]["pasted"]["share"] == 1.0
    assert not any(ch in path.read_text(encoding="utf-8") for ch in SYLLABLES)
