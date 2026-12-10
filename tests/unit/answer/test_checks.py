"""The sentence checks, the decision table and the fixed replies. Invented text only."""

from __future__ import annotations

import pytest

from vedic.answer.checks import (
    SentenceRules,
    borrowed,
    check_sentence,
    cites_what_it_names,
    decide,
    named_works,
    passes,
    points_elsewhere,
)
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.understand import ReferenceFinder, References
from vedic.answer.writer import documents_for
from vedic.contracts.models import (
    Citation,
    Decision,
    Passage,
    Sentence,
    SentenceChecks,
    Support,
)

TEXT = "दीपक सदा जलता है। वह मार्ग दिखाता है।"
PASSAGE = Passage(
    passage_id="p1", record_id="r", mantra_id="rig/1/1/1", work_id="w", lang="hi", text=TEXT
)
SELECTED = {"p1": PASSAGE}
DOCUMENTS = {doc.passage_id: doc for doc in documents_for([PASSAGE])}


def cited(
    passage_id: str = "p1", text: str = "वह मार्ग दिखाता है।", start: int = 1, end: int = 2
) -> Sentence:
    citation = Citation(passage_id=passage_id, cited_text=text, start_block=start, end_block=end)
    return Sentence(text="It shows the way.", citations=[citation])


def checked(sentence: Sentence) -> Sentence:
    return check_sentence(sentence, SELECTED, DOCUMENTS)


def test_a_sentence_citing_the_selected_passage_word_for_word_passes() -> None:
    result = checked(cited())
    assert result.checks.id_ok and result.checks.span_ok
    assert passes(result)


def test_a_citation_of_a_passage_that_was_not_selected_fails_the_source_check() -> None:
    result = checked(cited(passage_id="p9"))
    assert not result.checks.id_ok
    assert not passes(result)


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("वह मार्ग दिखाता हैं।", 1, 2),  # one letter differs
        ("वह मार्ग दिखाता है।", 0, 1),  # the text of another block
        ("वह मार्ग दिखाता है।", 1, 3),  # a block range past the end
        ("   ", 1, 2),  # nothing quoted
    ],
)
def test_a_quote_that_is_not_the_stored_text_is_dropped(text: str, start: int, end: int) -> None:
    result = checked(cited(text=text, start=start, end=end))
    assert result.checks.id_ok
    assert not result.checks.span_ok
    assert not passes(result)


def test_a_sentence_without_a_citation_has_no_source_and_is_dropped() -> None:
    result = checked(Sentence(text="A claim with no source."))
    assert not result.checks.id_ok
    assert not passes(result)


def test_an_unsupported_sentence_is_dropped_and_an_unchecked_one_is_not() -> None:
    good = checked(cited())
    unsupported = good.model_copy(
        update={"checks": SentenceChecks(id_ok=True, span_ok=True, support=Support.NOT_SUPPORTED)}
    )
    assert passes(good)  # support not checked yet
    assert not passes(unsupported)


def sentences(good: int, bad: int) -> list[Sentence]:
    return [checked(cited())] * good + [checked(Sentence(text="No source."))] * bad


@pytest.mark.parametrize(
    ("can_answer", "good", "bad", "gap", "decision"),
    [
        (False, 3, 0, False, Decision.DECLINED),  # the selector says the pool cannot answer
        (True, 0, 2, False, Decision.DECLINED),  # nothing survives
        (True, 0, 0, False, Decision.DECLINED),  # nothing written
        (True, 1, 2, False, Decision.PARTIAL),  # more than half dropped
        (True, 2, 2, False, Decision.ANSWERED),  # exactly half is not more than half
        (True, 3, 0, True, Decision.PARTIAL),  # the writer reported a gap
        (True, 3, 1, False, Decision.ANSWERED),
    ],
)
def test_the_decision_follows_the_table(
    can_answer: bool, good: int, bad: int, gap: bool, decision: Decision
) -> None:
    outcome = decide(can_answer=can_answer, sentences=sentences(good, bad), gap_reported=gap)
    assert outcome.decision is decision
    assert all(passes(sentence) for sentence in outcome.kept)
    if decision is Decision.DECLINED:
        assert outcome.kept == ()


def test_fixed_replies_follow_language_and_script() -> None:
    assert fixed_reply("not_found", "en", "Latn").startswith("The commentaries")
    assert fixed_reply("not_found", "hi", "Deva").endswith("।")
    assert fixed_reply("not_found", "hi", "Latn").isascii()
    assert fixed_reply("not_found", "gu", "Gujr") == fixed_reply("not_found", "en", "Latn")


# D-54: a sentence that names a mantra it does not cite is dropped.


def finder(table: dict[str, tuple[str, ...]]) -> ReferenceFinder:
    """A fake finder: each key found in the text is one reference with those mantra IDs."""

    def find(text: str) -> References:
        groups = tuple(ids for name, ids in table.items() if name in text)
        flat = tuple(dict.fromkeys(i for group in groups for i in group))
        return References(mantra_ids=flat, spans=tuple((0, 1) for _ in groups), groups=groups)

    return find


FIND = finder(
    {
        "Rigveda 1.1.1": ("rig/1/1/1",),
        "Rigveda 1.1.2": ("rig/1/1/2",),
        "Rigveda 1.1": ("rig/1/1/1", "rig/1/1/2", "rig/1/1/3"),  # a hymn
        "Rigveda 9.999.9": (),  # does not resolve
        "ऋ० १.१.२": ("rig/1/1/2",),
    }
)


def naming(text: str, cited_text: str = "वह मार्ग दिखाता है।") -> Sentence:
    citation = Citation(passage_id="p1", cited_text=cited_text, start_block=1, end_block=2)
    return Sentence(text=text, citations=[citation])


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Rigveda 1.1.1 says it shows the way.", True),  # the cited passage's own mantra
        ("It shows the way.", True),  # names no mantra
        ("Rigveda 1.1.2 says it shows the way.", False),  # names a mantra it does not cite
        ("Hymn Rigveda 1.1 says it shows the way.", True),  # a hymn holding the cited mantra
        # resolves to no mantra: names_unknown_mantra judges it (test_named_references.py)
        ("Rigveda 9.999.9 says it shows the way.", True),
    ],
)
def test_a_sentence_that_names_a_mantra_it_does_not_cite_is_dropped(text: str, kept: bool) -> None:
    assert cites_what_it_names(naming(text), SELECTED, FIND) is kept


def test_a_mantra_named_inside_the_cited_text_counts_as_cited() -> None:
    sentence = naming("As in Rigveda 1.1.2, it shows the way.", cited_text="ऋ० १.१.२ वह")
    assert cites_what_it_names(sentence, SELECTED, FIND)


def test_a_finder_without_groups_counts_every_named_mantra_on_its_own() -> None:
    def flat(text: str) -> References:
        return References(mantra_ids=("rig/1/1/1", "rig/1/1/2") if "both" in text else ())

    assert not cites_what_it_names(naming("Name both."), SELECTED, flat)
    assert cites_what_it_names(naming("Name none."), SELECTED, flat)


# C4.2: a sentence that points back (he, there, this commentary) but cites a new source.


def from_passage(text: str, passage: Passage) -> Sentence:
    citation = Citation(passage_id=passage.passage_id, cited_text="x", start_block=0, end_block=1)
    return Sentence(text=text, citations=[citation])


OTHER_WORK = Passage(
    passage_id="p2", record_id="r2", mantra_id="rig/1/1/1", work_id="w2", lang="hi", text="x"
)
OTHER_MANTRA = Passage(
    passage_id="p3", record_id="r3", mantra_id="rig/1/1/2", work_id="w", lang="hi", text="x"
)
BOOK = {"p1": PASSAGE, "p2": OTHER_WORK, "p3": OTHER_MANTRA}


@pytest.mark.parametrize(
    ("text", "passage", "flagged"),
    [
        ("वे आगे कहते हैं कि दीपक जलता है।", OTHER_WORK, True),  # points back, another work
        ("उसी प्रसंग में दीपक जलता है।", OTHER_MANTRA, True),  # same work, another mantra
        ("There it says the lamp burns.", OTHER_WORK, True),
        ("वे आगे कहते हैं कि दीपक जलता है।", PASSAGE, False),  # goes on with the same source
        ("कल्पित भाष्य कहता है कि दीपक जलता है।", OTHER_WORK, False),  # names its source
        ("वेदों में दीपक का वर्णन है।", OTHER_WORK, False),  # "वेद" is not "वे"
        ("Therefore the lamp burns.", OTHER_WORK, False),  # "Therefore" is not "There"
        # A person pointed at after an opening phrase (q1005's form).
        ("दीपक के सन्दर्भ में वे कहते हैं कि वह जलता है।", OTHER_WORK, True),
        ("For the lamp, he says it burns.", OTHER_WORK, True),
        ("दीपक के सन्दर्भ में वे कहते हैं कि वह जलता है।", PASSAGE, False),  # the same source
        ("कल्पित भाष्य में वे दीपक जलाने वाले कहे गए हैं।", OTHER_WORK, False),  # names its work
        ("कल्पित टीकाकार के अनुसार वे दीपक जलाते हैं।", OTHER_WORK, False),  # names a view
        ("दीपक सदा जलता है और सब लोग उसे देखते हैं, वे कहते हैं।", OTHER_WORK, False),  # late
        ("दीपक के सन्दर्भ में वेदों का मत है।", OTHER_WORK, False),  # "वेदों" is not "वे"
        # A person or a work pointed at: the same work on another mantra is the same source.
        ("वे आगे कहते हैं कि दीपक जलता है।", OTHER_MANTRA, False),
        ("इसी अनुवाद के दूसरे अंश में दीपक जलता है।", OTHER_MANTRA, False),
        ("This commentary goes on: the lamp burns.", OTHER_MANTRA, False),
        ("दीपक के सन्दर्भ में वे कहते हैं कि वह जलता है।", OTHER_MANTRA, False),
        ("इसी अनुवाद के दूसरे अंश में दीपक जलता है।", OTHER_WORK, True),  # another work
        # A place pointed at: the same work on another mantra is another place.
        ("There it says the lamp burns.", OTHER_MANTRA, True),
        # "In that", as "in this" (M2's by_part run, 4 Dec): a place, so the same mantra too.
        ("उसमें दीपक जलता है।", OTHER_WORK, True),
        ("उसमें दीपक जलता है।", OTHER_MANTRA, True),
        ("उसमें दीपक जलता है।", PASSAGE, False),
        ("उसमेंकल दीपक जलता है।", OTHER_WORK, False),  # a longer invented word is not "उसमें"
        # D's baseline of 4 Dec (C4.2): English possessives, "it", and Roman Hindi spelled with w.
        ("His invented gloss calls the lamp a guide.", OTHER_WORK, True),
        ("His invented gloss calls the lamp a guide.", OTHER_MANTRA, False),  # the same work
        ("For him the lamp is a guide.", OTHER_WORK, True),
        ("In his reading the lamp is a guide.", OTHER_WORK, True),
        ("In his reading the lamp is a guide.", PASSAGE, False),
        ("It glosses the lamp as a guide.", OTHER_WORK, True),
        ("It glosses the lamp as a guide.", OTHER_MANTRA, False),  # a work: the same work
        ("It's the lamp that guides.", OTHER_WORK, True),
        ("उसके अनुसार दीपक जलता है।", OTHER_WORK, True),
        ("उसके अनुसार दीपक जलता है।", OTHER_MANTRA, False),
        ("Wahi bhashya kehta hai ki deepak jalta hai.", OTHER_WORK, True),
        ("Wahi bhashya kehta hai ki deepak jalta hai.", OTHER_MANTRA, False),  # the same work
        ("Wahan deepak jalta hai.", OTHER_MANTRA, True),  # a place: the same mantra too
        ("Wahin deepak jalta hai.", OTHER_WORK, True),
        ("History tells of the lamp.", OTHER_WORK, False),  # "History" is not "his"
        # C4.2 gap 2 (4 Dec): "its" points at the work just cited, as "it" does.
        ("Its summary calls the lamp a guide.", OTHER_WORK, True),
        ("Its summary calls the lamp a guide.", OTHER_MANTRA, False),  # the same work
        ("Itself a guide, the lamp burns.", OTHER_WORK, False),  # "Itself" is not "its"
        # "Further on": the same work, unless the opening words name a source.
        ("Aage kaha gaya hai ki kalpit deepak jalta hai.", OTHER_WORK, True),
        ("Aage kaha gaya hai ki kalpit deepak jalta hai.", OTHER_MANTRA, False),  # same work
        ("Aagey kalpit deepak jalta hai.", OTHER_WORK, True),
        ("आगे कल्पित टीका दीपक को जलता कहती है।", PASSAGE, False),
        ("आगे वहीं कल्पित दीपक जलता है।", OTHER_WORK, True),
        ("आगे कल्पित टीका दीपक को जलता कहती है।", OTHER_WORK, False),  # names a source
        ("Aage, kalpit bhashya ke anusar deepak jalta hai.", OTHER_WORK, False),  # names one
        ("Aagman par kalpit deepak jalta hai.", OTHER_WORK, False),  # "Aagman" is not "aage"
        ("आगेसर कल्पित दीपक जलता है।", OTHER_WORK, False),  # a longer invented word
        ("Items of the rite include a lamp.", OTHER_WORK, False),  # "Items" is not "it"
        ("Inside his hut a lamp burns.", OTHER_WORK, False),  # only "in his" at the start
        # C4.2 gap 2b (4 Dec): Roman "us bhashya", and "wah" a little later, as "ve" is.
        ("Us bhashya mein kalpit deepak jalta hai.", OTHER_WORK, True),
        ("Us bhashya mein kalpit deepak jalta hai.", OTHER_MANTRA, False),  # the same work
        ("Isi tika mein kalpit deepak jalta hai.", OTHER_WORK, True),
        ("Usne kalpit deepak jalaya.", OTHER_WORK, False),  # "Usne" is not "us bhashya"
        ("Atma ke arth mein wah kalpit deepak kehte hain.", OTHER_WORK, True),
        ("Atma ke arth mein wah kalpit deepak kehte hain.", PASSAGE, False),
        ("Wah deepak jalata hai.", OTHER_WORK, True),
        ("Kalpit bhashya mein woh deepak jalate hain.", OTHER_WORK, False),  # names its work
        ("Wohi kalpit deepak jalta hai.", OTHER_WORK, False),  # "Wohi" is not "woh"
        # C4.2, 5 Dec (q3039 of the run on pipeline version 1): Roman "uske", as "उसके" is.
        ("Uske anusar kalpit deepak jalta hai.", OTHER_WORK, True),
        ("Uske anusar kalpit deepak jalta hai.", OTHER_MANTRA, False),  # the same work
        ("Uske anusar kalpit deepak jalta hai.", PASSAGE, False),
        ("Uska kalpit arth deepak hai.", OTHER_WORK, True),
        ("Uski kalpit vyakhya mein deepak jalta hai.", OTHER_WORK, True),
        ("Uskeliye kalpit deepak jalta hai.", OTHER_WORK, False),  # a longer invented word
    ],
)
def test_a_sentence_pointing_back_to_another_source_is_caught(
    text: str, passage: Passage, flagged: bool
) -> None:
    previous = from_passage("The invented work says the lamp burns.", PASSAGE)
    assert points_elsewhere(from_passage(text, passage), previous, BOOK) is flagged


def test_the_attribution_check_runs_only_with_a_previous_sentence() -> None:
    rules = SentenceRules(script="Deva", passages=BOOK, find=lambda text: References())
    sentence = from_passage("वे आगे कहते हैं कि दीपक जलता है।", OTHER_WORK)
    sentence = sentence.model_copy(update={"checks": SentenceChecks(id_ok=True, span_ok=True)})
    previous = from_passage("कल्पित भाष्य कहता है कि दीपक जलता है।", PASSAGE)
    assert rules.dropped_by(sentence) is None
    assert rules.dropped_by(sentence, previous) == "attribution"


# The mend of 10 Dec (`attribution` "mend"): "the same commentary" needs the same work only.


@pytest.mark.parametrize(
    ("text", "passage", "today", "mended"),
    [
        ("The same translation adds that the lamp burns.", OTHER_MANTRA, True, False),
        ("The same translation adds that the lamp burns.", OTHER_WORK, True, True),
        ("The same translation adds that the lamp burns.", PASSAGE, False, False),
        ("In the same commentary the lamp is a guide.", OTHER_MANTRA, True, False),
        ("The same commentator calls the lamp a guide.", OTHER_MANTRA, True, False),
        ("The same commentator calls the lamp a guide.", OTHER_WORK, True, True),
        # A place stays a place: the same mantra too.
        ("In the same context the lamp is a guide.", OTHER_MANTRA, True, True),
        ("The sameness of the lamp is a guide.", OTHER_MANTRA, False, False),
        ("There it says the lamp burns.", OTHER_MANTRA, True, True),
        ("He says the lamp burns.", OTHER_WORK, True, True),  # a person: as before
    ],
)
def test_the_mend_reads_the_same_commentary_as_a_work(
    text: str, passage: Passage, today: bool, mended: bool
) -> None:
    previous = from_passage("The invented work says the lamp burns.", PASSAGE)
    sentence = from_passage(text, passage)
    assert points_elsewhere(sentence, previous, BOOK) is today
    assert points_elsewhere(sentence, previous, BOOK, mend=True) is mended


def test_the_rules_read_the_same_commentary_as_a_work_only_with_the_mend() -> None:
    sentence = from_passage("The same translation adds that the lamp burns.", OTHER_MANTRA)
    sentence = sentence.model_copy(update={"checks": SentenceChecks(id_ok=True, span_ok=True)})
    previous = from_passage("The invented work says the lamp burns.", PASSAGE)
    today = SentenceRules(script="Latn", passages=BOOK, find=lambda text: References())
    mended = SentenceRules(script="Latn", passages=BOOK, find=lambda text: References(), mend=True)
    assert today.dropped_by(sentence, previous) == "attribution"
    assert mended.dropped_by(sentence, previous) is None


# The mend of 10 Dec: an uncited sentence that names a work borrows the next one's citations.
# Invented titles, with the author's name inside, as the works table holds them.
WORKS = {
    "w": WorkNames(work_id="w", title="Kalpveda Bhashyam Ramesh Kalpanik Hindi"),
    "w2": WorkNames(work_id="w2", title="Kalpveda Translation Dr Suresh Kalpanath English"),
    "w9": WorkNames(work_id="w9", title="Kalpveda Bhashya Ramesh Kalpanik Bengali"),  # not read
}


def uncited(text: str) -> Sentence:
    return Sentence(text=text)


def test_an_uncited_sentence_that_names_the_next_sentences_work_borrows_its_citations() -> None:
    following = cited()
    sentence = uncited("Ramesh Kalpanik's Hindi commentary explains the lamp.")
    mended = borrowed(sentence, following, BOOK, WORKS)
    assert mended is not None
    assert mended.text == sentence.text
    assert mended.citations == following.citations
    assert following.citations and not sentence.citations  # neither is changed
    # It then gets every check on its own: the borrowed span is the stored text.
    assert passes(checked(mended))


@pytest.mark.parametrize(
    "text",
    [
        "Kalpanik reads the lamp as a guide.",  # one word of the name is enough
        "According to the Bhashyam of Ramesh Kalpanik, the lamp is a guide.",
        "Ramesh kalpanik ke Hindi bhashya mein deepak jalta hai.",  # Roman Hindi
    ],
)
def test_a_word_of_the_name_that_only_this_work_holds_names_it(text: str) -> None:
    assert named_works(text, BOOK, WORKS) == {"w"}
    assert borrowed(uncited(text), cited(), BOOK, WORKS) is not None


@pytest.mark.parametrize(
    ("text", "following"),
    [
        # The sentence names another work, both, or none the code is sure of.
        ("Dr Suresh Kalpanath's translation explains the lamp.", cited()),
        ("Ramesh Kalpanik and Suresh Kalpanath both explain the lamp.", cited()),
        ("The documents only partly answer this.", cited()),
        ("The Hindi commentary explains the lamp.", cited()),  # generic words only
        ("The Kalpveda Bhashyam explains the lamp.", cited()),  # words every title shares
        ("Ram reads the lamp as a guide.", cited()),  # too short to be sure
        ("The lamp of kalpanik light burns.", cited()),  # a word, not a name: no capital
        ("रमेश कल्पनिक दीपक को मार्ग कहते हैं।", cited()),  # another script: no guess
        # The next sentence cites nothing, two works, or a passage the writer did not read.
        ("Ramesh Kalpanik explains the lamp.", uncited("It burns.")),
        (
            "Ramesh Kalpanik explains the lamp.",
            Sentence(
                text="Both say so.",
                citations=[*cited().citations, *from_passage("x", OTHER_WORK).citations],
            ),
        ),
        ("Ramesh Kalpanik explains the lamp.", cited(passage_id="p9")),
    ],
)
def test_nothing_is_borrowed_unless_the_code_is_sure_of_the_work(
    text: str, following: Sentence
) -> None:
    assert borrowed(uncited(text), following, BOOK, WORKS) is None


def test_a_sentence_that_cites_something_borrows_nothing() -> None:
    sentence = from_passage("Ramesh Kalpanik explains the lamp.", OTHER_WORK)
    assert borrowed(sentence, cited(), BOOK, WORKS) is None


def test_a_name_word_shared_with_a_work_not_read_still_names_the_work_read() -> None:
    # "w9" holds the same author's name but the writer did not read it.
    assert named_works("Ramesh Kalpanik explains the lamp.", BOOK, WORKS) == {"w"}


def test_a_name_word_two_works_read_share_names_neither() -> None:
    works = {**WORKS, "w2": WorkNames(work_id="w2", title="Kalpveda Tika Ramesh Kalpanik Urdu")}
    assert named_works("Ramesh Kalpanik explains the lamp.", BOOK, works) == set()
