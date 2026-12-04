"""4.5 on the real library: the D-66 quarantine in what AI writes from it. Every one of the 776
left-out mantras, by ID, is sent to the card and set writers without its deity, seer and metre,
under a key of its own; every other mantra keeps its message and its key; the 776 are still
reached by reference; and search uses none of the cards stored before with their cells. Reads
the local database and the derived files under ../vedic-local, and writes nothing.

    uv run pytest -m data tests/integration/library/test_quarantine_data.py -s

IDs and counts only: no library text is written here.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.core.ids import content_hash, parse_mantra_id
from vedic.db import lib_tables as lib
from vedic.knowledge import cards, cards_run, sets, sets_run
from vedic.knowledge.cards import MantraForCard
from vedic.knowledge.for_search import cards_for_search, searched_passages
from vedic.library.shifted import DetailCells, is_left_out, shifted_mantras

pytestmark = pytest.mark.data

LEFT_OUT = 776  # D-66 (#224)
CELL_LINES = ("Devata:", "Rishi:", "Chhanda:")


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    engine = get_engine()
    try:
        with engine.connect() as conn:
            if not inspect(conn).has_table("mantras", schema="lib"):
                pytest.skip("migration 0002 is not applied to this database")
            if not conn.execute(select(func.count()).select_from(lib.mantras)).scalar_one():
                pytest.skip("nothing ingested yet")
    except OperationalError:
        pytest.skip("no database")
    yield engine


@pytest.fixture(scope="module")
def mantras(engine: Engine) -> list[MantraForCard]:
    """Every mantra with its stored cells, as the card writer reads them, without passages."""
    m = lib.mantras
    with engine.connect() as conn:
        rows = conn.execute(
            select(m.c.mantra_id, m.c.text, m.c.pada, m.c.deity, m.c.seer, m.c.metre)
        ).all()
    return [
        MantraForCard(r.mantra_id, r.text, r.pada, r.deity or "", r.seer or "", r.metre or "")
        for r in rows
    ]


def old_card_key(mantra: MantraForCard) -> str:
    passages = "|".join(p.passage_id for p in mantra.passages)
    return content_hash(mantra.mantra_id, passages, "sha", "model", "topics")


def test_the_left_out_mantras_by_id_are_the_776_of_d66(mantras: list[MantraForCard]) -> None:
    by_id = {m.mantra_id for m in mantras if is_left_out(m.mantra_id)}
    by_rule = set(
        shifted_mantras([DetailCells(m.mantra_id, m.seer, m.deity, m.metre) for m in mantras])
    )
    assert len(by_id) == LEFT_OUT
    assert by_id == by_rule


def test_every_left_out_mantra_is_written_without_its_cells_and_under_a_new_key(
    mantras: list[MantraForCard],
) -> None:
    left = [m for m in mantras if is_left_out(m.mantra_id)]
    stored = sum(bool(m.deity or m.seer or m.metre) for m in left)
    print(f"\nleft out {len(left)}, with a stored cell kept as it is: {stored}")
    assert stored > 0  # the raw cells stay stored and are read as they are
    for mantra in left:
        message = cards.user_message(mantra)
        assert not any(line in message for line in CELL_LINES), mantra.mantra_id
        assert cards.item_key(mantra, "sha", "model", "topics") != old_card_key(mantra)


def test_every_other_mantra_keeps_its_message_and_its_key(mantras: list[MantraForCard]) -> None:
    others = [m for m in mantras if not is_left_out(m.mantra_id)]
    assert len(others) == len(mantras) - LEFT_OUT
    for mantra in others:
        assert cards.item_key(mantra, "sha", "model", "topics") == old_card_key(mantra)
        if mantra.deity:
            assert "Devata:" in cards.user_message(mantra), mantra.mantra_id


def test_every_passage_of_a_left_out_mantra_is_sent_without_the_cells(engine: Engine) -> None:
    passage_to_mantra = searched_passages("full")
    left = [p for p, m in passage_to_mantra.items() if is_left_out(m)]
    control = sorted(p for p, m in passage_to_mantra.items() if not is_left_out(m))[:2000]
    with engine.connect() as conn:
        left_passages = sets_run.load_passages(conn, left)
        control_passages = sets_run.load_passages(conn, control)
    print(f"\nsearched passages of the left-out mantras: {len(left_passages)}")
    assert len(left_passages) == len(left)
    for passage in left_passages:
        assert not any(line in sets.user_message(passage) for line in CELL_LINES)
        old = content_hash(passage.text, passage.passage_id, "sha", "model")
        assert sets.item_key(passage, "sha", "model") != old
    for passage in control_passages:
        old = content_hash(passage.text, passage.passage_id, "sha", "model")
        assert sets.item_key(passage, "sha", "model") == old


def test_the_left_out_mantras_are_still_reached_by_reference(
    mantras: list[MantraForCard],
) -> None:
    from vedic.evals.exact import typed_numbers
    from vedic.search.build import exact_index

    index = exact_index("full")
    missed = []
    for mantra in (m for m in mantras if is_left_out(m.mantra_id)):
        numbers = ".".join(str(n) for n in typed_numbers(mantra.mantra_id))
        assert parse_mantra_id(mantra.mantra_id)[0] == "atharva"
        found = [h.mantra_id for h in index.lookup([f"Atharvaveda {numbers}"])]
        if mantra.mantra_id not in found:
            missed.append(mantra.mantra_id)
    assert missed == []


def test_search_uses_no_card_stored_with_a_left_out_mantras_cells() -> None:
    # A left-out mantra's card is kept only when it was written without the cells (4.5): its
    # stored row says `details_left_out`. Cards stored before 4.5 lack the flag (#303).
    path = cards_run.store_dir() / "cards.jsonl"
    if not path.is_file():
        pytest.skip("no cards stored on this laptop")
    flagged: dict[str, bool] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                flagged[row["card_id"]] = row.get("details_left_out") is True
    unflagged = {card_id for card_id, flag in flagged.items() if not flag}
    kept = list(cards_for_search("full"))
    left_kept = [c for c in kept if is_left_out(c.mantra_id)]
    with_cells = [c.mantra_id for c in left_kept if c.card_id in unflagged]
    print(
        f"\ncards kept for search: {len(kept)}, of left-out mantras: {len(left_kept)},"
        f" stored with the cells: {len(with_cells)}"
    )
    assert with_cells == []
