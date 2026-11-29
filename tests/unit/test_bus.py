"""The bus watch: what a laptop's lead tab is told, and what it is not told twice."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import bus
import pytest

ME, THEM = "lead-user", "second-user"
LABELS = bus.labels_for("answer")


def _issue(
    number: int,
    labels: list[str],
    author: str,
    updated: str,
    state: str = "OPEN",
    comments: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"Invented title {number}",
        "labels": [{"name": name} for name in labels],
        "updatedAt": updated,
        "state": state,
        "author": {"login": author},
        "comments": [{"author": {"login": who}, "body": body} for who, body in comments],
    }


def test_each_laptop_watches_the_labels_of_its_own_sessions() -> None:
    assert bus.labels_for("answer") == {"to-c": "C", "to-d": "D", "to-l": "L"}
    assert bus.labels_for("data") == {"to-a": "A", "to-b": "B", "to-x": "X"}
    assert bus.labels_for(None) == {}


def test_news_is_what_the_other_laptop_wrote_for_a_session_here() -> None:
    issues = [
        _issue(1, ["to-c"], THEM, "t1"),
        _issue(2, ["to-a", "to-b"], ME, "t1"),  # for the other laptop
        _issue(3, ["to-d"], ME, "t2", comments=((THEM, "An invented answer.\nSecond line."),)),
        _issue(4, ["to-c", "to-d"], THEM, "t1", comments=((ME, "our own reply"),)),
        _issue(5, ["to-l"], THEM, "t1", state="CLOSED"),  # closed before a tab here saw it
        _issue(6, ["bug"], THEM, "t1"),
    ]
    lines, seen = bus.news(issues, {}, ME, LABELS)
    assert lines == [
        "#1 for C: Invented title 1 | new issue by second-user",
        "#3 for D: Invented title 3 | comment by second-user: An invented answer.",
    ]
    assert seen == {"1": "t1", "3": "t2", "4": "t1", "5": "t1"}


def test_nothing_is_told_twice_and_a_change_is_told_again() -> None:
    issues = [_issue(1, ["to-c"], THEM, "t1")]
    lines, seen = bus.news(issues, {}, ME, LABELS)
    assert lines
    assert bus.news(issues, seen, ME, LABELS) == ([], seen)

    issues = [_issue(1, ["to-c"], THEM, "t2", comments=((THEM, "more"),))]
    again, seen = bus.news(issues, seen, ME, LABELS)
    assert again == ["#1 for C: Invented title 1 | comment by second-user: more"]

    closed = [_issue(1, ["to-c"], THEM, "t3", state="CLOSED", comments=((THEM, "more"),))]
    assert bus.news(closed, seen, ME, LABELS)[0] == ["#1 for C: Invented title 1 | closed"]


def test_a_long_first_line_is_cut_and_a_body_is_never_passed_on_whole() -> None:
    body = "x" * 400 + "\nsecond line"
    issues = [_issue(1, ["to-d"], THEM, "t1", comments=((THEM, body),))]
    (line,) = bus.news(issues, {}, ME, LABELS)[0]
    assert line.endswith("...") and "second line" not in line and len(line) < 300


def test_the_seen_file_survives_a_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "ops" / "bus_seen.json"
    assert bus.read_seen(path) == {}
    bus.write_seen(path, {"7": "t1"})
    assert bus.read_seen(path) == {"7": "t1"}
    path.write_text("{ not json", encoding="utf-8")
    assert bus.read_seen(path) == {}


def test_watch_ends_at_once_with_news_and_quietly_without(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bus_seen.json"
    monkeypatch.setattr(bus, "fetch", lambda: (ME, [_issue(1, ["to-c"], THEM, "t1")]))
    assert bus.watch(LABELS, path, minutes=0, poll=0) == 0
    assert "#1 for C" in capsys.readouterr().out
    assert bus.watch(LABELS, path, minutes=0, poll=0) == 0  # a tab was told already
    assert "No news on the bus" in capsys.readouterr().out

    def no_network() -> tuple[str, list[dict[str, Any]]]:
        raise RuntimeError("no network")

    monkeypatch.setattr(bus, "fetch", no_network)
    assert bus.watch(LABELS, path, minutes=0, poll=0) == 1
    assert "could not be read" in capsys.readouterr().out
