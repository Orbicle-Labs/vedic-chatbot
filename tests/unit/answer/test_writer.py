"""The writer: sentence blocks, and the stream turned into sentences. Invented text only."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.answer.deep_writer import prompt_for as deep_prompt_for
from vedic.answer.writer import (
    PROMPT,
    ROLE,
    SentenceAssembler,
    WriterEvent,
    blocks_text,
    documents_for,
    prompt_for,
    split_sentences,
    user_message,
    write,
)
from vedic.contracts.models import Passage
from vedic.llm import Citation as CitedBlocks
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway


def passage(passage_id: str, text: str) -> Passage:
    return Passage(
        passage_id=passage_id,
        record_id="r",
        mantra_id="rig/1/1/1",
        work_id="w",
        lang="hi",
        text=text,
    )


@pytest.mark.parametrize(
    ("text", "blocks"),
    [
        ("पहला वाक्य है। दूसरा वाक्य है।", ("पहला वाक्य है। ", "दूसरा वाक्य है।")),
        ("एक पद ॥१॥ दूसरा पद ॥ २ ॥ अन्त", ("एक पद ॥१॥ ", "दूसरा पद ॥ २ ॥ ", "अन्त")),
        ("The lamp burns. Is it lit? Yes!", ("The lamp burns. ", "Is it lit? ", "Yes!")),
        (
            "See verse 1.1.1 and its notes. Then more.",
            ("See verse 1.1.1 and its notes. ", "Then more."),
        ),
        ("Item 3. stays whole", ("Item 3. stays whole",)),  # a list number is no end
        ("line one\nline two", ("line one\n", "line two")),
        ("no end at all", ("no end at all",)),
        ("ends with space. ", ("ends with space. ",)),
        ("  leading space. Next.", ("  leading space. ", "Next.")),
    ],
)
def test_a_passage_is_cut_into_sentences_that_join_back_exactly(
    text: str, blocks: tuple[str, ...]
) -> None:
    assert split_sentences(text) == blocks
    assert "".join(split_sentences(text)) == text


def test_every_block_has_words_so_the_api_accepts_it() -> None:
    for block in split_sentences("।। पहला। \n\n दूसरा॥\n"):
        assert block.strip()


def test_documents_keep_the_passage_ids_order_and_titles() -> None:
    docs = documents_for(
        [passage("p2", "दो। तीन।"), passage("p1", "एक।")], titles={"p1": "An invented work"}
    )
    assert [doc.passage_id for doc in docs] == ["p2", "p1"]
    assert docs[0].blocks == ("दो। ", "तीन।")
    assert (docs[0].title, docs[1].title) == (None, "An invented work")


def cite(passage_id: str, start: int, end: int, text: str = "x") -> CitedBlocks:
    return CitedBlocks(passage_id=passage_id, block_start=start, block_end=end, cited_text=text)


def test_a_sentence_carries_the_citations_of_every_segment_it_came_from() -> None:
    assembler = SentenceAssembler()
    out = assembler.add("The first author says ", [])
    out += assembler.add("the lamp is a guide", [cite("p1", 0, 1)])
    out += assembler.add(". The second disagrees", [])
    out += assembler.add(" and calls it a sign.", [cite("p2", 1, 2)])
    out += assembler.finish()
    assert [s.text for s in out] == [
        "The first author says the lamp is a guide.",
        "The second disagrees and calls it a sign.",
    ]
    assert [[c.passage_id for c in s.citations] for s in out] == [["p1"], ["p2"]]
    assert out[1].citations[0].start_block == 1
    assert out[1].citations[0].end_block == 2


def test_a_cited_segment_that_spans_two_sentences_supports_both() -> None:
    assembler = SentenceAssembler()
    out = assembler.add("One point. Another point.", [cite("p1", 0, 2)])
    out += assembler.finish()
    assert [[c.passage_id for c in s.citations] for s in out] == [["p1"], ["p1"]]


def test_the_not_in_passages_word_is_no_sentence() -> None:
    assembler = SentenceAssembler()
    assert assembler.add("NOT_IN_PASSAGES", []) == []
    assert assembler.finish() == []
    assert assembler.not_in_passages


def test_the_cited_blocks_text_is_what_we_sent() -> None:
    (doc,) = documents_for([passage("p1", "पहला वाक्य है। दूसरा वाक्य है।")])
    assert blocks_text(doc, cite("p1", 1, 2)) == "दूसरा वाक्य है।"


QUESTION = "Why is the lamp kept burning?"
PASSAGES = [
    passage("p1", "दीपक सदा जलता है। वह मार्ग दिखाता है।"),
    passage("p2", "The lamp is a sign of care. It is never left out."),
]


async def run_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, segments: list[CannedSegment]
) -> list[WriterEvent]:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=ROLE,
        prompt=PROMPT,
        user=user_message(QUESTION, "en", "Latn"),
        documents=documents_for(PASSAGES),
        segments=segments,
    )
    return [event async for event in write(QUESTION, PASSAGES, language="en", script="Latn")]


async def test_the_stream_becomes_cited_sentences_and_ends_with_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await run_write(
        tmp_path,
        monkeypatch,
        [
            ("One commentator says ", []),
            ("the lamp always burns and shows the way", [("p1", 0, 2)]),
            (". Another calls it ", []),
            ("a sign of care", [("p2", 0, 1)]),
            (".", []),
        ],
    )
    sentences = [event.sentence for event in events if event.sentence is not None]
    assert [s.text for s in sentences] == [
        "One commentator says the lamp always burns and shows the way.",
        "Another calls it a sign of care.",
    ]
    first, second = sentences
    assert first.citations[0].cited_text == "दीपक सदा जलता है। वह मार्ग दिखाता है।"
    assert second.citations[0].cited_text == "The lamp is a sign of care. "
    done = events[-1]
    assert done.kind == "done"
    assert done.reply is not None
    assert not done.not_in_passages


async def test_a_reply_that_finds_nothing_gives_no_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await run_write(tmp_path, monkeypatch, [("NOT_IN_PASSAGES", [])])
    assert [event.kind for event in events] == ["done"]
    assert events[0].not_in_passages


def test_a_reported_gap_is_a_signal_and_never_shown_even_when_glued_to_a_sentence() -> None:
    assembler = SentenceAssembler()
    out = assembler.add("The lamp burns.PARTLY_IN_PASSAGES", [cite("p1", 0, 1)])
    out += assembler.finish()
    assert [s.text for s in out] == ["The lamp burns."]
    assert assembler.gap_reported
    assert not assembler.not_in_passages


async def test_the_gap_reaches_the_done_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await run_write(
        tmp_path,
        monkeypatch,
        [("The lamp always burns.", [("p1", 0, 1)]), ("\nPARTLY_IN_PASSAGES", [])],
    )
    assert [event.kind for event in events] == ["sentence", "done"]
    assert events[-1].gap_reported


# C4.2: a full stop that closes a short title does not end a sentence.


def test_an_abbreviation_stays_with_its_sentence_when_the_answer_is_cut() -> None:
    assembler = SentenceAssembler()
    text = "पं. कल्पित शर्मा कहते हैं कि दीपक जलता है। Dr. Invent agrees. It shows the way."
    out = assembler.add(text, []) + assembler.finish()
    assert [s.text for s in out] == [
        "पं. कल्पित शर्मा कहते हैं कि दीपक जलता है।",
        "Dr. Invent agrees.",
        "It shows the way.",
    ]


def test_a_passages_blocks_never_hold_a_title_alone_and_still_join_back() -> None:
    text = "डॉ. कल्पित कहते हैं। Pt. Invent writes so. Then it ends."
    blocks = split_sentences(text)
    assert blocks == ("डॉ. कल्पित कहते हैं। ", "Pt. Invent writes so. ", "Then it ends.")
    assert "".join(blocks) == text


def test_a_hindi_sentence_ending_in_a_full_stop_still_ends_there() -> None:
    # Only known titles keep their full stop inside a sentence (D's note on the C4.2 fix).
    assembler = SentenceAssembler()
    out = assembler.add("पं. कल्पित कहते हैं. दूसरा वाक्य है।", []) + assembler.finish()
    assert [s.text for s in out] == ["पं. कल्पित कहते हैं.", "दूसरा वाक्य है।"]


def test_an_ellipsis_inside_a_quotation_does_not_end_the_sentence() -> None:
    # #45: a quotation shortened with "..." was shown as three sentences, two of them a few
    # words only (q1051 of 29 Nov). An ellipsis never ends a sentence; the end after it does.
    assembler = SentenceAssembler()
    sentences = [
        'कल्पित भाष्य में पंक्ति है "अमुक न ... तमुक ... धमुक" इसी उपमा में।',
        'The invented line reads "amuka ... tamuka" and it ends.',
        "Next one.",
    ]
    out = assembler.add(" ".join(sentences), []) + assembler.finish()
    assert [s.text for s in out] == sentences


def test_a_short_veda_reference_stays_inside_its_sentence() -> None:
    # "ऋ. 1.1.1" is how commentaries write a reference; its full stop ends no block.
    text = "इसका प्रमाण ऋ. 1.1.1 में है। Compare RV. 1.1.2 here."
    assert split_sentences(text) == ("इसका प्रमाण ऋ. 1.1.1 में है। ", "Compare RV. 1.1.2 here.")


# C4.2: the prompt for each setting of attribution and gap_rule, and that each file exists.

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("naming", "strict", "version"),
    [(False, False, 6), (True, False, 3), (False, True, 4), (True, True, 5)],
)
def test_the_writer_prompt_follows_the_two_settings(
    naming: bool, strict: bool, version: int
) -> None:
    name, chosen = prompt_for(naming=naming, strict_gap=strict)
    assert (name, chosen) == ("write_normal", version)
    assert (ROOT / "prompts" / name / f"v{chosen}.md").exists()


@pytest.mark.parametrize(
    ("naming", "strict", "version"),
    [(False, False, 1), (True, False, 2), (False, True, 3), (True, True, 4)],
)
def test_the_deep_writer_prompt_follows_the_two_settings(
    naming: bool, strict: bool, version: int
) -> None:
    name, chosen = deep_prompt_for(naming=naming, strict_gap=strict)
    assert (name, chosen) == ("write_deep", version)
    assert (ROOT / "prompts" / name / f"v{chosen}.md").exists()


def test_a_strict_gap_prompt_changes_only_the_gap_rule() -> None:
    def lines(version: int) -> list[str]:
        text = (ROOT / "prompts" / "write_normal" / f"v{version}.md").read_text(encoding="utf-8")
        return text.splitlines()

    changed = [a for a, b in zip(lines(2), lines(4), strict=True) if a != b]
    assert len(changed) == 1 and "PARTLY_IN_PASSAGES" in changed[0]


def test_the_prayer_prompt_is_the_default_writer_plus_one_rule() -> None:
    # #45 kind 2: v7 = v6 plus one rule on a prayer, a request or a wish, for a paired run on
    # the lead's word. Not wired: the default stays v6 until that run's line passes.
    def lines(version: int) -> list[str]:
        text = (ROOT / "prompts" / "write_normal" / f"v{version}.md").read_text(encoding="utf-8")
        return text.splitlines()

    added = [line for line in lines(7) if line not in lines(6)]
    assert len(lines(7)) == len(lines(6)) + 1
    assert len(added) == 1 and "prayer" in added[0] and "never that the thing is so" in added[0]
    assert PROMPT == ("write_normal", 6)
