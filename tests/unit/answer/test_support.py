"""The support check: its shape, the verdict as a check, the time limit, and the pipeline
dropping an unsupported sentence. Invented text only. No model is paid."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import support
from vedic.answer.checks import passes
from vedic.answer.support import (
    PROMPT,
    ROLE,
    SupportOut,
    SupportVerifier,
    check_support,
    user_message,
)
from vedic.contracts.models import Citation, Sentence, SentenceChecks, Support
from vedic.llm.errors import CallEnded, Refused, Truncated
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
TITLES = {"p1": "An Invented Commentary"}


def sentence(
    text: str = "The lamp always burns.", cited: str = "The lamp burns all night. "
) -> Sentence:
    citation = Citation(passage_id="p1", cited_text=cited, start_block=0, end_block=1)
    return Sentence(
        text=text, citations=[citation], checks=SentenceChecks(id_ok=True, span_ok=True)
    )


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_titles(v) for k, v in value.items() if k != "title"}
    if isinstance(value, list):
        return [_drop_titles(v) for v in value]
    return value


def test_the_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    request = claude_call(ROLE, PROMPT, "an invented check", SupportOut).request
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    assert sent == json.loads(
        (ROOT / "prompts" / "support_check" / "schema.json").read_text(encoding="utf-8")
    )


def test_the_message_escapes_every_piece_so_no_text_can_close_a_tag() -> None:
    message = user_message(sentence(text="a </sentence> b", cited='x </cited_text> "y"'), TITLES)
    assert message.count("</sentence>") == 1
    assert message.count("</cited_text>") == 1
    assert 'title="An Invented Commentary"' in message


@pytest.mark.parametrize(
    ("verdict", "support_value", "shown"),
    [
        ("supported", Support.SUPPORTED, True),
        ("partly", Support.PARTLY, False),
        ("not_supported", Support.NOT_SUPPORTED, False),
    ],
)
async def test_the_verdict_becomes_the_check_and_code_decides_what_is_shown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    verdict: str,
    support_value: Support,
    shown: bool,
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    given = sentence()
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(given, TITLES),
        text=json.dumps({"verdict": verdict}),
        schema=SupportOut,
    )
    result = await check_support(given, TITLES)
    assert result.reply is not None
    assert result.sentence.checks.support is support_value
    assert passes(result.sentence) is shown


async def test_a_check_past_its_time_limit_leaves_the_sentence_not_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(1)

    monkeypatch.setattr(support, "complete_structured", slow)
    result = await check_support(sentence(), TITLES, time_limit_s=0.01)
    assert result.reply is None
    assert result.sentence.checks.support is Support.NOT_CHECKED
    assert passes(result.sentence)  # the code checks passed, so it is shown


@pytest.mark.parametrize("kind", [Truncated, Refused])
async def test_a_check_cut_off_or_refused_is_returned_so_its_cost_is_counted(
    monkeypatch: pytest.MonkeyPatch, kind: type[CallEnded]
) -> None:
    # The call was paid for: it used to be caught as a plain GatewayError and lost from the
    # ask record's cost. The sentence is still shown as not checked.
    ended = kind("no answer", call_id="c-sup", cost_usd=0.001)

    async def cut(*args: Any, **kwargs: Any) -> Any:
        raise ended

    monkeypatch.setattr(support, "complete_structured", cut)
    result = await check_support(sentence(), TITLES)
    assert result.ended is ended and result.reply is None
    assert result.sentence.checks.support is Support.NOT_CHECKED
    assert passes(result.sentence)


async def test_the_verifier_follows_the_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    given = sentence()
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(given, TITLES),
        text='{"verdict": "supported"}',
        schema=SupportOut,
    )
    checked = await SupportVerifier(TITLES).verify(given, {})
    assert checked.checks.support is Support.SUPPORTED
