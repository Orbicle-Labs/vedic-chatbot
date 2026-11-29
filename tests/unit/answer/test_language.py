"""The language rules: the reply's script, quotes, and small talk. Invented text only."""

from __future__ import annotations

import pytest

from vedic.answer.checks import decide
from vedic.answer.language import language_ok, small_talk, talk_language
from vedic.answer.replies import fixed_reply
from vedic.contracts.models import Citation, Decision, Sentence, SentenceChecks


def sentence(text: str, cited: str = "दीपक सदा जलता है। ") -> Sentence:
    citation = Citation(passage_id="p1", cited_text=cited, start_block=0, end_block=1)
    return Sentence(
        text=text, citations=[citation], checks=SentenceChecks(id_ok=True, span_ok=True)
    )


@pytest.mark.parametrize(
    ("text", "script", "ok"),
    [
        ("The commentator says the lamp always burns.", "Latn", True),
        ('The commentator writes "दीपक सदा जलता है" and means the lamp burns.', "Latn", True),
        ("टीकाकार कहते हैं कि दीपक सदा जलता है।", "Deva", True),
        ("टीकाकार कहते हैं कि दीपक सदा जलता है।", "Latn", False),  # Hindi in an English reply
        ("The commentator says the lamp always burns.", "Deva", False),
        ("दीपक सदा जलता है।", "Latn", True),  # a word-for-word quote of its cited text
        ("Tikakar kehte hain ki deepak sada jalta hai.", "Latn", True),  # Roman Hindi
    ],
)
def test_a_sentence_must_be_in_the_reply_script_except_for_quotes(
    text: str, script: str, ok: bool
) -> None:
    assert language_ok(sentence(text), script) is ok


def test_a_sentence_in_the_wrong_script_counts_as_dropped_in_the_decision() -> None:
    wrong = sentence("टीकाकार कहते हैं कि दीपक सदा जलता है।")
    right = sentence("The commentator says the lamp always burns.")
    outcome = decide(
        can_answer=True,
        sentences=[wrong, wrong, right],
        also=lambda s: language_ok(s, "Latn"),
    )
    assert outcome.decision is Decision.PARTIAL
    assert outcome.kept == (right,)


@pytest.mark.parametrize(
    ("question", "kind", "language", "script"),
    [
        ("Hello!", "greeting", "en", "Latn"),
        ("namaste", "greeting", "hi", "Latn"),
        ("नमस्ते।", "greeting", "hi", "Deva"),
        ("Thank you.", "thanks", "en", "Latn"),
        ("धन्यवाद", "thanks", "hi", "Deva"),
        ("Hello, what does the lamp mean?", None, None, None),
    ],
)
def test_small_talk_alone_is_found_by_rule(
    question: str, kind: str | None, language: str | None, script: str | None
) -> None:
    assert small_talk(question) == kind
    if kind is not None:
        assert talk_language(question) == (language, script)
        assert fixed_reply(kind, language or "en", script or "Latn")  # type: ignore[arg-type]
