"""The review cycle on the real database (D2.5): invented rows, removed afterwards.

    uv run pytest tests/integration/ops/test_approved_data.py -m data

Needs the local Postgres at migration 0008. No model call: the vector is handed in.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa

from vedic.core.database import get_engine
from vedic.ops import approved
from vedic.ops.audit import add_feedback, ask_log, feedback, write_ask

pytestmark = pytest.mark.data

SENTENCE = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [
        {"passage_id": "p-invented", "cited_text": "lamp", "start_block": 0, "end_block": 1}
    ],
}
REFERENCE = {"mantra_id": "rig/1/1/1", "work_id": "w-invented", "display": "Invented Veda 1.1.1"}
SHOWN = {
    "sentences": [{"sentence": SENTENCE, "works": ["w-invented"], "part": None}],
    "parts": [],
    "references": [REFERENCE],
    "related": [],
    "reference_numbers": {"p-invented": 1},
    "decision": "answered",
    "language": "en",
    "approved_answer_id": None,
}
# The old shape: a sentence with no citation and no reference number. It cannot be served whole,
# so the review refuses it (audit 2.1).
UNCITED = {
    **SHOWN,
    "sentences": [{"sentence": {**SENTENCE, "citations": []}, "works": [], "part": None}],
    "references": [],
    "reference_numbers": {},
}


@pytest.fixture
def made() -> Iterator[dict[str, Any]]:
    tag = uuid.uuid4().hex[:12]
    ids: dict[str, Any] = {"request": f"invented-{tag}", "answers": []}
    yield ids
    engine = get_engine()
    with engine.begin() as conn:
        rid = ids["request"]
        answers = [*ids["answers"], rid]
        conn.execute(
            sa.delete(approved.review_log).where(approved.review_log.c.item_id.in_(answers))
        )
        conn.execute(
            sa.delete(approved.approved_answers).where(
                approved.approved_answers.c.approved_answer_id.in_(ids["answers"])
            )
        )
        conn.execute(sa.delete(feedback).where(feedback.c.request_id == rid))
        conn.execute(sa.delete(ask_log).where(ask_log.c.request_id == rid))


async def test_a_reported_answer_is_approved_served_and_retired(made: dict[str, Any]) -> None:
    rid = made["request"]
    typed = f"When is the invented lamp lit? {rid}"
    record = {"question": typed, "language": "en", "decision": "answered"}
    write_ask(rid, "s-invented", [], record, shown=SHOWN)
    add_feedback(rid, "wrong", session_id="s-invented", note="An invented note.")

    items, _ = approved.list_items("reported", 50)
    [mine] = [i for i in items if i["id"] == rid]
    assert mine["reports"] == 1 and mine["has_answer"] is True

    new_id = approved.approve(rid, "Invented reviewer", "ok", embed_question=lambda q: [1.0, 0.0])
    made["answers"].append(new_id)
    detail = approved.get_item(rid)
    assert (detail["status"], detail["approved_answer_id"]) == ("approved", new_id)
    assert [h["action"] for h in detail["history"]] == ["approved"]
    assert detail["sentences"][0]["text"] == SENTENCE["text"]

    store = approved.DbApprovedStore(cache_s=0)
    from vedic.answer.approved import exact_key  # session C's

    served = await store.exact(exact_key(typed), "en")
    assert served is not None and served.approved_answer_id == new_id
    assert await store.exact(exact_key(typed), "hi") is None  # another language: no match
    near = await store.nearest([0.9, 0.1], 50)
    assert new_id in [a.approved_answer_id for a, _ in near]

    with pytest.raises(approved.ReviewError):  # its reports are handled: nothing to approve
        approved.approve(rid, "Invented reviewer")
    approved.retire(new_id, "Invented reviewer", "An invented reason.")
    assert await store.exact(exact_key(typed), "en") is None
    assert approved.get_item(new_id)["status"] == "retired"


def test_an_answer_that_cannot_be_served_whole_is_not_approved(made: dict[str, Any]) -> None:
    rid = made["request"]
    record = {"question": f"An invented question {rid}", "language": "en", "decision": "answered"}
    write_ask(rid, "s-invented", [], record, shown=UNCITED)
    add_feedback(rid, "wrong", session_id="s-invented", note="An invented note.")
    embedded: list[str] = []
    with pytest.raises(approved.ReviewError) as refused:
        approved.approve(rid, "Invented reviewer", embed_question=embedded.append)
    assert refused.value.key == "unservable" and embedded == []
    assert approved.get_item(rid)["status"] == "reported"  # its report is still open


@pytest.fixture
def theme() -> Iterator[str]:
    """A theme draft's source request ID; its rows and audit row are removed afterwards."""
    source = f"gen-themes-invented-{uuid.uuid4().hex[:12]}"
    yield source
    engine = get_engine()
    t = approved.approved_answers
    with engine.begin() as conn:
        ids = [
            r.approved_answer_id
            for r in conn.execute(
                sa.select(t.c.approved_answer_id).where(t.c.source_request_id == source)
            )
        ]
        conn.execute(sa.delete(approved.review_log).where(approved.review_log.c.item_id.in_(ids)))
        conn.execute(sa.delete(t).where(t.c.source_request_id == source))
        conn.execute(sa.delete(ask_log).where(ask_log.c.request_id == source))


async def test_a_theme_draft_is_stored_once_and_gets_its_vector_when_approved(theme: str) -> None:
    typed = f"When is the invented lamp lit? {theme}"
    assert approved.draft_for(theme) is None and approved.asked_before(theme) is None
    write_ask(
        theme, "s-invented", [], {"question": typed, "language": "en", "decision": "answered"}
    )
    assert approved.asked_before(theme) == "answered"

    first = approved.add_draft(typed, "en", SHOWN, typed=typed, source_request_id=theme)
    again = approved.add_draft(typed, "en", SHOWN, typed=typed, source_request_id=theme)
    assert again == first and approved.draft_for(theme) == first  # rule 10: one row

    embedded: list[str] = []

    def embed(question: str) -> list[float]:
        embedded.append(question)
        return [0.0, 1.0]

    assert approved.approve(first, "Invented reviewer", embed_question=embed) == first
    assert embedded == [typed]  # the draft had no vector: it got one at approval
    store = approved.DbApprovedStore(cache_s=0)
    near = await store.nearest([0.0, 1.0], 50)
    assert first in [a.approved_answer_id for a, _ in near]  # served on the usual match

    approved.retire(first, "Invented reviewer", "An invented reason.")
    # turned down stays down: a later run with the same key finds it and stores nothing
    assert approved.add_draft(typed, "en", SHOWN, typed=typed, source_request_id=theme) == first


def test_drafts_are_copied_by_a_file_once_and_only_onto_the_same_library(
    theme: str, tmp_path: Any
) -> None:
    from vedic.ops import drafts

    typed = f"An invented theme question {theme}"
    made = approved.add_draft(typed, "en", SHOWN, typed=typed, source_request_id=theme)
    path = tmp_path / "drafts.jsonl"
    assert drafts.export_drafts(path, prefix=theme, library="invented library") == 1

    # the same database already holds it: nothing is added
    assert drafts.import_drafts(path, library="invented library").present == (theme,)
    t = approved.approved_answers
    with get_engine().begin() as conn:  # as on a server that does not hold it yet
        conn.execute(sa.delete(t).where(t.c.approved_answer_id == made))
    done = drafts.import_drafts(path, library="invented library")
    assert done.added == (theme,) and done.unservable == ()
    copy = approved.get_item(str(approved.draft_for(theme)))
    assert copy["status"] == "draft" and copy["sentences"][0]["text"] == SENTENCE["text"]
    with pytest.raises(drafts.DraftFileError):
        drafts.import_drafts(path, library="another invented library")
