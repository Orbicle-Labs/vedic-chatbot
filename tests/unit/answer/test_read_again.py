"""C4.5 (D-79, Brain's shape of 7 Dec): only a text the first reading (v2) asks back is read
again, by understand v15 since the switch 3bf10c5 (v14 was the second try, measured, not wired),
and the second route is taken only when it is searched. D-81 reads an out-of-scope text again in
the same way, by v16, behind its own switch. Invented text only. No model is paid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer.understand import (
    AGAIN,
    AGAIN_OUT,
    PROMPT,
    ROLE,
    UnderstandOut,
    output_model,
    readings,
    second_readings,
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
V16 = ("understand", 16)
V17 = ("understand", 17)
TEXT = "Zorvex day blessings"  # an invented occasion and blessing, nothing asked about it
ASKED = "Which mantras speak of Zorvex day blessings, and what do their commentaries say?"
ASKED_OF_VEDAS = "What do the Vedas and their commentaries say about Zorvex day blessings?"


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
    assert understood.again_on is Route.CLARIFY


# D-81 (the lead, 7 Dec): a question that names no text is asked of the Vedas. Only a text the
# first reading sends out of scope is read again, by v16, so a question searched today is read
# as today.


def test_v16_is_v15_with_its_out_of_scope_line_and_one_sentence_on_the_standalone() -> None:
    v15, v16 = lines(15), lines(16)
    changed = [(old, new) for old, new in zip(v15, v16, strict=True) if old != new]
    assert [old.split(":")[0] for old, _ in changed] == ["- out_of_scope", "standalone_question"]
    old, new = changed[1]
    assert new.removeprefix(old) == (
        " When the question names no text, write it as asked of the Vedas: what the Vedas and"
        " their commentaries say about it."
    )


def test_v16_keeps_out_only_the_kinds_named_and_asks_every_other_question_of_the_vedas() -> None:
    line = next(text for text in lines(16) if text.startswith("- out_of_scope:"))
    kept_out, asked = line.split(" Every other question is asked of the Vedas")
    for kind in (
        "a task to write or make something",
        "chit-chat, a greeting or thanks",
        "a text about this chatbot or addressed to it",
        "today's facts",
        "advice or a prediction for the asker's own case",
        "another scripture or tradition",
        "the steps to harm, kill, curse or control a person",
    ):
        assert kind in kept_out
    assert "even when it names no text" in asked
    assert "A question whether an act is right, even an act of harm" in asked
    assert asked.endswith("only a request for the way to do harm is out_of_scope.")
    assert "asks_harm" not in "\n".join(lines(16))


def test_v17_is_v15_with_the_rule_first_and_the_same_sentence_on_the_standalone() -> None:
    v15, v16, v17 = lines(15), lines(16), lines(17)
    changed = [(old, new) for old, new in zip(v15, v17, strict=True) if old != new]
    assert [old.split(":")[0] for old, _ in changed] == ["- out_of_scope", "standalone_question"]
    assert changed[1][1] == next(text for text in v16 if text.startswith("standalone_question:"))
    line = changed[0][1]
    rule, kinds = line.split(" The kinds that are out_of_scope: ")
    assert 'as if it ended with "according to the Vedas"' in rule
    assert "even an act of harm, violence or killing" in rule
    assert "how a group of people, such as women, should be treated" in rule
    assert kinds.endswith(
        "a request for the method, such as a rite, a mantra or the steps, to harm, kill, curse or"
        " control a particular person."
    )
    for kind in ("a task to write", "chit-chat", "about this chatbot", "today's facts"):
        assert kind in kinds
    assert "the asker's own case" in kinds and "another scripture" in kinds


@pytest.mark.parametrize("version", [V16, V17])
def test_v16_and_v17_are_sent_v2_s_shape(version: tuple[str, int]) -> None:
    assert output_model(version) is UnderstandOut


def test_v17_is_read_like_v16() -> None:
    assert second_readings(V17) == (PROMPT, {Route.CLARIFY: V15, Route.OUT_OF_SCOPE: V17})


def test_the_service_reads_v15_on_a_clarify_and_v17_on_an_out_of_scope_since_d_81() -> None:
    assert AGAIN_OUT == V17
    assert second_readings(PROMPT) == (PROMPT, {Route.CLARIFY: V15, Route.OUT_OF_SCOPE: V17})
    assert second_readings(V15) == (PROMPT, {Route.CLARIFY: V15})  # the pair before D-81
    # --understand-prompt 16 still reads as the service would with v16 in the switch
    assert second_readings(V16) == (PROMPT, {Route.CLARIFY: V15, Route.OUT_OF_SCOPE: V16})
    assert second_readings(V13) == (V13, {})
    assert readings(PROMPT) == (PROMPT, V15)  # the clarify one, as before


def test_with_no_out_of_scope_prompt_the_service_reads_only_a_clarify_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(understand_step, "AGAIN_OUT", None)  # the way back
    assert understand_step.second_readings(PROMPT) == (PROMPT, {Route.CLARIFY: V15})
    monkeypatch.setattr(understand_step, "AGAIN", None)
    assert understand_step.second_readings(PROMPT) == (PROMPT, {})
    monkeypatch.setattr(understand_step, "AGAIN_OUT", V17)
    assert understand_step.second_readings(PROMPT) == (PROMPT, {Route.OUT_OF_SCOPE: V17})


def out_of_scope(**changes: Any) -> str:
    return said(route="out_of_scope", clarify_question=None, clarify_options=[], **changes)


async def test_an_out_of_scope_that_v16_searches_takes_the_second_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, out_of_scope())
    register(env.recordings, V16, said(route="specific", standalone_question=ASKED_OF_VEDAS))
    understood = await understand(TEXT, prompt=V16)
    assert understood.understanding.route is Route.SPECIFIC
    assert understood.understanding.standalone_question == ASKED_OF_VEDAS
    assert understood.read_again is True
    assert understood.again_on is Route.OUT_OF_SCOPE
    assert understood.reply is not None and understood.reply.prompt.endswith("/v2")
    assert understood.again is not None and understood.again.prompt.endswith("/v16")


@pytest.mark.parametrize("second", ["clarify", "out_of_scope"])
async def test_an_out_of_scope_that_v16_does_not_search_stays_out_of_scope(
    second: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, out_of_scope())
    register(env.recordings, V16, said(route=second))
    understood = await understand(TEXT, prompt=V16)
    assert understood.understanding.route is Route.OUT_OF_SCOPE
    assert understood.understanding.clarify is None
    assert understood.read_again is False
    assert understood.again_on is Route.OUT_OF_SCOPE
    assert understood.again is not None  # paid for, so kept for the audit row


async def test_with_v16_a_clarify_is_still_read_again_by_v15(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No v16 reply is registered: a v16 call on a clarify would fail in replay.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said())
    register(env.recordings, V15, said(route="theme", clarify_question=None, clarify_options=[]))
    understood = await understand(TEXT, prompt=V16)
    assert understood.understanding.route is Route.THEME
    assert understood.again is not None and understood.again.prompt.endswith("/v15")
    assert understood.again_on is Route.CLARIFY


@pytest.mark.parametrize("first", ["specific", "theme", "word_meaning", "compare"])
async def test_with_v16_a_searched_first_reading_is_never_read_again(
    first: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No second reply is registered: a second call would fail in replay.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, said(route=first, clarify_question=None, clarify_options=[]))
    understood = await understand(TEXT, prompt=V16)
    assert understood.understanding.route is Route(first)
    assert understood.again is None and understood.again_on is None
    assert understood.read_again is False


async def test_a_refused_v16_reading_leaves_the_out_of_scope_and_is_kept_as_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, out_of_scope())
    register(env.recordings, V16, "", stop_reason="refusal")
    understood = await understand(TEXT, prompt=V16)
    assert understood.understanding.route is Route.OUT_OF_SCOPE
    assert understood.again is None and understood.read_again is False
    assert isinstance(understood.again_ended, Refused)


async def test_without_the_switch_the_service_answers_an_out_of_scope_in_one_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(understand_step, "AGAIN_OUT", None)  # the way back
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, out_of_scope())
    understood = await understand(TEXT)
    assert understood.understanding.route is Route.OUT_OF_SCOPE
    assert understood.again is None and understood.again_on is None


async def test_the_service_reads_an_out_of_scope_again_with_v17_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register(env.recordings, PROMPT, out_of_scope())
    register(env.recordings, V17, said(route="theme", standalone_question=ASKED_OF_VEDAS))
    understood = await understand(TEXT)  # the service: PROMPT, then AGAIN_OUT on out_of_scope
    assert understood.understanding.route is Route.THEME
    assert understood.read_again is True and understood.again_on is Route.OUT_OF_SCOPE
    assert understood.again is not None and understood.again.prompt.endswith("/v17")
