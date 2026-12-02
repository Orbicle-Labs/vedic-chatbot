"""Audit item 2.2: an exhausted budget permits no paid call, whoever set the mode.

The reader's `capped` becomes the API's `may_pay=False`. Past the cap the pipeline then serves
only the exact approved match (D-62), with no embedding and no model call."""

from __future__ import annotations

import pytest

from vedic.guard import modes


def reader_of(stored: modes.Mode, spent: float) -> modes.ModeReader:
    return modes.ModeReader(stored=lambda: stored, spent=lambda: spent, cap=lambda: 40.0)


def test_past_the_cap_approved_only_set_by_a_person_pays_for_nothing_either() -> None:
    reader = reader_of("approved_only", 41.0)
    assert reader() == "approved_only" and reader.capped is True


def test_under_the_cap_approved_only_may_still_pay_for_a_match() -> None:
    reader = reader_of("approved_only", 39.0)
    assert reader() == "approved_only" and reader.capped is False


@pytest.mark.parametrize("stored", ["passages_only", "off"])
def test_passages_only_and_off_are_never_capped(stored: modes.Mode) -> None:
    # passages_only makes no model call; its search's dense arm is refused by the gateway's own
    # cap check, and the keyword and exact arms answer. off calls nothing.
    reader = reader_of(stored, 41.0)
    assert reader() == stored and reader.capped is False
