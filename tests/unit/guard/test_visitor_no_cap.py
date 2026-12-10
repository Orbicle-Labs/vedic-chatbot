"""D-c, the lead's words of 10 Dec: a visitor's question is never refused or limited because of
the day's spend. The mode reader reads the visitor's cap, which is null: no spend turns normal
into approved_only, and a question may always pay."""

from __future__ import annotations

from vedic.guard import modes


def test_with_no_cap_no_spend_changes_the_mode() -> None:
    assert modes.effective_mode("normal", 1e9, None) == "normal"
    assert modes.effective_mode("passages_only", 1e9, None) == "passages_only"
    reader = modes.ModeReader(stored=lambda: "normal", spent=lambda: 1e9, cap=lambda: None)
    assert reader() == "normal" and reader.capped is False


def test_a_mode_a_person_set_stays_and_is_not_called_capped() -> None:
    reader = modes.ModeReader(stored=lambda: "approved_only", spent=lambda: 1e9, cap=lambda: None)
    assert reader() == "approved_only" and reader.capped is False


def test_the_reader_reads_the_visitors_cap_which_the_committed_config_leaves_off() -> None:
    assert modes._visitor_cap() is None
