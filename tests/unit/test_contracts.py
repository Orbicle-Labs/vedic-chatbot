from __future__ import annotations

import pytest
from pydantic import ValidationError

from vedic.contracts import (
    Answer,
    Citation,
    Decision,
    Hit,
    QuestionForms,
    Route,
    Sentence,
    Support,
    Understanding,
)


def _understanding() -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi",
        user_script="Latn",
        standalone_question="agni ka kya arth hai",
        forms=QuestionForms(
            original="agni ka kya arth hai",
            devanagari="अग्नि का क्या अर्थ है",
            english="What does Agni mean?",
        ),
    )


def test_forms_lists_every_form_that_exists() -> None:
    assert len(_understanding().forms.all()) == 3
    assert QuestionForms(original="only this").all() == ["only this"]


def test_stage_outputs_cannot_be_edited() -> None:
    understanding = _understanding()
    with pytest.raises(ValidationError):
        understanding.route = Route.THEME  # type: ignore[misc]


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Hit(arm="kw", unit="passage", unit_id="p1", mantra_id="rig/1/1/1", rank=0, score=1.0)
    with pytest.raises(ValidationError):
        Hit.model_validate(
            {
                "arm": "kw",
                "unit": "passage",
                "unit_id": "p1",
                "mantra_id": "rig/1/1/1",
                "rank": 1,
                "score": 1.0,
                "extra": True,
            }
        )


def test_a_sentence_starts_unchecked() -> None:
    sentence = Sentence(
        text="An invented sentence.",
        citations=[Citation(passage_id="p1", cited_text="invented", start_block=0, end_block=1)],
    )
    assert sentence.checks.support is Support.NOT_CHECKED
    assert not sentence.checks.span_ok
    answer = Answer(
        request_id="r1", decision=Decision.ANSWERED, language="hi", sentences=[sentence]
    )
    assert answer.references == []
