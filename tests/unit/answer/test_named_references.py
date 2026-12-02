"""Audit item 3.2: a sentence that names a mantra the library does not hold is not shown.

A reference the parser finds but the library resolves to nothing once passed as if the
sentence named no mantra at all, alone or beside a real one. Now a reference to one mantra that
does not exist drops the sentence (`unknown_mantra`), unless the cited commentary names the
same reference itself. The real parser and index run over invented mantras; the passages are
invented too."""

from __future__ import annotations

import pytest

from vedic.answer.checks import SentenceRules, cites_what_it_names, names_unknown_mantra
from vedic.answer.understand import reference_finder
from vedic.contracts.models import Citation, Passage, Sentence, SentenceChecks, Support
from vedic.search.exact import MantraText, MantraTextIndex

INDEX = MantraTextIndex(
    [
        MantraText("rig/1/1/1", "कल्पितम् प्रथमम्"),
        MantraText("rig/1/1/2", "कल्पितम् द्वितीयम्"),
        MantraText("rig/1/1/3", "कल्पितम् तृतीयम्"),
        MantraText("rig/1/2/1", "कल्पितम् अन्यत्"),
    ]
)
FIND = reference_finder(INDEX)


def passage(passage_id: str, mantra_id: str, work_id: str) -> Passage:
    return Passage(
        passage_id=passage_id,
        record_id=passage_id,
        mantra_id=mantra_id,
        work_id=work_id,
        lang="hi",
        text="कल्पित टीका। दीपक जलता है।",
    )


PASSAGES = {
    "p1": passage("p1", "rig/1/1/1", "wa"),
    "p2": passage("p2", "rig/1/1/2", "wa"),
    "p1b": passage("p1b", "rig/1/1/1", "wb"),
}
CHECKED = SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED)


def says(text: str, *cited: str, cited_text: str = "दीपक जलता है।") -> Sentence:
    return Sentence(
        text=text,
        citations=[
            Citation(passage_id=p, cited_text=cited_text, start_block=1, end_block=2) for p in cited
        ],
        checks=CHECKED,
    )


RULES = SentenceRules(script="Latn", passages=PASSAGES, find=FIND)


def test_the_finder_tells_a_mantra_the_library_lacks_from_no_reference() -> None:
    assert FIND("The lamp burns.").unresolved == ()
    assert FIND("Rigveda 1.1.1 says the lamp burns.").unresolved == ()
    assert FIND("Rigveda 1.1.9 says the lamp burns.").unresolved == ("rig/1/1/9",)


@pytest.mark.parametrize(
    ("text", "cited", "dropped"),
    [
        # no reference, and a real one cited
        ("The lamp burns.", ("p1",), None),
        ("Rigveda 1.1.1 says the lamp burns.", ("p1",), None),
        # an invented reference, alone and beside a real cited one
        ("Rigveda 1.1.9 says the lamp burns.", ("p1",), "unknown_mantra"),
        ("Rigveda 1.1.1 and Rigveda 1.1.9 say the lamp burns.", ("p1",), "unknown_mantra"),
        # a hymn holding the cited mantra; a range cited whole; a range not cited whole
        ("Hymn Rigveda 1.1 says the lamp burns.", ("p1",), None),
        ("Rigveda 1.1.1-2 say the lamp burns.", ("p1", "p2"), None),
        ("Rigveda 1.1.1-2 say the lamp burns.", ("p1",), "uncited_mantra"),
        # a range that runs past its hymn's last mantra names mantras that do not exist
        ("Rigveda 1.1.2-5 say the lamp burns.", ("p2",), "unknown_mantra"),
        # a real reference attached to a passage on another mantra
        ("Rigveda 1.1.2 says the lamp burns.", ("p1",), "uncited_mantra"),
        # the right mantra in another commentator's work: which work said it is the
        # attribution and support checks' to judge, not this one
        ("Rigveda 1.1.1 says the lamp burns.", ("p1b",), None),
        # a hymn the index cannot tell from one too large to list is left alone, as before
        ("Hymn Rigveda 1.9 says the lamp burns.", ("p1",), None),
    ],
)
def test_a_sentence_is_dropped_for_a_mantra_it_names_but_the_library_lacks(
    text: str, cited: tuple[str, ...], dropped: str | None
) -> None:
    assert RULES.dropped_by(says(text, *cited)) == dropped


def test_a_cross_reference_the_cited_commentary_makes_itself_may_be_repeated() -> None:
    # The commentary names a mantra of a numbering the library does not hold; a sentence that
    # repeats its words names nothing the source does not.
    quoting = says("As Rigveda 1.1.9 says, the lamp burns.", "p1", cited_text="ऋ० १.१.९ दीपक")
    assert not names_unknown_mantra(quoting, FIND)
    assert RULES.dropped_by(quoting) is None
    # A real mantra named only in the cited text counts as cited, as before (D-54).
    real = says("As Rigveda 1.1.2 says, the lamp burns.", "p1", cited_text="ऋ० १.१.२ दीपक")
    assert cites_what_it_names(real, PASSAGES, FIND)


def test_a_finder_that_does_not_say_what_is_missing_drops_nothing_new() -> None:
    def old(text: str) -> object:
        return FIND(text).model_copy(update={"unresolved": ()})

    assert not names_unknown_mantra(says("Rigveda 1.1.9 says it.", "p1"), old)  # type: ignore[arg-type]
