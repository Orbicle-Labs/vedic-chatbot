"""C4.5 (D-79, Brain's shape of 7 Dec): only a text the first reading (v2) asks back is read
again, by understand v15 since the switch 3bf10c5 (v14 was the second try, measured, not wired),
and the second route is taken only when it is searched. Invented text only. No model is paid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer.understand import (
    AGAIN,
    PROMPT,
    ROLE,
    UnderstandOut,
    output_model,
    readings,
    understand,
    user_message,
)
from vedic.contracts.models import Route
from vedic.llm.errors import Refused
from vedic.llm.testing import register_reply, temp_gateway

FOLDER = Path(__file__).resolve().parents[3] / "prompts" / "understand"
V13 = ("understand", 13)
V14 = ("understand", 14)
V15 = ("understand", 15)
TEXT = "Zorvex day blessings"  # an invented occasion and blessing, nothing asked about it
ASKED = "Which mantras speak of Zorvex day blessings, and what do their commentaries say?"


def lines(version: int) -> list[str]:
    return (FOLDER / f"v{version}.md").read_text(encoding="utf-8").splitlines()


def said(**changes: Any) -> str:
    fields: dict[str, Any] = {
        "route": "clarify",
        "user_language": "en",
        "standalone_question": TEXT,
        "devanagari": "ज़ोरवेक्स दिवस आशीर्वाद",
        "english": TEXT,
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": "Which Zorvex day do you mean?",
        "clarify_options": ["the first", "the second"],
    }
    fields.update(changes)
    return json.dumps(fields)


def register(recordings: Path, prompt: tuple[str, int], text: str, **more: Any) -> None:
    register_reply(
        recordings,
        role=ROLE,
        prompt=prompt,
        user=user_message(TEXT),
        text=text,
        schema=UnderstandOut,
        **more,
    )


def test_v14_changes_only_v13_s_clarify_line() -> None:
    v13, v14 = lines(13), lines(14)
    changed = [(old, new) for old, new in zip(v13, v14, strict=True) if old != new]
    assert [old.split(":")[0] for old, _ in changed] == ["- clarify"]
    clarify = changed[0][1]
    assert clarify.startswith("- clarify: only when the text names no subject at all")
    assert "is never clarify" in clarify
    assert "an occasion, a blessing or a wish" in clarify
    assert "not a request to write anything" in clarify
    assert "asks_harm" not in "\n".join(v14)


def test_v15_is_v13_with_one_sentence_after_its_clarify_line() -> None:
    v13, v15 = lines(13), lines(15)
    changed = [(old, new) for old, new in zip(v13, v15, strict=True) if old != new]
    assert len(changed) == 1
    old, new = changed[0]
    assert old.startswith("- clarify:")
    added = new.removeprefix(old)
    assert added.startswith(" An occasion or a blessing named with nothing asked about it")
    assert "not a request to write anything" in added


@pytest.mark.parametrize("version", [V14, V15])
def test_a_second_reading_prompt_is_sent_v2_s_shape(version: tuple[str, int]) -> None:
    assert output_model(version) is UnderstandOut


def test_the_service_reads_v2_first_and_v15_on_a_clarify_since_c4_5_s_third_line() -> None:
    assert PROMPT == ("understand", 2)
    assert AGAIN == V15
    assert readings(PROMPT) == (PROMPT, V15)
    assert readings(V13) == (V13, None)  # a measured first prompt reads once, as before
    assert readings(V14) == (PROMPT, V14)  # v14 is only ever a second reading, after v2
    assert readings(V15) == (PROMPT, V15)


def test_with_no_second_prompt_the_service_reads_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(understand_step, "AGAIN", None)  # the way back: AGAIN = None
    assert understand_step.readings(PROMPT) == (PROMPT, None)
    assert understand_step.readings(V15) == (PROMPT, V15)


async def test_a_clarify_that_the_second_reading_searches_takes_the_second_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    register(
        env.recordings,
        V14,
        said(route="theme", standalone_question=ASKED, clarify_question=None, clarify_options=[]),
    )
    understood = await understand(TEXT, prompt=V14)
    assert understood.understanding.route is Route.THEME
    assert understood.understanding.clarify is None
    assert understood.understanding.standalone_question == ASKED
    assert understood.read_again is True
    assert understood.reply is not None and understood.reply.prompt.endswith("/v2")
    assert understood.again is not None and understood.again.prompt.endswith("/v14")


@pytest.mark.parametrize("second", ["clarify", "out_of_scope"])
async def test_a_second_reading_that_does_not_search_leaves_the_first_with_its_question(
    second: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    register(env.recordings, V14, said(route=second, clarify_question="Something else?"))
    understood = await understand(TEXT, prompt=V14)
    assert understood.understanding.route is Route.CLARIFY
    assert understood.understanding.clarify is not None
    assert understood.understanding.clarify.question == "Which Zorvex day do you mean?"
    assert understood.read_again is False
    assert understood.again is not None  # paid for, so kept for the audit row


async def test_a_first_reading_that_is_not_clarify_is_never_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No v14 reply is registered: a second call would fail in replay.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said(route="specific", clarify_question=None))
    understood = await understand(TEXT, prompt=V14)
    assert understood.understanding.route is Route.SPECIFIC
    assert understood.again is None and understood.read_again is False


async def test_a_refused_second_reading_leaves_the_first_and_is_kept_as_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    register(env.recordings, V14, "", stop_reason="refusal")
    understood = await understand(TEXT, prompt=V14)
    assert understood.understanding.route is Route.CLARIFY
    assert understood.again is None and understood.read_again is False
    assert isinstance(understood.again_ended, Refused)


async def test_without_a_second_prompt_a_clarify_stays_one_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(understand_step, "AGAIN", None)  # the way back
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    understood = await understand(TEXT)
    assert understood.understanding.route is Route.CLARIFY
    assert understood.again is None and understood.again_ended is None


async def test_the_service_reads_a_clarify_again_with_v15_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    register(
        env.recordings,
        V15,
        said(
            route="specific", standalone_question=ASKED, clarify_question=None, clarify_options=[]
        ),
    )
    understood = await understand(TEXT)  # the service: PROMPT, then AGAIN on a clarify
    assert understood.understanding.route is Route.SPECIFIC
    assert understood.read_again is True
    assert understood.again is not None and understood.again.prompt.endswith("/v15")
