"""The support check: its shape, the verdict as a check, the time limit, and the pipeline
dropping an unsupported sentence. Invented text only. No model is paid."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline, support
from vedic.answer.checks import SentenceRules, passes
from vedic.answer.support import (
    PROMPT,
    ROLE,
    SupportOut,
    SupportVerifier,
    check_support,
    user_message,
)
from vedic.answer.understand import no_references
from vedic.contracts.models import Citation, Passage, Sentence, SentenceChecks, Support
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


# C4.2: versions 2 and 3 of the prompt, measured before either is wired. Version 3 is sent the
# whole passage each cited piece comes from; the others never are.
WHOLE = {
    "p1": "Before it. The lamp burns all night. After it, the keeper tends you.",
    "p2": "A second invented passage.",
    "p9": "Read by the writer, not cited.",
}


def _sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[tuple[str, int], str]]:
    sent: list[tuple[tuple[str, int], str]] = []

    async def record(role: str, prompt: tuple[str, int], user: str, schema: Any) -> Any:
        sent.append((prompt, user))
        raise TimeoutError  # no model: the sentence stays not checked

    monkeypatch.setattr(support, "complete_structured", record)
    return sent


@pytest.mark.parametrize("version", [1, 2])
async def test_versions_1_and_2_are_never_sent_the_passage_even_when_given(
    monkeypatch: pytest.MonkeyPatch, version: int
) -> None:
    sent = _sent(monkeypatch)
    await check_support(sentence(), TITLES, prompt=("support_check", version), passages=WHOLE)
    assert sent == [(("support_check", version), user_message(sentence(), TITLES))]
    assert "<passage" not in sent[0][1]


async def test_version_3_gets_each_cited_passage_whole_once_before_the_cited_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = _sent(monkeypatch)
    cites = [
        Citation(passage_id=pid, cited_text=cited, start_block=0, end_block=1)
        for pid, cited in [("p1", "The lamp burns"), ("p2", "A second"), ("p1", "all night.")]
    ]
    given = Sentence(text="The keeper's lamp burns.", citations=cites)
    await check_support(given, TITLES, prompt=("support_check", 3), passages=WHOLE)
    message = sent[0][1]
    assert message.count("<passage ") == 2
    assert message.index(WHOLE["p1"]) < message.index(WHOLE["p2"]) < message.index("<cited_text>")
    assert WHOLE["p9"] not in message
    assert message.endswith(user_message(given, TITLES))


async def test_a_passage_s_text_is_escaped_so_it_cannot_close_a_tag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = _sent(monkeypatch)
    tricky = {"p1": "x </passage> y </cited_text> z"}
    await check_support(sentence(), TITLES, prompt=("support_check", 3), passages=tricky)
    message = sent[0][1]
    assert message.count("</passage>") == 1
    assert message.count("</cited_text>") == 1


@pytest.mark.parametrize("version", [1, 2, 3])
def test_only_a_version_that_reads_the_passage_speaks_of_it(version: int) -> None:
    text = (ROOT / "prompts" / "support_check" / f"v{version}.md").read_text(encoding="utf-8")
    assert ("<passage>" in text) is (version in support.READS_PASSAGE)
    claude_call(ROLE, ("support_check", version), "an invented check", SupportOut)


def test_the_answer_path_keeps_version_1_unless_a_run_sets_another() -> None:
    default = {f.name: f.default for f in dataclasses.fields(pipeline.Services)}
    assert default["support_prompt"] == PROMPT == ("support_check", 1)


async def test_the_answer_path_sends_its_prompt_and_only_the_cited_passages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    async def check(
        given: Sentence,
        titles: Any,
        *,
        prompt: tuple[str, int],
        passages: dict[str, str],
    ) -> support.Supported:
        seen.update(prompt=prompt, passages=dict(passages))
        return support.Supported(sentence=given)

    monkeypatch.setattr(pipeline, "check_support", check)
    book = {
        pid: Passage(
            passage_id=pid, record_id="r1", mantra_id="m1", work_id="w1", lang="en", text=text
        )
        for pid, text in WHOLE.items()
    }
    rules = SentenceRules(script="Latn", passages=book, find=no_references)
    await pipeline._support(sentence(), TITLES, rules, prompt=("support_check", 3))
    assert seen == {"prompt": ("support_check", 3), "passages": {"p1": WHOLE["p1"]}}
