"""4.1: a list question that names a Veda carries that Veda (D-54), and the Veda's name is never
read as a stored name. Invented names and questions only."""

from __future__ import annotations

import pytest

from vedic.library.lists import ListIndex, ListMatch, MantraNames
from vedic.search.lists import ListKind, parse_list_request, vedas_named, without_vedas


@pytest.mark.parametrize(
    ("question", "vedas"),
    [
        ("Which mantras of the Rigveda have Kalpa as their deity?", ("rig",)),
        ("Which mantras in the Rig Veda are addressed to Kalpa?", ("rig",)),
        ("Which mantras of RV have Kalpa as their deity?", ("rig",)),
        ("How many mantras of the Sama Veda have Kalpa as their deity?", ("sama",)),
        ("Which mantras of the Yajurveda are addressed to Kalpa?", ("yajur",)),
        ("Which mantras in the Atharva Veda have Kalpa as their seer?", ("atharva",)),
        ("ऋग्वेद के कौन से मंत्र कल्प देवता के हैं?", ("rig",)),
        ("सामवेद में कल्प देवता के कितने मंत्र हैं?", ("sama",)),
        ("Rigved ke kaun se mantra Kalpa devata ke hain?", ("rig",)),
        ("Samved ke kitne mantra Kalpa devata ke hain?", ("sama",)),
        # Two Vedas: both, in the order of the Vedas, whatever order they were typed in.
        ("Which mantras of the Samaveda and the Rigveda have Kalpa as deity?", ("rig", "sama")),
        # No Veda named: all four, as before.
        ("Which mantras have Kalpa as their deity?", ()),
        ("Which mantras of the Vedas have Kalpa as their deity?", ()),
        ("वेद के कौन से मंत्र कल्प देवता के हैं?", ()),
    ],
)
def test_a_list_question_carries_the_vedas_it_names(question: str, vedas: tuple[str, ...]) -> None:
    assert vedas_named(question) == vedas
    request = parse_list_request(question)
    assert request is not None
    assert request.vedas == vedas


@pytest.mark.parametrize(
    ("question", "vedas"),
    [
        # A short Latin form counts in a list question only as bare capitals.
        ("Which mantras of AV have Kalpa as their deity?", ("atharva",)),
        ("Which mantras of AVS have Kalpa as their deity?", ("atharva",)),
        ("Which mantras of SV and YV have Kalpa as their deity?", ("sama", "yajur")),
        ("Which mantras of VS have Kalpa as their deity?", ("yajur",)),
        # Dotted or small letters may mean something else, such as "s.v." for "under the
        # word": the list stays whole.
        ("Which mantras, s.v. Kalpa, have Kalpa as their deity?", ()),
        ("Which mantras of r.v. have Kalpa as their deity?", ()),
        ("Which mantras of R.V. have Kalpa as their deity?", ()),
        ("which mantras of rv have kalpa as their deity?", ()),
        # A Devanagari short form with its sign counts; ऋक् alone is also the word for a verse.
        ("ऋ० के कौन से मंत्र कल्प देवता के हैं?", ("rig",)),
        ("साम० के कौन से मंत्र कल्प देवता के हैं?", ("sama",)),
        ("कौन सी ऋक् कल्प देवता की है, कौन से मंत्र?", ()),
    ],
)
def test_a_short_form_counts_in_a_list_question_only_where_it_can_mean_nothing_else(
    question: str, vedas: tuple[str, ...]
) -> None:
    assert vedas_named(question) == vedas
    if not vedas:
        assert without_vedas(question) == question  # nothing is taken out of the text


def test_without_vedas_takes_out_only_the_veda_names_and_keeps_names_apart() -> None:
    question = "Which mantras of the Rig Veda have Kalpa as their deity?"
    rest = without_vedas(question)
    assert "Rig" not in rest and "Veda" not in rest
    assert rest.startswith("Which mantras of the ") and rest.endswith(" have Kalpa as their deity?")
    # The words on either side of a Veda name never join into one name.
    joined = without_vedas("Kalpa Rigveda Vayuna")
    assert joined.split(",")[0].strip() == "Kalpa" and joined.split(",")[-1].strip() == "Vayuna"
    assert without_vedas("Which mantras have Kalpa as their deity?") == (
        "Which mantras have Kalpa as their deity?"
    )


# The real index of session A's lists, with invented mantras. A seer and a deity whose names are
# the first word of a Veda's name: before 4.1, "the Atharva Veda" found the seer "Atharva" and
# "the Sama Veda" the deity "Sama", whatever name the question asked for.
INDEX = ListIndex(
    [
        MantraNames("rig/1/1/1", deity="Sama", seer="Atharva", metre=None, pada=""),
        MantraNames("rig/1/1/2", deity="Kalpa", seer="Sudhanva", metre=None, pada=""),
        MantraNames("sama/3", deity="Kalpa", seer="Sudhanva", metre=None, pada=""),
        MantraNames("atharva/1/1/1", deity="Vayuna", seer="Sudhanva", metre=None, pada=""),
    ]
)


def index_lookup(kind: ListKind, text: str, scope: str = "full") -> list[ListMatch]:
    return INDEX.find(kind, text)


@pytest.mark.parametrize(
    ("question", "kind", "name", "vedas"),
    [
        ("Which mantras of the Atharva Veda have Sudhanva as their seer?", "seer", "Sudhanva",
         ("atharva",)),
        ("Which mantras of the Sama Veda have Kalpa as their deity?", "deity", "Kalpa",
         ("sama",)),
        ("Which mantras of the Sama Veda and the Atharva Veda have Vayuna as their deity?",
         "deity", "Vayuna", ("sama", "atharva")),
    ],
)  # fmt: skip
def test_a_veda_name_is_never_read_as_a_stored_name(
    question: str, kind: str, name: str, vedas: tuple[str, ...]
) -> None:
    request = parse_list_request(question, lookup=index_lookup)
    assert request is not None
    assert (request.kind, request.name, request.vedas) == (kind, name, vedas)


def test_a_stored_name_that_is_a_veda_word_is_still_found_without_a_veda_name() -> None:
    request = parse_list_request("Which mantras have Atharva as their seer?", lookup=index_lookup)
    assert request is not None
    assert (request.kind, request.name, request.vedas) == ("seer", "Atharva", ())
