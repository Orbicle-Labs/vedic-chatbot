"""The script an approved answer is written in, for the match by script (audit 2.4, session C on
dda2a28). The writer quotes in the document's language, so an English or Roman Hindi answer
may hold long Devanagari quotes. Only the answer's own words count: letters in quotation marks
and the cited texts are left out. Invented text only."""

from __future__ import annotations

import pytest

from vedic.answer.approved import ApprovedAnswer, answer_script
from vedic.contracts.models import Citation, Sentence

QUOTE = "कल्पितः दीपः सदा ज्वलति, मार्गं च दर्शयति सर्वदा"


def sentence(text: str, cited: str = QUOTE) -> Sentence:
    return Sentence(
        text=text,
        citations=[Citation(passage_id="p1", cited_text=cited, start_block=0, end_block=1)],
    )


def answer(*sentences: Sentence) -> ApprovedAnswer:
    return ApprovedAnswer(approved_answer_id="aa", question="q", language="en", sentences=sentences)


@pytest.mark.parametrize(
    ("sentences", "script"),
    [
        # English, quoting in Devanagari at more length than its own words
        ((sentence(f'The commentator says "{QUOTE}".'),), "Latn"),
        # the same quote without quotation marks: the cited text itself is left out
        ((sentence(f"The commentator says {QUOTE}."),), "Latn"),
        # Roman Hindi with a Devanagari quote
        ((sentence(f"Tikakar kehte hain “{QUOTE}”."),), "Latn"),
        # Devanagari with an English proper name stays Devanagari
        ((sentence("कल्पित टीकाकार Invented Writer के अनुसार दीपक जलता है।", cited="दीपक"),), "Deva"),
        # an answer that is all quotes is judged by its quotes, as before
        ((sentence(f'"{QUOTE}"'),), "Deva"),
    ],
)
def test_an_answer_s_script_is_that_of_its_own_words(
    sentences: tuple[Sentence, ...], script: str
) -> None:
    assert answer_script(answer(*sentences)) == script
