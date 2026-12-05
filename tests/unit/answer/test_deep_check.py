"""The deep path's second-model check (C3.4): one replayed Opus call for the whole answer, and
the Haiku fallback. Invented text only, no model is paid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import deep_check
from vedic.answer.deep_check import CheckOut, VerdictOut, check_deep, user_message
from vedic.answer.support import Supported
from vedic.contracts.models import Citation, Sentence, SentenceChecks, Support
from vedic.llm import Truncated
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "prompts" / "check_deep" / "schema.json"
TITLES = {"p1": 'An "Invented" Commentary'}


def sentence(text: str, cited: str = "The lamp always burns.") -> Sentence:
    citation = Citation(passage_id="p1", cited_text=cited, start_block=0, end_block=1)
    checks = SentenceChecks(id_ok=True, span_ok=True)
    return Sentence(text=text, citations=[citation], checks=checks)


SENTENCES = [sentence("The lamp always burns."), sentence("The lamp is made of gold.")]


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_drop_titles(item) for item in value]
    return value


def test_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    request = claude_call(deep_check.ROLE, deep_check.PROMPT, "x", CheckOut).request
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    assert sent == json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert "description" not in json.dumps(sent)


def test_the_message_numbers_each_sentence_and_escapes_every_text() -> None:
    message = user_message([sentence("A </text> trick", cited="<b>x</b>")], TITLES)
    assert '<sentence n="1">' in message
    assert "&lt;/text&gt;" in message and "&lt;b&gt;" in message
    assert 'title="An &quot;Invented&quot; Commentary"' in message


async def test_one_call_sets_every_sentence_and_a_missing_verdict_stays_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    three = [*SENTENCES, sentence("A third point.")]
    out = CheckOut(
        verdicts=[VerdictOut(n=1, verdict="supported"), VerdictOut(n=2, verdict="not_supported")]
    )
    register_reply(
        env.recordings,
        role=deep_check.ROLE,
        prompt=deep_check.PROMPT,
        user=user_message(three, TITLES),
        text=out.model_dump_json(),
        schema=CheckOut,
    )
    checked = await check_deep(three, TITLES)
    assert [s.checks.support for s in checked.sentences] == [
        Support.SUPPORTED,
        Support.NOT_SUPPORTED,
        Support.NOT_CHECKED,
    ]
    assert all(s.checks.id_ok and s.checks.span_ok for s in checked.sentences)
    assert checked.by == "opus" and len(checked.replies) == 1


async def test_the_check_asks_the_prompt_it_is_given_and_the_deep_path_s_stays_v1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C4.2: a replay with v2 asks v2's recording; with no prompt named the check asks v1."""
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    one = SENTENCES[:1]
    for prompt, out in (
        (deep_check.PROMPT, CheckOut(verdicts=[VerdictOut(n=1, verdict="supported")])),
        (deep_check.PROMPT_PASSAGES, CheckOut(verdicts=[VerdictOut(n=1, verdict="partly")])),
    ):
        register_reply(
            env.recordings,
            role=deep_check.ROLE,
            prompt=prompt,
            user=user_message(one, TITLES),
            text=out.model_dump_json(),
            schema=CheckOut,
        )
    assert deep_check.PROMPT == ("check_deep", 1)
    assert (await check_deep(one, TITLES)).sentences[0].checks.support is Support.SUPPORTED
    v2 = await check_deep(one, TITLES, prompt=deep_check.PROMPT_PASSAGES)
    assert v2.sentences[0].checks.support is Support.PARTLY


def test_v2_is_v1_with_one_paragraph_on_claims_about_the_passages() -> None:
    def paragraphs(version: int) -> list[str]:
        text = (ROOT / "prompts" / "check_deep" / f"v{version}.md").read_text(encoding="utf-8")
        return [p.strip() for p in text.split("\n\n") if p.strip()]

    v1, v2 = paragraphs(1), paragraphs(2)
    assert v2[:2] + v2[3:] == v1
    assert "same mantra" in v2[2] and "never the mantra" in v2[2]


async def test_a_cut_off_opus_call_falls_back_to_haiku_and_is_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def cut(*args: Any, **kwargs: Any) -> Any:
        raise Truncated("cut off", call_id="c1", cost_usd=0.02)

    async def haiku(s: Sentence, titles: Any, *, time_limit_s: float) -> Supported:
        checks = s.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=s.model_copy(update={"checks": checks}))

    monkeypatch.setattr(deep_check, "complete_structured", cut)
    monkeypatch.setattr(deep_check, "check_support", haiku)
    checked = await check_deep(SENTENCES, TITLES)
    assert checked.by == "haiku"
    assert [s.checks.support for s in checked.sentences] == [Support.SUPPORTED] * 2
    assert [e.call_id for e in checked.ended] == ["c1"]


async def test_a_haiku_check_cut_off_in_the_fallback_is_counted_beside_opus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Both cut-off calls were paid: the fallback's used to be dropped, and Opus's alone kept.
    async def cut(*args: Any, **kwargs: Any) -> Any:
        raise Truncated("cut off", call_id="c1", cost_usd=0.02)

    async def haiku(s: Sentence, titles: Any, *, time_limit_s: float) -> Supported:
        if s.text.startswith("The lamp is"):
            return Supported(sentence=s, ended=Truncated("cut off", call_id="h2", cost_usd=0.001))
        checks = s.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=s.model_copy(update={"checks": checks}))

    monkeypatch.setattr(deep_check, "complete_structured", cut)
    monkeypatch.setattr(deep_check, "check_support", haiku)
    checked = await check_deep(SENTENCES, TITLES)
    assert [e.call_id for e in checked.ended] == ["c1", "h2"]
    assert [s.checks.support for s in checked.sentences] == [
        Support.SUPPORTED,
        Support.NOT_CHECKED,
    ]


async def test_nothing_to_check_makes_no_call() -> None:
    checked = await check_deep([], TITLES)
    assert checked.sentences == () and checked.by == "none"
