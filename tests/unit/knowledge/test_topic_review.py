"""The reviewed topic sheet into version 1 (A2.3, #109). Invented topics and labels only."""

from __future__ import annotations

import pytest

from vedic.knowledge.topic_review import (
    apply_review,
    import_problems,
    read_edits,
)
from vedic.knowledge.topics import Topic, TopicListOutput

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
