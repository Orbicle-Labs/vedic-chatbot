"""D-78 on the service: `vedic ops summaries` reads what the summary on top did from the audit
rows. Invented rows only; no database."""

from __future__ import annotations

from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.ops import summaries

SUMMARY = [{"text": "An invented summary.", "rests_on": [1, 2]}]
SHOWN: dict[str, Any] = {
    "sentences": [{"sentence": {"text": "a"}}, {"sentence": {"text": "b"}}],
    "summary": SUMMARY,
}


def record(**more: Any) -> dict[str, Any]:
    base = {
        "summary": SUMMARY,
        "summary_outcome": "shown",
        "summary_written": 1,
        "summary_dropped": {},
        "summary_ms": 3100,
    }
    return {**base, **more}


def test_a_shown_summary_agrees_with_the_one_sent_and_names_shown_statements() -> None:
    row = summaries.summary_row("r1", record(), SHOWN, total_ms=12000, cost_usd=0.05)
    assert row is not None
    assert (row.outcome, row.ms, row.written, row.shown) == ("shown", 3100, 1, 1)
    assert (row.agrees, row.positions) == ("yes", True)


def test_no_row_when_no_summary_was_due() -> None:
    assert summaries.summary_row("r1", {"summary_outcome": None}, SHOWN) is None
    assert summaries.summary_row("r1", {}, SHOWN) is None


@pytest.mark.parametrize(
    ("rec", "shown", "agrees", "positions"),
    [
        (record(), {**SHOWN, "summary": []}, "no", True),  # the page got another summary
        (record(summary=[{"text": "x", "rests_on": [3]}]), {**SHOWN, "summary": []}, "no", False),
        (record(), None, "gone", True),  # retention removed the text: nothing to compare
        (record(summary=[], summary_outcome="incomplete"), {**SHOWN, "summary": []}, "yes", True),
    ],
)
def test_the_checks_of_the_row(
    rec: dict[str, Any], shown: dict[str, Any] | None, agrees: str, positions: bool
) -> None:
    row = summaries.summary_row("r1", rec, shown)
    assert row is not None and (row.agrees, row.positions) == (agrees, positions)


def test_the_totals_count_outcomes_drops_and_problems() -> None:
    rows = [
        summaries.summary_row("r1", record(), SHOWN),
        summaries.summary_row(
            "r2",
            record(summary=[], summary_outcome="incomplete", summary_dropped={"support": 1}),
            {**SHOWN, "summary": []},
        ),
        summaries.summary_row("r3", record(summary_ms=9000), {**SHOWN, "summary": []}),
    ]
    total = summaries.totals([r for r in rows if r is not None])
    assert total["outcomes"] == {"incomplete": 1, "shown": 2}
    assert total["dropped"] == {"support": 1}
    assert (total["ms_median"], total["ms_max"]) == (3100, 9000)
    assert (total["disagree"], total["bad_positions"]) == (1, 0)


def test_the_command_prints_ids_and_counts_and_no_text(monkeypatch: pytest.MonkeyPatch) -> None:
    from vedic.ops import cli

    rows = [summaries.summary_row("req-invented", record(), SHOWN, total_ms=12000)]
    monkeypatch.setattr(summaries, "read", lambda since, ids: [r for r in rows if r])
    result = CliRunner().invoke(cli.app, ["summaries", "--request", "req-invented"])
    assert result.exit_code == 0, result.output
    assert "req-invented  shown" in result.output and "agrees yes" in result.output
    assert "An invented summary" not in result.output  # counts and IDs only


def test_the_command_fails_when_a_row_disagrees(monkeypatch: pytest.MonkeyPatch) -> None:
    from vedic.ops import cli

    bad = summaries.summary_row("r1", record(), {**SHOWN, "summary": []})
    monkeypatch.setattr(summaries, "read", lambda since, ids: [bad])
    result = CliRunner().invoke(cli.app, ["summaries"])
    assert result.exit_code == 1 and "Problem: 1 rows" in result.output
