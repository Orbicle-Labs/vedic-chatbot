"""Lists by code (D-54): the rules of `vedic.library.lists`, on invented names and pada texts."""

from __future__ import annotations

import pytest

from vedic.library.lists import (
    ListIndex,
    MantraNames,
    clean_name,
    exact_form,
    metre_families,
    metre_fold,
    name_key,
    pada_forms,
    question_tokens,
    split_names,
    word_key,
)


def mantra(
    mantra_id: str,
    deity: str | None = None,
    seer: str | None = None,
    metre: str | None = None,
    pada: str = "",
) -> MantraNames:
    return MantraNames(mantra_id=mantra_id, deity=deity, seer=seer, metre=metre, pada=pada)


def found(index: ListIndex, kind: str, text: str) -> tuple[str, str, list[str]] | None:
    """The first row: the name found and its mantras. None when the list is empty."""
    rows = index.find(kind, text)  # type: ignore[arg-type]
    if not rows:
        return None
    assert all(row.typed == rows[0].typed for row in rows)
    assert rows[0].typed in text  # always a slice of the question
    return rows[0].name, rows[0].typed, rows[0].mantra_ids


def test_a_cell_names_split_at_commas_and_semicolons() -> None:
    assert split_names("कलशः, वनी; सुरथौ") == ["कलशः", "वनी", "सुरथौ"]
    assert split_names("कलशः,कलशः") == ["कलशः"]
    assert split_names(None) == [] and split_names("") == []


def test_a_name_is_cleaned_for_showing() -> None:
    assert clean_name("कलश:") == "कलशः"  # a typed colon is the visarga
    assert clean_name("कलशः 1") == "कलशः"  # a number left in the cell
    assert clean_name("कलशो देवता ॥") == "कलशो"
    assert clean_name("कलशिर्देवता") == "कलशि"  # "... the deity", joined
    assert clean_name("देवता") == "देवता"  # the word alone stays


def test_roman_iast_and_devanagari_give_one_key() -> None:
    key = name_key("कलशः")
    assert key == name_key("Kalasha") == name_key("Kalash") == name_key("kalaśaḥ")
    assert key == name_key("कलश") == name_key("KALASHA")
    assert name_key("कंदर") == name_key("कन्दरः") == name_key("Kandara")  # Hindi anusvara
    assert name_key("वनपतिः सुधरः") == name_key("Vanapati-Sudhara") == name_key("vanapati sudhara")


def test_a_visarga_typed_as_h_inside_a_roman_word_finds_its_name() -> None:
    # #306: the Devanagari key drops a visarga anywhere, the Roman key only an h at a word end.
    index = ListIndex([mantra("rig/1/1/1", deity="कल्पःनामः"), mantra("rig/1/1/2", deity="वह्निः")])
    assert name_key("Kalpahnamah") != name_key("कल्पःनामः")
    assert name_key("Kalpahnamah", inner_visarga=True) == name_key("कल्पःनामः")
    for typed in ("Kalpahnamah", "Kalpanamah"):
        assert found(index, "deity", f"mantras of {typed}") == ("कल्पःनामः", typed, ["rig/1/1/1"])
    # An h of the name's own is found as it is, tried first.
    assert found(index, "deity", "mantras of Vahni") == ("वह्निः", "Vahni", ["rig/1/1/2"])
    assert name_key("वह्निः", inner_visarga=True) == name_key("वह्निः")  # Devanagari: no change


def test_a_name_with_an_h_of_its_own_is_never_joined_to_one_without() -> None:
    index = ListIndex([mantra("rig/1/1/1", deity="वह्निः"), mantra("rig/1/1/2", deity="वनिः")])
    assert found(index, "deity", "mantras of Vahni") == ("वह्निः", "Vahni", ["rig/1/1/1"])
    assert found(index, "deity", "mantras of Vani") == ("वनिः", "Vani", ["rig/1/1/2"])


def test_a_plural_s_goes_only_when_asked() -> None:
    assert name_key("Surathas") != name_key("सुरथौ")
    assert name_key("Surathas", plural=True) == name_key("सुरथौ") == name_key("Suratha")


def test_the_exact_form_takes_the_class_nasal_for_an_anusvara() -> None:
    assert exact_form("कंदर") == exact_form("कन्दरः") == "कन्दर"
    assert exact_form("भूः") == "भू"


def test_question_tokens_keep_their_place() -> None:
    text = "mantras of Vanapati-Sudhara, कलश: देवता?"
    tokens = question_tokens(text)
    assert [t.text for t in tokens] == ["mantras", "of", "Vanapati", "Sudhara", "कलशः", "देवता"]
    assert all(text[t.start : t.end].replace(":", "ः") == t.text for t in tokens)


NAMES = ListIndex(
    [
        mantra("rig/1/1/1", deity="कलशः", seer="सुकविः कौशलः", metre="वेणुका"),
        mantra("rig/1/1/2", deity="कलशो, सुरथौ", seer="सुकविः", metre="निचृद्वेणुका"),
        mantra("rig/1/1/3", deity="वनपतिः सुधरः", seer="धीरः", metre="वेणुका"),
        mantra("sama/5", deity="सुधरः; भूः", seer="धीरः कौशलः"),
        mantra("yajur/2/1", deity="सभा", seer="ऋभुः"),
        mantra("atharva/1/1/0/1", deity="कलशः, वनी"),
    ]
)


def test_a_deity_is_found_in_roman_iast_or_devanagari() -> None:
    ids = ["rig/1/1/1", "atharva/1/1/0/1"]
    assert found(NAMES, "deity", "Which mantras are addressed to Kalasha?") == (
        "कलशः",
        "Kalasha",
        ids,
    )
    assert found(NAMES, "deity", "kalaśaḥ") == ("कलशः", "kalaśaḥ", ids)
    assert found(NAMES, "deity", "कलश देवता के मंत्र") == ("कलशः", "कलश", ids)
    assert found(NAMES, "deity", "Kalash ke mantra") == ("कलशः", "Kalash", ids)


def rows_of(index: ListIndex, kind: str, text: str) -> list[tuple[str, list[str]]]:
    return [(row.name, row.mantra_ids) for row in index.find(kind, text)]  # type: ignore[arg-type]


def test_each_stored_form_of_a_deity_is_its_own_row_and_the_named_form_comes_first() -> None:
    # #265 (D-71 point 11): the loose key finds the name; the forms are never merged.
    kalasha = ("कलशः", ["rig/1/1/1", "atharva/1/1/0/1"])
    kalasho = ("कलशो", ["rig/1/1/2"])
    assert rows_of(NAMES, "deity", "कलशो") == [kalasho, kalasha]  # typed exactly
    assert rows_of(NAMES, "deity", "Kalasha") == [kalasha, kalasho]  # loose: the commonest
    assert rows_of(NAMES, "deity", "कलश") == [kalasha, kalasho]  # no visarga: the same form


def test_a_visarga_or_an_anusvara_written_otherwise_is_the_same_form() -> None:
    index = ListIndex(
        [
            mantra("rig/1/1/1", deity="कंदरः"),
            mantra("rig/1/1/2", deity="कन्दर"),
            mantra("rig/1/1/3", deity="कन्दर:"),
        ]
    )
    [(name, ids)] = rows_of(index, "deity", "Kandara")
    assert ids == ["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"]
    assert name in {"कंदरः", "कन्दर", "कन्दरः"}


def test_a_plural_finds_the_name() -> None:
    assert found(NAMES, "deity", "mantras to the Surathas") == ("सुरथौ", "Surathas", ["rig/1/1/2"])


def test_a_two_word_name_is_found_across_a_hyphen_or_a_space_and_the_longest_wins() -> None:
    assert found(NAMES, "deity", "mantras of Vanapati-Sudhara") == (
        "वनपतिः सुधरः",
        "Vanapati-Sudhara",
        ["rig/1/1/3"],
    )
    assert found(NAMES, "deity", "mantras of Sudhara") == ("सुधरः", "Sudhara", ["sama/5"])
    assert found(NAMES, "deity", "Vanapati, Sudhara") == ("सुधरः", "Sudhara", ["sama/5"])


def test_a_question_word_is_never_a_name() -> None:
    assert found(NAMES, "deity", "सभी मंत्रों की सूची") is None  # सभी is not सभा
    assert found(NAMES, "deity", "सभा देवता के मंत्र") == ("सभा", "सभा", ["yajur/2/1"])


def test_a_short_name_matches_only_its_exact_form() -> None:
    assert found(NAMES, "deity", "भू देवता के मंत्र") == ("भूः", "भू", ["sama/5"])
    assert found(NAMES, "deity", "bhu") is None
    assert found(NAMES, "deity", "भी") is None


def test_an_exact_devanagari_name_beats_a_longer_loose_one() -> None:
    [match] = NAMES.find("deity", "वनी या Kalasha")
    assert match.name == "वनी"


def test_a_seer_is_found_by_his_own_name_and_a_full_name_is_a_row_of_its_own() -> None:
    # #265: a full name found by its first word is never counted under the seer's own name.
    assert rows_of(NAMES, "seer", "mantras seen by Sukavi") == [
        ("सुकविः", ["rig/1/1/2"]),
        ("सुकविः कौशलः", ["rig/1/1/1"]),
    ]
    assert found(NAMES, "seer", "Sukavi Kaushala") == (
        "सुकविः कौशलः",
        "Sukavi Kaushala",
        ["rig/1/1/1"],
    )
    assert rows_of(NAMES, "seer", "Dhira") == [("धीरः", ["rig/1/1/3"]), ("धीरः कौशलः", ["sama/5"])]
    assert found(NAMES, "seer", "Kaushala") is None  # the family name alone is no seer


def test_the_seer_s_own_name_comes_first_even_when_a_full_name_has_more_mantras() -> None:
    index = ListIndex(
        [
            mantra("rig/1/1/1", seer="मधुकः वैरः"),
            mantra("rig/1/1/2", seer="मधुकः वैरः"),
            mantra("rig/1/1/3", seer="मधुकः"),
        ]
    )
    assert rows_of(index, "seer", "Madhuka") == [
        ("मधुकः", ["rig/1/1/3"]),
        ("मधुकः वैरः", ["rig/1/1/1", "rig/1/1/2"]),
    ]


def test_a_seer_known_only_by_full_names_gives_each_full_name_as_a_row() -> None:
    index = ListIndex(
        [
            mantra("rig/1/1/1", seer="मधुकः वैरः"),
            mantra("rig/1/1/2", seer="मधुकः वैरः"),
            mantra("rig/1/1/3", seer="मधुकः सौरः"),
        ]
    )
    assert rows_of(index, "seer", "Madhuka") == [
        ("मधुकः वैरः", ["rig/1/1/1", "rig/1/1/2"]),
        ("मधुकः सौरः", ["rig/1/1/3"]),
    ]
    assert {row.typed for row in index.find("seer", "Madhuka")} == {"Madhuka"}


def test_a_named_metre_variant_gives_only_itself() -> None:
    assert found(NAMES, "metre", "Venuka") == ("वेणुका", "Venuka", ["rig/1/1/1", "rig/1/1/3"])
    rows = NAMES.find("metre", "निचृद्वेणुका")
    assert [(row.name, row.mantra_ids) for row in rows] == [("निचृद्वेणुका", ["rig/1/1/2"])]


METRES = ListIndex(
    [
        mantra("rig/1/1/1", metre="वेणुका"),
        mantra("rig/1/1/2", metre="कलिका"),
        mantra("rig/1/1/3", metre="निचृद्वेणुका"),
        mantra("rig/1/1/4", metre="निचृद्वेणुका"),
        mantra("rig/1/1/5", metre="विराड्वेणुका"),
        mantra("rig/1/1/6", metre="वेणुका कलिका"),
        mantra("rig/1/1/7", metre="विराट् वेणुका, कलिका"),
    ]
)


def test_a_main_metre_gives_its_family_one_row_per_stored_name() -> None:
    rows = METRES.find("metre", "How many mantras are in the Venuka metre?")
    assert [(row.name, row.mantra_ids) for row in rows] == [
        ("वेणुका", ["rig/1/1/1"]),  # the main metre first
        ("निचृद्वेणुका", ["rig/1/1/3", "rig/1/1/4"]),  # then the most mantras, then by name
        # one name in two sandhi spellings is one row (#118); the tie shows the first by name
        ("विराट् वेणुका", ["rig/1/1/5", "rig/1/1/7"]),
        ("वेणुका कलिका", ["rig/1/1/6"]),
    ]
    assert {row.typed for row in rows} == {"Venuka"}


def test_a_variant_that_holds_two_main_metres_is_in_both_families() -> None:
    kalika = [row.name for row in METRES.find("metre", "Kalika")]
    assert kalika == ["कलिका", "वेणुका कलिका"]
    assert "वेणुका कलिका" in [row.name for row in METRES.find("metre", "Venuka")]


def test_metre_families_by_key() -> None:
    assert metre_families(["ven", "kalik", "nicrdven", "venkalik"]) == {
        "kalik": ["venkalik"],
        "ven": ["nicrdven", "venkalik"],
    }


def test_a_main_metre_joined_by_sandhi_to_the_word_before_is_still_in_its_family() -> None:
    # D on #78: a + u gives o, an a after o is elided, t + ś gives cch. Invented names.
    index = ListIndex(
        [
            mantra("rig/1/1/1", metre="उलिका"),
            mantra("rig/1/1/2", metre="चतुष्पदोलिका"),
            mantra("rig/1/1/3", metre="अवेणिका"),
            mantra("rig/1/1/4", metre="पुरोऽवेणिका"),
            mantra("rig/1/1/5", metre="शकिका"),
            mantra("rig/1/1/6", metre="निचृच्छकिका"),
        ]
    )
    families = {
        main: [row.name for row in index.find("metre", main)[1:]]
        for main in ("उलिका", "अवेणिका", "शकिका")
    }
    assert families == {
        "उलिका": ["चतुष्पदोलिका"],
        "अवेणिका": ["पुरोऽवेणिका"],
        "शकिका": ["निचृच्छकिका"],
    }
    # a joined variant is no main metre of its own, and named alone it gives only itself
    assert [row.name for row in index.find("metre", "चतुष्पदोलिका")] == ["चतुष्पदोलिका"]
    assert metre_families(["ulik", "catuspadolik"]) == {"ulik": ["catuspadolik"]}


def test_the_cells_of_a_left_out_mantra_are_not_read_but_its_pada_is() -> None:
    index = ListIndex(
        [
            mantra("rig/1/1/1", deity="कलशः", seer="धीरः", metre="वेणुका", pada="कलम् ॥"),
            mantra("atharva/15/1/1", deity="वेणुका", seer="कलशः", metre="धीरः", pada="कलम् ॥"),
        ],
        left_out=frozenset({"atharva/15/1/1"}),
    )
    assert found(index, "deity", "Kalasha") == ("कलशः", "Kalasha", ["rig/1/1/1"])
    assert found(index, "deity", "Venuka") is None
    assert found(index, "seer", "Kalasha") is None
    assert found(index, "metre", "Dhira") is None
    assert found(index, "word", "कलम्") == ("कलम्", "कलम्", ["rig/1/1/1", "atharva/15/1/1"])


def test_each_kind_has_its_own_names() -> None:
    assert found(NAMES, "seer", "Kalasha") is None
    assert found(NAMES, "metre", "Kalasha") is None


def test_nothing_named_gives_no_row() -> None:
    assert NAMES.find("deity", "Which mantras talk about rain?") == []
    assert found(NAMES, "deity", "Which mantras talk about rain?") is None
    assert found(NAMES, "deity", "") is None


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="kind must be one of"):
        NAMES.find("river", "Kalasha")  # type: ignore[arg-type]


def test_pada_forms_are_split_at_dandas_numbers_and_full_stops() -> None:
    pada = "कलम् । वनऽधरः । पुन: । उभे इति ॥ १.२॥ अपि.वृषा"
    assert pada_forms(pada) == ["कलम्", "वनऽधरः", "पुनः", "उभे", "अपि", "वृषा"]


def test_a_word_key_drops_accents_the_avagraha_and_font_glyphs() -> None:
    assert word_key("व॒नऽध॑रः") == word_key("वनधरः") == "वनधरः"
    assert word_key("वनधरः") == "वनधरः"
    assert word_key("वनधर") != word_key("वनधरः")  # the visarga is part of the form


WORDS = ListIndex(
    [
        mantra("rig/1/1/1", pada="कलम् । वनऽधरः । पुन: ॥"),
        mantra("rig/1/1/2", pada="वनऽधरः । उभे इति ॥"),
        mantra("sama/7", pada="वनधरः । वन । धरः ॥"),
    ]
)


def test_a_word_is_found_by_its_pada_form_with_or_without_the_avagraha() -> None:
    ids = ["rig/1/1/1", "rig/1/1/2", "sama/7"]
    assert found(WORDS, "word", "where does the word वनधरः occur") == ("वनऽधरः", "वनधरः", ids)
    assert found(WORDS, "word", "वनऽधरः शब्द किन मंत्रों में है") == ("वनऽधरः", "वनऽधरः", ids)
    assert found(WORDS, "word", "पुनः") == ("पुनः", "पुनः", ["rig/1/1/1"])
    assert found(WORDS, "word", "उभे") == ("उभे", "उभे", ["rig/1/1/2"])


def test_a_word_must_be_exact_and_the_longest_wins() -> None:
    assert found(WORDS, "word", "वनध") is None
    assert found(WORDS, "word", "vanadharah") is None  # Devanagari only
    assert found(WORDS, "word", "वन or वनधरः") == (
        "वनऽधरः",
        "वनधरः",
        ["rig/1/1/1", "rig/1/1/2", "sama/7"],
    )


def test_the_index_counts_its_keys() -> None:
    assert WORDS.counts()["mantras"] == 3
    assert NAMES.counts()["deity"] >= 6


def test_a_word_without_its_visarga_finds_the_form_with_it_and_the_reverse() -> None:
    # exact-v0 (#78): some lists drop the visarga that the export writes as a colon.
    ids = ["rig/1/1/1", "rig/1/1/2", "sama/7"]
    assert found(WORDS, "word", "'वनधर' शब्द किन मंत्रों में आता है?") == ("वनऽधरः", "वनधर", ids)
    assert found(WORDS, "word", "कलम्ः") == ("कलम्", "कलम्ः", ["rig/1/1/1"])


def test_a_stored_form_beats_the_same_form_with_a_visarga_added() -> None:
    index = ListIndex([mantra("rig/1/1/1", pada="धाना ॥"), mantra("rig/1/1/2", pada="धानाः ॥")])
    assert found(index, "word", "धाना") == ("धाना", "धाना", ["rig/1/1/1"])
    assert found(index, "word", "धानाः") == ("धानाः", "धानाः", ["rig/1/1/2"])


def test_a_question_word_that_is_also_a_pada_form_ranks_last() -> None:
    index = ListIndex([mantra("rig/1/1/1", pada="में । कलम् ॥"), mantra("rig/1/1/2", pada="में ॥")])
    assert found(index, "word", "कलम् किन मंत्रों में है") == ("कलम्", "कलम्", ["rig/1/1/1"])
    assert found(index, "word", "में") == ("में", "में", ["rig/1/1/1", "rig/1/1/2"])


def test_a_visarga_typed_as_h_and_a_joined_word_deity_still_find_the_name() -> None:
    # exact-v0 (#78): IAST without its diacritics, as session D's items ask.
    assert name_key("Vanapatih sudharah") == name_key("वनपतिः सुधरः")
    assert name_key("Kalasirdevata") == name_key("कलशिर्देवता") == name_key("कलशिः")
    assert name_key("devata") == name_key("देवता")  # the word alone stays
    assert found(NAMES, "deity", "Which mantras have Vanapatih sudharah as their deity?") == (
        "वनपतिः सुधरः",
        "Vanapatih sudharah",
        ["rig/1/1/3"],
    )


def test_a_metre_name_written_apart_or_joined_by_sandhi_is_one_name() -> None:
    # #118: a qualifier's final t becomes d before a voiced letter when the words are joined.
    assert metre_fold(name_key("निचृत् वेणुका")) == metre_fold(name_key("निचृद्वेणुका"))
    assert metre_fold(name_key("विराट् कलिका")) == metre_fold(name_key("विराड्कलिका"))
    assert metre_fold(name_key("भुरिक् अलिका")) == metre_fold(name_key("भुरिगलिका"))
    index = ListIndex(
        [
            mantra("rig/1/1/1", metre="निचृद्वेणुका"),
            mantra("rig/1/1/2", metre="निचृद्वेणुका"),
            mantra("rig/1/1/3", metre="निचृत् वेणुका"),
        ]
    )
    [row] = index.find("metre", "nichrit venuka")
    assert row.name == "निचृद्वेणुका"  # the spelling most mantras carry
    assert row.mantra_ids == ["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"]
