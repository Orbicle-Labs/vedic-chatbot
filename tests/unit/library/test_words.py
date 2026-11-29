"""The pada word index (task A2.1): rows from a pada text, on invented text."""

from __future__ import annotations

from vedic.db import kb_tables as kb
from vedic.library.words import changed_mantras, word_rows


def test_every_word_of_the_pada_gets_a_row_in_order() -> None:
    rows = word_rows("rig/1/1/1", "कलम् । वनऽधरः । पुन: ॥ १.२॥")
    assert [(r["position"], r["form"]) for r in rows] == [
        (1, "कलम्"),
        (2, "वनऽधरः"),
        (3, "पुनः"),  # a colon after Devanagari is the visarga
    ]
    assert {r["mantra_id"] for r in rows} == {"rig/1/1/1"}


def test_the_search_key_drops_accents_and_the_avagraha_but_the_form_keeps_them() -> None:
    [row] = word_rows("rig/1/1/1", "व॒नऽध॑रः ॥")
    assert row["form"] == "वनऽधरः"  # accents are not part of the pada column
    assert row["search_key"] == "वनधरः"


def test_a_mantra_without_pada_text_has_no_rows() -> None:
    assert word_rows("sama/1", "") == []


def test_only_new_changed_or_gone_mantras_are_rewritten() -> None:
    wanted = {
        "rig/1/1/1": word_rows("rig/1/1/1", "कलम् । वनऽधरः ॥"),
        "rig/1/1/2": word_rows("rig/1/1/2", "पुनः ॥"),
        "rig/1/1/3": word_rows("rig/1/1/3", "कलम् ॥"),
    }
    stored = {
        "rig/1/1/1": [(1, "कलम्", "कलम्"), (2, "वनऽधरः", "वनधरः")],  # the same
        "rig/1/1/2": [(1, "पुन", "पुन")],  # changed
        "rig/9/9/9": [(1, "कलम्", "कलम्")],  # gone
    }
    assert changed_mantras(wanted, stored) == ["rig/1/1/2", "rig/1/1/3", "rig/9/9/9"]
    assert (
        changed_mantras(
            wanted,
            {
                k: [(r["position"], r["form"], r["search_key"]) for r in v]
                for k, v in wanted.items()
            },
        )
        == []
    )


def test_the_table_lives_in_kb_and_points_at_lib_mantras() -> None:
    assert kb.pada_words.schema == "kb"
    [fk] = kb.pada_words.foreign_keys
    assert fk.target_fullname == "lib.mantras.mantra_id"
    assert [c.name for c in kb.pada_words.primary_key] == ["mantra_id", "position"]
