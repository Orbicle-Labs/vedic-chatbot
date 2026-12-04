"""D-70 on the Atharvaveda block (#283): a field is corrected only where the source's sukta cell
confirms it in its place. Invented names and cells only; never library text."""

from __future__ import annotations

from vedic.library.corrections import (
    READ_BY_A_PERSON,
    KnownWords,
    corrections,
    known_words,
    sukta_details,
)
from vedic.library.shifted import DetailCells

# The source's cell of one invented sukta: the seer, the deity, then numbers and their metres.
SUKTA = "सुकविः। वनपतिः। १, ३ वेणुका। २ निचृद्वेणुका। (४ सुधरः) ५-७ कलिका। तृचम्॥"
# The stored names of mantras outside the left-out ones, read as headed.
KNOWN = known_words(
    [
        DetailCells("rig/1/1/1", seer="सुकविः, कौशलः", deity="वनपतिः", metre="वेणुका"),
        DetailCells("rig/1/1/2", seer="धीरः", deity="सुधरः, मेघपतिः", metre="कलिका"),
    ]
)


def found(
    cells: DetailCells, source: str = SUKTA, known: KnownWords = KNOWN
) -> list[tuple[str, str, str]]:
    return [(c.field, c.value, c.given_column) for c in corrections(cells, source, "w|r1", known)]


def block(number: int, rishi: str | None, devata: str | None, chhanda: str | None) -> DetailCells:
    """A mantra of the block, its cells as headed: seer = Rishi, deity = Devata, metre = Chhanda."""
    return DetailCells(f"atharva/14/1/{number}", seer=rishi, deity=devata, metre=chhanda)


def test_the_source_cell_is_read_by_place() -> None:
    details = sukta_details(SUKTA)
    assert "sukav" in details.seer and "vanapat" in details.deity
    assert "venuk" in details.numbered(3) and "venuk" not in details.numbered(2)
    assert "kalik" in details.numbered(6)  # a range


def test_a_block_mantra_gets_each_field_from_the_cell_it_stands_in() -> None:
    # In the block the seer stands under Chhanda, the deity under Rishi, the metre under Devata.
    assert found(block(1, rishi="वनपतिः", devata="वेणुका", chhanda="सुकविः")) == [
        ("seer", "सुकविः", "Chhanda"),
        ("deity", "वनपतिः", "Rishi"),
        ("metre", "वेणुका", "Devata"),
    ]


def test_a_metre_must_be_named_for_the_mantra_s_own_number() -> None:
    assert ("metre", "वेणुका", "Devata") not in found(block(2, "वनपतिः", "वेणुका", "सुकविः"))
    # the same metre in another sandhi spelling is the same metre
    assert ("metre", "निचृत् वेणुका", "Devata") in found(block(2, "वनपतिः", "निचृत् वेणुका", None))


def test_a_deity_may_be_named_for_its_number() -> None:
    assert ("deity", "सुधरः", "Rishi") in found(block(4, "सुधरः", None, None))
    assert found(block(5, "सुधरः", None, None)) == []


def test_a_name_found_only_in_part_confirms_nothing() -> None:
    assert found(block(1, rishi=None, devata=None, chhanda="सुकविः कौशलः")) == []
    assert found(block(1, rishi="वनपतिः, धीरः", devata=None, chhanda=None)) == []  # one of two


def test_a_field_the_source_does_not_name_stays_out() -> None:
    assert found(block(1, rishi="धीरः", devata="धीरः", chhanda="धीरः")) == []
    assert found(block(1, rishi=None, devata=None, chhanda=None)) == []
    assert found(block(1, "वनपतिः", "वेणुका", "सुकविः"), source="") == []


def test_the_mantra_outside_the_block_reads_as_headed() -> None:
    cells = DetailCells("atharva/19/71/1", seer="सुकविः", deity="वनपतिः", metre="कलिका")
    assert found(cells) == [("seer", "सुकविः", "Rishi"), ("deity", "वनपतिः", "Devata")]


def test_every_correction_names_its_source_record() -> None:
    [first, *_] = corrections(block(1, "वनपतिः", "वेणुका", "सुकविः"), SUKTA, "w|r1", KNOWN)
    assert (first.mantra_id, first.source_record_id) == ("atharva/14/1/1", "w|r1")


def test_the_known_names_are_the_words_of_the_stored_names_read_as_headed() -> None:
    assert {"sukav", "kausal", "dhir"} <= KNOWN["seer"]
    assert "vanapat" in KNOWN["deity"] and "vanapat" not in KNOWN["seer"]
    assert KNOWN["metre"] == frozenset()


def test_a_name_beside_a_word_that_is_no_known_name_confirms_nothing() -> None:
    # The run may be a longer name; a person decides it (A3.2). The label word is no part of it.
    source = "सुकविः ऋषिः। वनपतिः तरुणः देवता। १ वेणुका॥"
    assert found(block(1, rishi="वनपतिः", devata="वेणुका", chhanda="सुकविः"), source) == [
        ("seer", "सुकविः", "Chhanda"),
        ("metre", "वेणुका", "Devata"),
    ]
    assert found(block(2, rishi="मेघपतिः", devata=None, chhanda=None), "सुकविः। १ मेघपतिः तरुणः॥") == []


def test_names_of_one_kind_written_without_commas_are_a_list() -> None:
    source = "सुकविः धीरः। वनपतिः सुधरः। १ वेणुका॥"
    assert found(block(1, rishi="सुधरः", devata=None, chhanda="धीरः"), source) == [
        ("seer", "धीरः", "Chhanda"),
        ("deity", "सुधरः", "Rishi"),
    ]
    # a seer's name is no deity: beside a deity it is an unknown word of that kind
    assert found(block(1, rishi="वनपतिः", devata=None, chhanda=None), "धीरः। वनपतिः धीरः॥") == []


def test_only_the_runs_of_the_field_s_own_place_count() -> None:
    # The seer named alone in its place, and elsewhere in the cell beside another word.
    source = "सुकविः। सुकविः तरुणः। १ वेणुका॥"
    assert found(block(1, rishi=None, devata=None, chhanda="सुकविः"), source) == [
        ("seer", "सुकविः", "Chhanda")
    ]


def test_a_name_across_a_comma_of_the_source_is_not_one_name() -> None:
    source = "सुकविः। सुधरः, मेघपतिः। १ वेणुका॥"
    assert found(block(1, rishi="सुधरः मेघपतिः", devata=None, chhanda=None), source) == []
    assert found(block(1, rishi="सुधरः, मेघपतिः", devata=None, chhanda=None), source) == [
        ("deity", "सुधरः, मेघपतिः", "Rishi")
    ]


def test_a_run_a_person_has_read_confirms_by_its_place_alone() -> None:
    # The lead on #283: in atharva/18/4, 1 to 80, the deity's run names the society's deities.
    source = "सुकविः। वनपतिः तरुणः देवता। १ वेणुका॥"
    read = DetailCells("atharva/18/4/1", seer="वनपतिः", deity=None, metre=None)
    assert found(read, source) == [("deity", "वनपतिः", "Rishi")]
    outside = DetailCells("atharva/18/4/81", seer="वनपतिः", deity=None, metre=None)
    assert found(outside, source) == []
    assert found(block(1, rishi="वनपतिः", devata=None, chhanda=None), source) == []
    assert {("atharva/18/4", "deity"): range(1, 81)} == READ_BY_A_PERSON
