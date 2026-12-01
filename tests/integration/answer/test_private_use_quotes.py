"""#237: a quote of a passage that holds private-use characters, through the live writer.

The society's text holds private-use characters, glyphs of a font of its own. The stored text
keeps them, so a quote must keep them too, or rule 6 drops the sentence. The model chooses
blocks and the API returns their text as `cited_text`; this asks whether that text comes back
with the characters unchanged, and whether the sentence then passes the exact-quote check.

Paid: one Sonnet call through the role `write_normal`, with the service's writer prompt, about
one to two cents. Invented text only.

    uv run pytest -m paid tests/integration/answer -s
"""

from __future__ import annotations

import re
import unicodedata

import pytest

from vedic.answer.checks import check_sentence
from vedic.answer.writer import documents_for, write
from vedic.contracts.models import Passage, Sentence
from vedic.llm import Reply

pytestmark = pytest.mark.paid

PRIVATE_USE = re.compile("[-]")

# Invented sentences about a lamp, a river and stones, each holding one of the code points the
# society's text uses most often (#237), inside a word as a font glyph would sit.
PASSAGE = Passage(
    passage_id="p-private-use",
    record_id="r-invented",
    mantra_id="m-invented",
    work_id="w-invented",
    lang="hi",
    text=(
        "दीपक प्रातःकाल नदी के तट पर जलाया जाता है। "
        "वह दीपक तब तक जलता है जब तक नदी जाग न जाए। "
        "खेत में पत्थर गिने जाते हैं, और गिनती संध्या तक चलती है।"
    ),
)
QUESTION = "दीपक कब और कहाँ जलाया जाता है?"


def _private(text: str) -> list[str]:
    return [f"U+{ord(ch):04X}" for ch in PRIVATE_USE.findall(text)]


async def test_a_quote_of_a_passage_with_private_use_characters_keeps_them_and_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [document] = documents_for([PASSAGE])
    # Checked before any money is spent: the text is stored as NFC and every block holds a
    # private-use character, so whatever block the model cites carries one.
    assert unicodedata.is_normalized("NFC", PASSAGE.text)
    assert len(document.blocks) == 3
    assert all(_private(block) for block in document.blocks)
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")

    sentences: list[Sentence] = []
    reply: Reply | None = None
    async for event in write(QUESTION, [PASSAGE], language="hi", script="Deva"):
        if event.sentence is not None:
            sentences.append(event.sentence)
        reply = event.reply or reply

    assert reply is not None and reply.stop_reason == "end_turn"
    cited = [sentence for sentence in sentences if sentence.citations]
    assert cited, "the writer cited nothing"
    rows = []
    for sentence in cited:
        checked = check_sentence(
            sentence, {PASSAGE.passage_id: PASSAGE}, {PASSAGE.passage_id: document}
        )
        for citation in sentence.citations:
            sent = "".join(document.blocks[citation.start_block : citation.end_block])
            rows.append(
                (
                    citation.start_block,
                    citation.end_block,
                    _private(sent),
                    _private(citation.cited_text),
                    citation.cited_text == sent,
                    checked.checks.span_ok,
                )
            )
    print(
        f"\nPRIVATE-USE call={reply.call_id} model={reply.model} sentences={len(sentences)} "
        f"cited={len(cited)} cost=${reply.cost_usd:.5f}"
    )
    for start, end, sent_chars, back_chars, same, span_ok in rows:
        print(
            f"  blocks {start}:{end} sent={sent_chars} back={back_chars} "
            f"identical={same} span_ok={span_ok}"
        )
    for _, _, sent_chars, back_chars, same, span_ok in rows:
        assert back_chars == sent_chars, "the API changed or dropped a private-use character"
        assert same, "the cited text differs from the blocks we sent"
        assert span_ok, "the sentence fails the exact-quote check"
