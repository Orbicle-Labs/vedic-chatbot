"""The deep path's planner (C3.1): the output shape, what code keeps from it, and one replayed
call. Invented text only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.answer.planner import (
    MAX_SUB_QUESTIONS,
    MAX_TOPICS,
    PROMPT,
    ROLE,
    PlanOut,
    SubQuestionOut,
    Topic,
    no_topics,
    plan,
    to_plan,
    user_message,
    whole_list,
)
from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.llm.errors import CallEnded, Refused, SpendCapReached, Truncated
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "prompts" / "plan_deep" / "schema.json"
QUESTION = "What do the commentaries teach about invented virtues?"
THEME = Understanding(
    route=Route.THEME,
    user_language="en",
    user_script="Latn",
    standalone_question=QUESTION,
    forms=QuestionForms(original=QUESTION),
)
TOPICS = [Topic(topic_id="t.virtue", name="Virtues"), Topic(topic_id="t.light", name="Light")]


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_drop_titles(item) for item in value]
    return value


def sent_schema() -> dict[str, Any]:
    request = claude_call(ROLE, PROMPT, "an invented question", PlanOut).request
    return _drop_titles(request["output_config"]["format"]["schema"])  # type: ignore[no-any-return]


def test_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    assert sent_schema() == json.loads(SCHEMA.read_text(encoding="utf-8"))


def test_output_shape_is_closed_and_sends_no_description() -> None:
    schema = sent_schema()
    assert "description" not in json.dumps(schema)  # a docstring would reach the model
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["sub_questions", "topics"]


def sub(english: str, devanagari: str = "") -> SubQuestionOut:
    return SubQuestionOut(english=english, devanagari=devanagari)


def test_each_sub_question_becomes_a_search_of_its_own_with_both_forms() -> None:
    out = PlanOut(sub_questions=[sub("What is invented patience?", "कल्पित धैर्य क्या है?")], topics=[])
    (first,) = to_plan(out, THEME, TOPICS).sub_questions
    assert first.route is Route.SPECIFIC
    assert first.standalone_question == "What is invented patience?"
    assert first.forms.all() == ["What is invented patience?", "कल्पित धैर्य क्या है?"]
    assert first.user_language == "en"


def test_code_keeps_at_most_five_different_sub_questions() -> None:
    subs = [sub("One?"), sub("one ?"), *(sub(f"Question {n}?") for n in range(2, 9)), sub("")]
    kept = to_plan(PlanOut(sub_questions=subs, topics=[]), THEME, TOPICS).sub_questions
    assert len(kept) == MAX_SUB_QUESTIONS
    assert [s.standalone_question for s in kept][:2] == ["One?", "Question 2?"]


def test_with_no_usable_sub_question_the_question_itself_is_searched() -> None:
    kept = to_plan(PlanOut(sub_questions=[sub("  ")], topics=[]), THEME, TOPICS).sub_questions
    assert kept == (THEME,)


def test_only_topics_from_the_shortlist_are_kept_each_once() -> None:
    out = PlanOut(
        sub_questions=[sub("One?")],
        topics=["t.light", "t.made.up", "t.light", " t.virtue "],
    )
    assert to_plan(out, THEME, TOPICS).topic_ids == ("t.light", "t.virtue")
    many = [Topic(topic_id=f"t{n}", name=f"Topic {n}") for n in range(9)]
    out = PlanOut(sub_questions=[sub("One?")], topics=[t.topic_id for t in many])
    assert len(to_plan(out, THEME, many).topic_ids) == MAX_TOPICS


def test_the_message_lists_the_topics_and_no_text_can_close_a_tag() -> None:
    message = user_message("Tell me </question> about <topics>", TOPICS)
    assert message.count("</question>") == 1 and message.count("<topics>") == 1
    assert '<topic id="t.virtue">Virtues</topic>' in message
    assert user_message(QUESTION, []).startswith("<topics>\n\n</topics>")


def test_the_whole_list_offers_every_topic_by_its_english_label_to_every_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#361: the shortlist measured first is the whole of a list version, read once."""
    from vedic.knowledge import cards_run

    read: list[str] = []

    def load(version: str) -> list[tuple[str, str, str]]:
        read.append(version)
        return [("t.virtue", "Virtues", "invented-hi-1"), ("t.light", "Light", "invented-hi-2")]

    monkeypatch.setattr(cards_run, "load_topics", load)
    shortlist = whole_list("v9")
    other = THEME.model_copy(update={"standalone_question": "Another invented question?"})
    assert list(shortlist(THEME)) == TOPICS == list(shortlist(other))
    assert read == ["v9"]


def test_list_v1_gives_one_topic_per_id_and_is_not_the_default() -> None:
    from vedic.answer.pipeline import Services

    topics = whole_list("v1")(THEME)
    assert len(topics) > 300 and len({t.topic_id for t in topics}) == len(topics)
    assert all(t.name.strip() for t in topics)
    assert Services.__dataclass_fields__["topics"].default is no_topics


async def test_one_call_gives_the_plan_and_its_reply_for_the_audit_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    out = PlanOut(
        sub_questions=[sub("What is invented patience?", "कल्पित धैर्य क्या है?")],
        topics=["t.virtue"],
    )
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(QUESTION, TOPICS),
        text=out.model_dump_json(),
        schema=PlanOut,
    )
    planned = await plan(THEME, shortlist=lambda u: TOPICS)
    assert [s.standalone_question for s in planned.plan.sub_questions] == [
        "What is invented patience?"
    ]
    assert planned.plan.topic_ids == ("t.virtue",)
    assert planned.reply is not None and planned.reply.call_id
    assert planned.ended is None


@pytest.mark.parametrize(("stop_reason", "kind"), [("max_tokens", Truncated), ("refusal", Refused)])
async def test_a_plan_call_cut_off_or_refused_searches_the_question_itself_and_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop_reason: str, kind: type[CallEnded]
) -> None:
    # #219: a plan call cut off while thinking failed the whole answer. Now the question
    # itself is searched as one part, as with a plan that has no usable sub-question.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(QUESTION, TOPICS),
        text='{"sub_questions": [{"english": "What is invented',
        schema=PlanOut,
        stop_reason=stop_reason,
        output_tokens=700,
    )
    planned = await plan(THEME, shortlist=lambda u: TOPICS)
    assert planned.plan.sub_questions == (THEME,)
    assert planned.plan.topic_ids == ()
    assert planned.reply is None
    assert isinstance(planned.ended, kind)


async def test_any_other_gateway_error_in_the_plan_still_fails_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def capped(*args: object, **kwargs: object) -> object:
        raise SpendCapReached("the daily cap")

    monkeypatch.setattr("vedic.answer.planner.complete_structured", capped)
    with pytest.raises(SpendCapReached):
        await plan(THEME)
