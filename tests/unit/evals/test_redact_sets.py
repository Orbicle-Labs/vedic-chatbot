"""D-67's redaction against the question sets: a library question never changes (#229, #230).

The sets in Git are read as they are; nothing of them is printed or kept. The edge forms are
invented: ranges, years and dates in both digit scripts, which a phone rule could take for a
number (D on #230: a Samaveda range lost its reference to the first rule)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vedic.core.text import redact_contacts
from vedic.evals import gate

SETS = Path(__file__).resolve().parents[3] / "evals" / "sets"


def questions(name: str, field: str = "question") -> list[tuple[str, str]]:
    rows = []
    for line in (SETS / name).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows.append((row.get("qid") or row.get("iid") or "?", row[field]))
    return rows


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("regression360.jsonl", "question"),
        ("regression360.c2.jsonl", "question"),
        ("smoke.jsonl", "question"),
        ("sanskrit100.jsonl", "question"),
        ("exact_v0_references.jsonl", "text"),
    ],
)
def test_no_question_of_a_set_in_git_changes(name: str, field: str) -> None:
    changed = [qid for qid, text in questions(name, field) if redact_contacts(text) != text]
    assert changed == []


def test_no_question_of_the_gate_changes() -> None:
    texts = [t for _, t in gate.QUESTIONS] + [t for _, t, _ in gate.DEEP_QUESTIONS]
    assert [t for t in texts if redact_contacts(t) != t] == []


@pytest.mark.parametrize(
    "text",
    [
        "Samaveda 1107-1110 ka arth",
        "सामवेद ११०७-१११० का अर्थ",
        "SV 1107 1108 1109",
        "Was the Rigveda composed 1500-1200 BCE?",
        "१५००-१२०० ईसा पूर्व में",
        "from 1500 to 1600 CE",
        "2025 2026",
        "asked on 01-12-2026",
        "पूछा ०१-१२-२०२६ को",
        "mantras 11 12 13 14",
        "1008 names and 108 beads",
        "Atharva 20 127 14 kya kehta hai?",
        "ऋग्वेद १० १२९ १ का अर्थ",
        "RV 10.129.1 and 1.1.1",
        "atharva/19/71/1",
        "ISBN 978-81-7110-000-0",
    ],
)
def test_an_invented_range_year_date_or_reference_stays_whole(text: str) -> None:
    assert redact_contacts(text) == text


# Known edges (#229), pinned so that each one flips the day the rule changes.
@pytest.mark.xfail(
    strict=True,
    reason="A match stops at four groups, so the last groups of a five-group phone are left "
    "(a partial leak, #229); C's next change takes up to six groups after a leading '+'.",
)
def test_a_phone_in_five_groups_is_redacted_whole() -> None:
    assert redact_contacts("call +91 98 76 54 32 10 today") == "call [phone] today"


@pytest.mark.xfail(
    strict=True,
    reason="Five-digit Rigveda serial ranges become [phone] (X's probe, #229). Harmless while no "
    "parser reads a serial number; if one is added, the rule must keep these whole.",
)
@pytest.mark.parametrize("text", ["Rigveda serials 10001-10010", "serials 10501 10502"])
def test_a_range_of_five_digit_serial_numbers_stays_whole(text: str) -> None:
    assert redact_contacts(text) == text
