"""C4.5 (D-79, the lead's word of 7 Dec): a question that only names a subject is answered.
Understand v13 is v2 with one rule on such a question, measured before it is wired. Invented
text only. No model is paid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer.understand import (
    PROMPT,
    ROLE,
    UnderstandOut,
    no_references,
    output_model,
    understand,
    user_message,
)
from vedic.contracts.models import Route
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, temp_gateway

FOLDER = Path(__file__).resolve().parents[3] / "prompts" / "understand"
V13 = ("understand", 13)
SUBJECT = "Zorvex blessings"  # an invented subject with nothing asked about it
ASKED = "What do the Vedas and their commentaries say about Zorvex blessings?"


def lines(version: int) -> list[str]:
    return (FOLDER / f"v{version}.md").read_text(encoding="utf-8").splitlines()


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_drop_titles(item) for item in value]
    return value


def test_v13_changes_only_v2_s_clarify_line_and_adds_one_sentence_to_the_standalone_line() -> None:
    v2, v13 = lines(2), lines(13)
    changed = [(old, new) for old, new in zip(v2, v13, strict=True) if old != new]
    assert [old.split(":")[0] for old, _ in changed] == ["- clarify", "standalone_question"]
    (old_clarify, clarify), (old_standalone, standalone) = changed
    assert "a single name with nothing asked about it" in old_clarify  # v2 sent it back
    assert "names no subject at all" in clarify
    assert "only names a subject with nothing asked about it" in clarify
    assert "is not clarify" in clarify
    assert standalone.startswith(old_standalone + " When the question only names a subject")


def test_v13_holds_no_harm_line_and_no_purpose_line() -> None:
    """#222: every understand prompt that asked for asks_harm (v7 to v12) moved routes, and the
    request check asks it beside the call. v13 adds only what D-79 asks."""
    text = "\n".join(lines(13))
    assert "asks_harm" not in text
    assert "mantra for a purpose" not in text


def test_v13_is_sent_v2_s_shape_without_the_harm_flag() -> None:
    assert output_model(V13) is UnderstandOut
    request = claude_call(ROLE, V13, "an invented question", UnderstandOut).request
    schema = _drop_titles(request["output_config"]["format"]["schema"])
    assert schema == json.loads((FOLDER / "schema.json").read_text(encoding="utf-8"))


def test_the_service_still_reads_v2_until_the_switch_is_saved_with_its_numbers() -> None:
    assert PROMPT == ("understand", 2)


async def test_a_bare_subject_under_v13_keeps_the_model_s_route_and_its_standalone_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    said = {
        "route": "theme",
        "user_language": "en",
        "standalone_question": ASKED,
        "devanagari": "ज़ोरवेक्स आशीर्वाद",
        "english": SUBJECT,
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=V13,
        user=user_message(SUBJECT),
        text=json.dumps(said),
        schema=UnderstandOut,
    )
    understood = await understand(SUBJECT, find_references=no_references, prompt=V13)
    assert understood.understanding.route is Route.THEME
    assert understood.understanding.clarify is None
    assert understood.understanding.standalone_question == ASKED
    assert understood.asks_harm is False
