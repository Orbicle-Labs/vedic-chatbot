"""The understand step's output shape, and how code turns it into `Understanding`.

No model is called. Invented text only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from vedic.answer.understand import (
    CodeFacts,
    RewriteOut,
    UnderstandOut,
    to_understanding,
)
from vedic.contracts.models import Route
from vedic.llm.gateway import claude_call

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_V1 = ROOT / "prompts" / "understand" / "schema.json"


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


def test_v1_schema_file_is_what_the_gateway_sends() -> None:
    assert sent_schema(RewriteOut) == json.loads(SCHEMA_V1.read_text(encoding="utf-8"))


def test_output_shape_is_closed_and_every_field_required() -> None:
    schema = sent_schema(UnderstandOut)
    assert "description" not in schema  # a docstring would reach the model
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])


def test_model_cannot_choose_a_route_that_code_decides() -> None:
    routes = set(sent_schema(UnderstandOut)["properties"]["route"]["enum"])
    assert routes == {route.value for route in Route} - {"reference", "unsafe"}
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
