"""The reviewed topic sheet into version 1 (A2.3, #109). Invented topics and labels only."""

from __future__ import annotations

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from vedic.knowledge import cards_run, topics_run
from vedic.knowledge.for_search import CURRENT_TOPICS, FIRST_TOPICS
from vedic.knowledge.topic_review import (
    apply_review,
    import_problems,
    read_added,
    read_edits,
    read_reworded,
    read_settled,
    read_sheet,
    summary,
)
from vedic.knowledge.topics import Topic, TopicListOutput, problems
from vedic.library import cli as lib_cli

DIGITS = "०१२३४५६७८९"


def _hi(n: int) -> str:
    return "विषय " + "".join(DIGITS[int(d)] for d in str(n))


def _draft(size: int = 310) -> TopicListOutput:
    """Ten main areas, the rest under them: an invented list the size of a real one."""
    return TopicListOutput(
        topics=[
            Topic(
                id=f"t{n:03d}",
                parent=None if n <= 10 else f"t{(n % 10) + 1:03d}",
                label_hi=_hi(n),
                label_en=f"Topic {n}",
                label_roman=f"vishay {n}",
            )
            for n in range(1, size + 1)
        ]
    )


def _sheet(draft: TopicListOutput, **edits: tuple[str, str, str]) -> list[dict[str, str]]:
    """The draft's sheet, every row kept, with (keep, new_label, note) for the IDs given."""
    rows = []
    for t in draft.topics:
        keep, new_label, note = edits.get(t.id, ("yes", "", ""))
        rows.append(
            {
                "id": t.id,
                "parent": t.parent or "",
                "label_hi": t.label_hi,
                "label_en": t.label_en,
                "label_roman": t.label_roman,
                "keep": keep,
                "new_label": new_label,
                "note": note,
            }
        )
    return rows


def _row(note: str, keep: str = "yes", new_label: str = "") -> dict[str, str]:
    return {"id": "t050", "keep": keep, "new_label": new_label, "note": note}


def test_a_note_is_read_part_by_part_and_a_free_reason_is_kept_as_a_comment() -> None:
    edits = read_edits(
        _row("move under t003; label_en: River banks; label_roman: nadi tat; fits the area better")
    )
    assert (edits.keep, edits.move_under, edits.label_en, edits.label_roman) == (
        True,
        "t003",
        "River banks",
        "nadi tat",
    )
    assert edits.comments == ("fits the area better",) and edits.duplicate_of is None
    removed = read_edits(_row("duplicate of t049; too narrow", keep="no"))
    assert (removed.keep, removed.duplicate_of, removed.reasons) == (False, "t049", ("too narrow",))
    assert read_edits(_row("UNSURE: the passages decide")).unsure == "the passages decide"
    assert read_edits(_row("")) == read_edits(_row(" ; "))


def test_a_keep_other_than_yes_or_no_fails_loudly() -> None:
    with pytest.raises(ValueError, match="t050: keep"):
        read_edits(_row("", keep="maybe"))


def test_the_review_removes_folds_moves_and_relabels_and_keeps_every_id() -> None:
    draft = _draft()
    sheet = _sheet(
        draft,
        t020=("no", "", "duplicate of t030; a free reason"),
        t021=("no", "", "not a theme"),
        t022=("yes", "नया विषय", "move under t005; label_en: A Better Name"),
    )
    imported = apply_review(draft, sheet)
    assert import_problems(draft, imported) == []
    ids = [t.id for t in imported.output.topics]
    assert len(ids) == 308 and "t020" not in ids and "t021" not in ids
    assert imported.removed == {"t020": "t030", "t021": None}
    t022 = next(t for t in imported.output.topics if t.id == "t022")
    assert (t022.parent, t022.label_hi, t022.label_en, t022.label_roman) == (
        "t005",
        "नया विषय",
        "A Better Name",
        "vishay 22",
    )
    assert imported.changed == {"t022": ("parent", "label_hi", "label_en")}
    # a card written on the draft reads its topics through the import
    assert [imported.card_topic(t) for t in ("t020", "t021", "t022", "t999")] == [
        "t030",
        None,
        "t022",
        None,
    ]


def test_an_unsure_row_stays_as_the_draft_had_it_until_it_is_settled() -> None:
    draft = _draft()
    sheet = _sheet(draft, t040=("no", "", "UNSURE: may be too narrow"))
    left = apply_review(draft, sheet)
    assert left.unsure == ("t040",) and "t040" not in left.removed
    assert any(t.id == "t040" for t in left.output.topics)
    taken = apply_review(draft, sheet, settled={"t040": True})
    assert taken.unsure == () and taken.removed == {"t040": None}
    kept = apply_review(draft, sheet, settled={"t040": False})
    assert kept.unsure == () and any(t.id == "t040" for t in kept.output.topics)


def test_a_sheet_that_does_not_hold_the_drafts_rows_fails_before_any_edit() -> None:
    draft = _draft()
    sheet = _sheet(draft)
    with pytest.raises(ValueError, match="310 rows"):
        apply_review(_draft(311), sheet)
    sheet[5] = {**sheet[5], "label_en": "Changed in the wrong column"}
    with pytest.raises(ValueError, match="row t006"):
        apply_review(draft, sheet)


def test_added_themes_take_the_next_ids_and_are_checked_like_the_rest() -> None:
    draft = _draft()
    new = Topic(id="t311", parent="t002", label_hi="नई बात", label_en="New", label_roman="nayi")
    imported = apply_review(draft, _sheet(draft), added=[new])
    assert imported.output.topics[-1].id == "t311" and import_problems(draft, imported) == []
    skipped = apply_review(draft, _sheet(draft), added=[new.model_copy(update={"id": "t315"})])
    assert any("not ['t311']" in p for p in import_problems(draft, skipped))


def test_the_import_check_finds_a_lost_parent_a_lost_fold_and_a_repeated_label() -> None:
    draft = _draft()
    sheet = _sheet(
        draft,
        t002=("no", "", "too broad"),  # a main area whose children stay
        t030=("no", "", "duplicate of t031"),
        t031=("no", "", "not neutral"),  # so t030 folds into nothing
        t040=("yes", _hi(41), ""),  # the same Hindi label as t041
    )
    found = import_problems(draft, apply_review(draft, sheet))
    assert any(p.startswith("t011: its parent t002") for p in found)
    assert "t030: a duplicate of t031, which is not kept" in found
    assert "t041: label_hi repeats that of t040" in found


def test_a_settled_id_the_sheet_does_not_mark_unsure_fails_loudly() -> None:
    draft = _draft()
    with pytest.raises(ValueError, match=r"settled names \['t041'\]"):
        apply_review(draft, _sheet(draft), settled={"t041": True})


def test_the_summary_gives_ids_and_counts_and_no_label() -> None:
    draft = _draft()
    sheet = _sheet(
        draft,
        t020=("no", "", "duplicate of t030"),
        t021=("no", "", "not a theme"),
        t022=("yes", "नया विषय", "label_en: A Better Name; read the area again"),
        t040=("no", "", "UNSURE: may be too narrow"),
    )
    new = Topic(id="t311", parent="t002", label_hi="नई बात", label_en="New", label_roman="nayi")
    lines = summary(draft, apply_review(draft, sheet, added=[new]))
    assert lines == [
        "Draft 310 topics, version 1 309.",
        "Removed 2: t020, t021; of them folded 1: t020 into t030.",
        "Changed 1: parent 0, label_hi 1, label_en 1, label_roman 0",
        "UNSURE, kept as the draft had them: t040.",
        "Added 1: t311.",
        "Notes with a comment to read: t022.",
        "Reworded for the commit check: none.",
    ]
    assert not any(label in line for line in lines for label in ("नया", "Better", "नई"))


def _write_csv(path: Path, rows: list[dict[str, str]], bom: bool = True) -> Path:
    with path.open("w", encoding="utf-8-sig" if bom else "utf-8", newline="") as handle:
        sheet = csv.DictWriter(handle, fieldnames=list(rows[0]))
        sheet.writeheader()
        sheet.writerows(rows)
    return path


def test_the_files_are_read_with_or_without_a_byte_order_mark_and_need_their_columns(
    tmp_path: Path,
) -> None:
    draft = _draft()
    rows = _sheet(draft, t020=("no", "", "not a theme"))
    assert read_sheet(_write_csv(tmp_path / "a.csv", rows)) == rows
    assert read_sheet(_write_csv(tmp_path / "b.csv", rows, bom=False)) == rows
    with pytest.raises(ValueError, match="no column note"):
        read_sheet(
            _write_csv(tmp_path / "c.csv", [{k: v for k, v in rows[0].items() if k != "note"}])
        )
    settled = [{"id": "t040", "take": "Yes", "why": "the lines name it often"}]
    assert read_settled(_write_csv(tmp_path / "s.csv", settled)) == {"t040": True}
    with pytest.raises(ValueError, match="t040: take is 'perhaps'"):
        read_settled(_write_csv(tmp_path / "s2.csv", [{**settled[0], "take": "perhaps"}]))
    added = [
        {
            "id": "t311",
            "parent": "",
            "label_hi": "नई बात",
            "label_en": "New",
            "label_roman": "nayi",
            "why": "12 lines",
        }
    ]
    assert read_added(_write_csv(tmp_path / "n.csv", added)) == [
        Topic(id="t311", parent=None, label_hi="नई बात", label_en="New", label_roman="nayi")
    ]


@pytest.fixture
def taxonomy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """config/taxonomy and the local folders in tmp_path, with the invented draft in it."""
    folder = tmp_path / "taxonomy"
    monkeypatch.setattr(topics_run, "TAXONOMY_DIR", folder)
    monkeypatch.setattr(cards_run, "TAXONOMY_DIR", folder)
    local = SimpleNamespace(local_dir=tmp_path / "local", work_dir=tmp_path / "local" / "work")
    monkeypatch.setattr(lib_cli, "get_settings", lambda: local)
    topics_run.write_taxonomy(_draft(), "invented")
    return tmp_path


def test_the_import_command_checks_then_writes_version_1_with_its_map_from_the_draft(
    taxonomy: Path,
) -> None:
    draft = _draft()
    sheet = _write_csv(
        taxonomy / "reviewed.csv",
        _sheet(
            draft,
            t020=("no", "", "duplicate of t030"),
            t021=("no", "", "too narrow"),
            t040=("no", "", "UNSURE: may be too narrow"),
        ),
    )
    topics = taxonomy / "local" / "work" / "knowledge" / "topics"
    topics.mkdir(parents=True)
    _write_csv(topics / "v1-settled.csv", [{"id": "t040", "take": "no", "why": "many lines"}])
    run = CliRunner()
    checked = run.invoke(lib_cli.app, ["topics-import", "--sheet", str(sheet)])
    assert checked.exit_code == 0, checked.output
    assert "Removed 2: t020, t021" in checked.output and "Nothing written" in checked.output
    assert not (taxonomy / "taxonomy" / "v1.yaml").exists()
    written = run.invoke(lib_cli.app, ["topics-import", "--sheet", str(sheet), "--write"])
    assert written.exit_code == 0, written.output
    v1 = topics_run.load_taxonomy("v1")
    assert len(v1.topics) == 308 and any(t.id == "t040" for t in v1.topics)
    assert cards_run.list_basis("v1") == cards_run.ListBasis(
        "v1-draft", {"t020": "t030", "t021": None}
    )
    assert cards_run.list_basis("v1-draft") == cards_run.ListBasis(None, {})
    assert "reviewed.csv, v1-settled.csv" in (taxonomy / "taxonomy" / "v1.yaml").read_text(
        encoding="utf-8"
    )


def test_the_import_command_writes_nothing_while_a_check_fails(taxonomy: Path) -> None:
    draft = _draft()
    run = CliRunner()
    missing = run.invoke(lib_cli.app, ["topics-import", "--write"])
    assert missing.exit_code == 1 and "No reviewed sheet" in missing.output
    folds_away = _sheet(draft, t030=("no", "", "duplicate of t031"), t031=("no", "", "not neutral"))
    sheet = _write_csv(taxonomy / "reviewed.csv", folds_away)
    failed = run.invoke(lib_cli.app, ["topics-import", "--sheet", str(sheet), "--write"])
    assert failed.exit_code == 1
    assert "Check: t030: a duplicate of t031, which is not kept" in failed.output
    moved = _sheet(draft)
    moved[3] = {**moved[3], "label_en": "Changed in the wrong column"}
    refused = run.invoke(
        lib_cli.app, ["topics-import", "--sheet", str(_write_csv(taxonomy / "m.csv", moved))]
    )
    assert refused.exit_code == 1 and "Refused: row t004" in refused.output
    assert not (taxonomy / "taxonomy" / "v1.yaml").exists()


def test_version_1_in_config_keeps_every_draft_id_it_did_not_remove_and_names_its_draft() -> None:
    draft, v1 = topics_run.load_taxonomy("v1-draft"), topics_run.load_taxonomy(CURRENT_TOPICS)
    basis = cards_run.list_basis(CURRENT_TOPICS)
    kept = {t.id for t in v1.topics}
    assert basis.based_on == FIRST_TOPICS and problems(v1) == []
    assert all(target is None or target in kept for target in basis.removed.values())
    assert {t.id for t in draft.topics} - set(basis.removed) <= kept
    added = [t.id for t in v1.topics if t.id not in {d.id for d in draft.topics}]
    assert added == [f"t{n:03d}" for n in range(393, 393 + len(added))]


def test_a_label_reworded_for_the_commit_check_is_applied_last_and_named(tmp_path: Path) -> None:
    draft = _draft()
    sheet = _sheet(draft, t022=("yes", "नया विषय", ""))
    path = _write_csv(
        tmp_path / "r.csv",
        [{"id": "t022", "label_hi": "नया-विषय", "label_roman": "naya-vishay", "why": "5 words"}],
    )
    imported = apply_review(draft, sheet, reworded=read_reworded(path))
    t022 = next(t for t in imported.output.topics if t.id == "t022")
    assert (t022.label_hi, t022.label_roman) == ("नया-विषय", "naya-vishay")
    assert imported.reworded == ("t022",)
    assert imported.changed == {"t022": ("label_hi", "label_roman")}
    with pytest.raises(ValueError, match=r"reworded names \['t999'\]"):
        apply_review(draft, sheet, reworded={"t999": ("नया", "naya")})
