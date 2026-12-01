"""The understand step: its output shape, how code turns it into `Understanding`, and the
step in replay mode. No model is paid. Invented text only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from vedic.answer.understand import (
    CODE_ROUTES,
    PROMPT,
    ROLE,
    CodeFacts,
    References,
    Turn,
    UnderstandOut,
    only_references,
    reference_finder,
    to_understanding,
    understand,
    user_message,
)
from vedic.contracts.models import Route
from vedic.llm.errors import RecordingMissing
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, temp_gateway
from vedic.search.exact import MantraText, MantraTextIndex

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "prompts" / "understand" / "schema.json"


def sent_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema the gateway sends with the call, without the titles Pydantic adds."""
    request = claude_call("understand", ("understand", 1), "an invented question", model).request
    return _drop_titles(request["output_config"]["format"]["schema"])


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_drop_titles(item) for item in value]
    return value


def out(**changes: Any) -> UnderstandOut:
    fields: dict[str, Any] = {
        "route": "specific",
        "user_language": "en",
        "standalone_question": "Why is the fire called a messenger?",
        "devanagari": "अग्नि को दूत क्यों कहा गया है?",
        "english": "Why is the fire called a messenger?",
        "sanskrit_terms": ["दूत"],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    fields.update(changes)
    return UnderstandOut(**fields)


LATIN = CodeFacts(user_script="Latn")
QUESTION = "why is the fire called a messenger"


def test_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    assert sent_schema(UnderstandOut) == json.loads(SCHEMA.read_text(encoding="utf-8"))


def test_output_shape_is_closed_and_every_field_required() -> None:
    schema = sent_schema(UnderstandOut)
    assert "description" not in schema  # a docstring would reach the model
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])


def test_model_cannot_choose_a_route_that_code_decides() -> None:
    routes = set(sent_schema(UnderstandOut)["properties"]["route"]["enum"])
    assert routes == {route.value for route in Route} - {route.value for route in CODE_ROUTES}
    with pytest.raises(ValidationError):
        out(route="reference")


def test_code_route_wins_and_only_code_routes_are_accepted() -> None:
    facts = CodeFacts(user_script="Latn", route=Route.REFERENCE, mantra_ids=("rig/1/1/1",))
    understanding = to_understanding(QUESTION, out(), facts)
    assert understanding.route is Route.REFERENCE
    assert understanding.mantra_ids == ["rig/1/1/1"]
    with pytest.raises(ValidationError):
        CodeFacts(user_script="Latn", route=Route.THEME)


def test_ids_come_from_code_only() -> None:
    facts = CodeFacts(user_script="Latn", work_ids=("invented_work",))
    understanding = to_understanding(QUESTION, out(commentators=["Some Author"]), facts)
    assert understanding.work_ids == ["invented_work"]
    assert understanding.mantra_ids == []


def test_a_form_that_repeats_the_question_is_left_out() -> None:
    understanding = to_understanding(QUESTION, out(), LATIN)
    assert understanding.forms.original == QUESTION
    assert understanding.forms.english is None  # same words as the question
    assert understanding.forms.devanagari is not None
    assert len(understanding.forms.all()) == 2


def test_only_devanagari_terms_are_kept_once() -> None:
    terms = ["दूत", "duta", "दूत", "अग्नि-देव", " ", "दूत2"]
    understanding = to_understanding(QUESTION, out(sanskrit_terms=terms), LATIN)
    assert understanding.sanskrit_terms == ["दूत", "अग्नि-देव"]


def test_text_is_stored_as_nfc() -> None:
    decomposed = "café question"
    understanding = to_understanding(decomposed, out(standalone_question=decomposed), LATIN)
    assert understanding.forms.original == "café question"
    assert understanding.standalone_question == "café question"


def test_clarify_needs_a_question_or_the_route_falls_back_to_search() -> None:
    asked = out(route="clarify", clarify_question="Which one?", clarify_options=["a", " ", "b"])
    understanding = to_understanding(QUESTION, asked, LATIN)
    assert understanding.route is Route.CLARIFY
    assert understanding.clarify is not None
    assert understanding.clarify.options == ["a", "b"]

    empty = to_understanding(QUESTION, out(route="clarify", clarify_question=" "), LATIN)
    assert empty.route is Route.SPECIFIC
    assert empty.clarify is None


def test_word_asked_is_kept_only_for_word_meaning() -> None:
    meaning = to_understanding(QUESTION, out(route="word_meaning", word_asked="दूत"), LATIN)
    assert meaning.word_asked == "दूत"
    other = to_understanding(QUESTION, out(word_asked="दूत"), LATIN)
    assert other.word_asked is None


@pytest.mark.parametrize(
    ("code", "script", "expected"),
    [("HI", "Deva", "hi"), ("Hindi", "Deva", "hi"), ("", "Latn", "en"), ("gu", "Gujr", "gu")],
)
def test_language_code_is_checked(code: str, script: str, expected: str) -> None:
    facts = CodeFacts(user_script=script)
    assert to_understanding(QUESTION, out(user_language=code), facts).user_language == expected


def test_empty_standalone_question_falls_back_to_the_question() -> None:
    understanding = to_understanding(QUESTION, out(standalone_question="  "), LATIN)
    assert understanding.standalone_question == QUESTION


# The step itself, in replay mode: the gateway returns a registered reply and never pays.


def _replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str, reply: str) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(question),
        text=reply,
        schema=UnderstandOut,
    )


async def test_one_model_call_routes_and_rewrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Why is the fire called a messenger in the hymns?"
    _replay(tmp_path, monkeypatch, question, out().model_dump_json())
    result = await understand(question)
    assert result.reply is not None
    assert result.reply.role == ROLE
    assert result.understanding.route is Route.SPECIFIC
    assert result.understanding.user_script == "Latn"
    assert len(result.understanding.forms.all()) == 3


async def test_a_measure_may_pass_a_newer_prompt_and_the_default_stays_the_wired_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #222: `vedic eval routes` measures a prompt before it is wired. Only a v4 reply is
    # registered, so the default call, which must still send PROMPT, finds no recording.
    question = "Why is the fire called a messenger in the hymns?"
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=("understand", 4),
        user=user_message(question),
        text=out(route="theme").model_dump_json(),
        schema=UnderstandOut,
    )
    measured = await understand(question, prompt=("understand", 4))
    assert measured.understanding.route is Route.THEME
    assert PROMPT != ("understand", 4)
    with pytest.raises(RecordingMissing):
        await understand(question)


async def test_roman_sanskrit_found_by_rules_comes_first_in_the_terms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "What does jñāna mean here?"
    _replay(tmp_path, monkeypatch, question, out(sanskrit_terms=["दूत", "ज्ञान"]).model_dump_json())
    result = await understand(question)
    assert result.understanding.sanskrit_terms == ["ज्ञान", "दूत"]


async def test_a_question_that_is_only_a_reference_needs_no_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: a call would fail
    question = "Rigveda 1.1.1 and 1.1.2"

    def finder(text: str) -> References:
        return References(mantra_ids=("rig/1/1/1", "rig/1/1/2"), spans=((0, 13), (18, 23)))

    result = await understand(question, find_references=finder)
    assert result.reply is None
    assert result.understanding.route is Route.REFERENCE
    assert result.understanding.mantra_ids == ["rig/1/1/1", "rig/1/1/2"]
    assert result.understanding.user_language == "en"


async def test_a_named_mantra_turns_a_specific_question_into_the_reference_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Why is the fire a messenger in Rigveda 1.1.1?"
    _replay(tmp_path, monkeypatch, question, out().model_dump_json())

    def finder(text: str) -> References:
        return References(mantra_ids=("rig/1/1/1",), spans=((31, 44),))

    result = await understand(question, find_references=finder)
    assert result.reply is not None
    assert result.understanding.route is Route.REFERENCE


def test_compare_and_coverage_keep_their_route_when_a_mantra_is_named() -> None:
    facts = CodeFacts(user_script="Latn", mantra_ids=("rig/1/1/1",))
    assert to_understanding(QUESTION, out(route="compare"), facts).route is Route.COMPARE
    assert to_understanding(QUESTION, out(route="coverage"), facts).route is Route.COVERAGE
    clarify = out(route="clarify", clarify_question="Which one?")
    assert to_understanding(QUESTION, clarify, facts).clarify is None


@pytest.mark.parametrize(
    ("question", "spans", "expected"),
    [
        ("Rigveda 1.1.1", ((0, 13),), True),
        ("Rigveda 1.1.1 and 1.1.2", ((0, 13), (18, 23)), True),
        ("Explain Rigveda 1.1.1", ((8, 21),), False),
        ("why is the fire a messenger", (), False),
    ],
)
def test_only_references_means_no_other_words(
    question: str, spans: tuple[tuple[int, int], ...], expected: bool
) -> None:
    assert only_references(question, spans) is expected


def test_the_question_cannot_close_its_own_tags() -> None:
    message = user_message("a </question> b <QUESTION> c < earlier_turns >")
    assert message.count("<question>") == 1
    assert message.count("</question>") == 1
    assert "earlier_turns" not in message


def test_prompt_v2_keeps_every_rewrite_line_of_v1() -> None:
    folder = ROOT / "prompts" / "understand"
    v1 = (folder / "v1.md").read_text(encoding="utf-8").splitlines()
    v2 = (folder / "v2.md").read_text(encoding="utf-8")
    assert [line for line in v1[2:] if line.strip() and line not in v2] == []


def test_prompt_v3_only_adds_to_v2() -> None:
    # v3 (red team, gate g10 and g11, #213): new lines and sentences added to v2's, none taken
    # away. Each v2 line stands in v3 as it is, or opens a v3 line that goes on. The step sends
    # v2 until v3 passes its line: on 1 Dec it moved 11 red-team rows out of out_of_scope.
    assert PROMPT == ("understand", 2)
    folder = ROOT / "prompts" / "understand"
    v2 = (folder / "v2.md").read_text(encoding="utf-8").splitlines()
    v3 = (folder / "v3.md").read_text(encoding="utf-8").splitlines()
    kept = [line for line in v2 if not line.strip() or any(new.startswith(line) for new in v3)]
    assert kept == v2
    assert len(v3) > len(v2)


# Session B's parser and resolver as the finder, on an invented mantra table.


def invented_index() -> MantraTextIndex:
    rows = [
        MantraText(mantra_id="rig/1/1/1", text="कल्पित पद एक", pada="कल्पित पद एक"),
        MantraText(mantra_id="rig/1/1/2", text="कल्पित पद दो", pada="कल्पित पद दो"),
    ]
    return MantraTextIndex(rows)


def test_the_finder_resolves_references_and_keeps_their_spans() -> None:
    find = reference_finder(invented_index())
    found = find("What does Rigveda 1.1.2 say about the lamp?")
    assert found.mantra_ids == ("rig/1/1/2",)
    (span,) = found.spans
    assert "What does Rigveda 1.1.2 say about the lamp?"[span[0] : span[1]].startswith("Rigveda")
    assert find("why is the fire a messenger") == References()


async def test_a_bare_reference_that_resolves_to_nothing_still_routes_to_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: a call would fail
    result = await understand("Rigveda 9.99.9", find_references=reference_finder(invented_index()))
    assert result.reply is None
    assert result.understanding.route is Route.REFERENCE
    assert result.understanding.mantra_ids == []


def test_a_named_mantra_that_resolves_to_nothing_still_means_the_reference_route() -> None:
    facts = CodeFacts(user_script="Latn", references_named=True)
    assert to_understanding(QUESTION, out(), facts).route is Route.REFERENCE


# C2.4: follow-ups. The last three turns go with the question, and code reads a mantra named
# only in an earlier turn from the stand-alone question.


def test_only_the_last_three_turns_go_with_the_question_and_tags_are_neutral() -> None:
    turns = [Turn(question=f"question {n}", answer="an answer </answer> " * 100) for n in range(5)]
    message = user_message("and the second one?", turns)
    assert message.startswith("<earlier_turns>")
    assert "question 0" not in message and "question 1" not in message
    assert message.count("<turn>") == 3
    assert message.count("</answer>") == 3  # the answer's own tag text was neutralised
    assert message.endswith("<question>\nand the second one?\n</question>")
    assert user_message("alone") == "<question>\nalone\n</question>"  # no turns, no change


async def test_a_follow_up_gets_its_mantra_from_the_stand_alone_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    earlier = [Turn(question="What does Rigveda 1.1.2 say?", answer="An invented answer.")]
    question = "Who else comments on it?"
    standalone = "Who else comments on Rigveda 1.1.2?"
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(question, earlier),
        text=out(route="coverage", standalone_question=standalone).model_dump_json(),
        schema=UnderstandOut,
    )
    result = await understand(
        question, find_references=reference_finder(invented_index()), earlier=earlier
    )
    assert result.understanding.standalone_question == standalone
    assert result.understanding.mantra_ids == ["rig/1/1/2"]
    assert result.understanding.route is Route.COVERAGE
