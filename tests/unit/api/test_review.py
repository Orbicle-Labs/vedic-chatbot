"""The review API and the numbers (D2.5, X4.1), on #101's shapes. A fake store, invented tokens."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.api import review
from vedic.api.app import app
from vedic.guard.admin import FAILURES_PER_WINDOW, FailedAttempts
from vedic.ops import approved
from vedic.ops.approved import ReviewError

TOKEN = "invented-admin-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ITEM = {"id": "a1", "kind": "draft", "status": "draft", "question": "An invented question?"}

# An invented draft in the shown shape (audit 2.1), whole: one cited, numbered sentence.
CITED = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [{"passage_id": "p1", "cited_text": "lamp", "start_block": 0, "end_block": 1}],
}
WHOLE: dict[str, Any] = {
    "sentences": [{"sentence": CITED, "works": ["w1"], "part": None}],
    "parts": [],
    "references": [{"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented Veda 1.1.1"}],
    "related": [],
    "reference_numbers": {"p1": 1},
    "decision": "answered",
    "language": "en",
}


def draft(answer: dict[str, Any], decision: str | None = "answered") -> dict[str, Any]:
    return {
        "approved_answer_id": "d1",
        "question": "When is the invented lamp lit?",
        "language": "en",
        "decision": decision,
        "status": "draft",
        "answer": answer,
    }


# A draft whose one sentence cites nothing: it cannot be served whole.
UNCITED_DRAFT = draft(
    {**WHOLE, "sentences": [{"sentence": {"text": "No source.", "citations": []}}]}
)


class FakeStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.fail: Exception | None = None

    def _note(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))
        if self.fail is not None:
            raise self.fail

    def list_items(self, kind: str, limit: int, cursor: str | None) -> Any:
        self._note("list", kind, limit, cursor)
        return [ITEM], "50"

    def get_item(self, item_id: str) -> dict[str, Any]:
        self._note("get", item_id)
        if item_id == "missing":
            raise ReviewError("not_found")
        return {**ITEM, "id": item_id}

    def approve(self, item_id: str, who: str, note: str | None, **_: Any) -> str:
        self._note("approve", item_id, who, note)
        if item_id == "done":
            raise ReviewError("wrong_status", "answer is approved")
        if item_id == "uncited":  # refused as the store refuses it (vedic.ops.approved.approve)
            _, why = approved.servable(UNCITED_DRAFT)
            if why is not None:
                raise ReviewError("unservable", why)
        return "new-id"

    def retire(self, item_id: str, who: str, reason: str) -> None:
        self._note("retire", item_id, who, reason)

    def numbers(self, days: int) -> dict[str, Any]:
        self._note("numbers", days)
        return {"days": days}


@pytest.fixture
def store() -> Iterator[FakeStore]:
    fake = FakeStore()
    before = (app.state.review, app.state.admin_attempts)
    app.state.review = review.Review(
        list_items=fake.list_items,
        get_item=fake.get_item,
        approve=fake.approve,
        retire=fake.retire,
        numbers=fake.numbers,
        embed_question=lambda q: None,
        tokens=lambda: {TOKEN: "Invented reviewer"},
    )
    app.state.admin_attempts = FailedAttempts()
    saved_store = app.state.approved_store
    app.state.approved_store = Forgetful()
    yield fake
    app.state.review, app.state.admin_attempts = before
    app.state.approved_store = saved_store


class Forgetful:
    """Stands in for the served store: counts how often its cache was cleared."""

    def __init__(self) -> None:
        self.forgotten = 0

    def forget(self) -> None:
        self.forgotten += 1


client = TestClient(app)


def test_every_route_needs_a_right_token(store: FakeStore) -> None:
    for method, path in (
        ("get", "/v1/review/items?kind=draft"),
        ("get", "/v1/review/items/a1"),
        ("post", "/v1/review/items/a1/approve"),
        ("post", "/v1/review/items/a1/retire"),
        ("get", "/v1/ops/numbers"),
        ("get", "/v1/review/elsewhere"),
    ):
        for headers in ({}, {"Authorization": "Bearer wrong-invented"}):
            app.state.admin_attempts = FailedAttempts()  # under the guessing guard's limit
            response = client.request(method, path, headers=headers)
            assert response.status_code == 401, (method, path)
            assert response.json() == {"message_key": "admin.unauthorized"}
    assert store.calls == []  # the store is never reached without a token


def test_a_guessing_loop_is_stopped_for_its_address(store: FakeStore) -> None:
    for _ in range(FAILURES_PER_WINDOW):
        client.get("/v1/ops/numbers", headers={"Authorization": "Bearer wrong-invented"})
    blocked = client.get("/v1/ops/numbers", headers=AUTH)  # even the right token now waits
    assert blocked.status_code == 429 and blocked.json() == {"message_key": "admin.too_many"}


def test_lists_take_a_known_kind_and_a_clamped_limit(store: FakeStore) -> None:
    ok = client.get("/v1/review/items?kind=draft&limit=500&cursor=50", headers=AUTH)
    assert ok.status_code == 200
    assert ok.json() == {"items": [ITEM], "next_cursor": "50"}
    assert store.calls[-1] == ("list", ("draft", 50, "50"))
    for query in ("kind=unknown", ""):
        bad = client.get(f"/v1/review/items?{query}", headers=AUTH)
        assert bad.status_code == 422 and bad.json() == {"message_key": "admin.bad_request"}
    # a limit that is no number is taken as 50, as session X's fake does
    assert client.get("/v1/review/items?kind=draft&limit=abc", headers=AUTH).status_code == 200
    assert store.calls[-1] == ("list", ("draft", 50, None))


def test_an_item_and_the_store_s_refusals_map_to_their_keys(store: FakeStore) -> None:
    assert client.get("/v1/review/items/a1", headers=AUTH).json()["id"] == "a1"
    missing = client.get("/v1/review/items/missing", headers=AUTH)
    assert missing.status_code == 404 and missing.json() == {"message_key": "admin.not_found"}
    wrong = client.post("/v1/review/items/done/approve", headers=AUTH, json={})
    assert wrong.status_code == 409 and wrong.json() == {"message_key": "admin.wrong_status"}
    store.fail = OSError("the invented database is down")
    down = client.get("/v1/review/items/a1", headers=AUTH)
    assert down.status_code == 503 and down.json() == {"message_key": "admin.store_down"}
    nowhere = client.get("/v1/review/elsewhere", headers=AUTH)
    assert nowhere.status_code == 404 and nowhere.json() == {"message_key": "admin.not_found"}


def test_an_answer_that_cannot_be_served_whole_is_refused_with_its_own_key_and_reason(
    store: FakeStore,
) -> None:
    # Audit 2.1 (session X): before, the screen read admin.wrong_status and asked the member to
    # reload, which cannot help. The reason is a code, never text.
    served: Forgetful = app.state.approved_store
    refused = client.post("/v1/review/items/uncited/approve", headers=AUTH, json={})
    assert refused.status_code == 409
    assert refused.json() == {"message_key": "admin.unservable", "reason": "sentence_uncited"}
    assert served.forgotten == 0  # a refusal changes nothing that is served
    wrong = client.post("/v1/review/items/done/approve", headers=AUTH, json={})
    assert wrong.status_code == 409 and wrong.json() == {"message_key": "admin.wrong_status"}


@pytest.mark.parametrize(
    ("row", "code"),
    [
        (draft(WHOLE, decision=None), "decision_unknown"),
        (draft({**WHOLE, "sentences": []}), "no_sentence"),
        (draft({**WHOLE, "sentences": [{"sentence": CITED, "part": 2}]}), "part_unknown"),
        (UNCITED_DRAFT, "sentence_uncited"),
        (draft({**WHOLE, "reference_numbers": {}}), "citation_unnumbered"),
        (draft({**WHOLE, "sentences": [{"no_sentence": True}]}), "unreadable"),
    ],
)
def test_each_reason_the_store_gives_reaches_the_page_as_its_own_code(
    row: dict[str, Any], code: str
) -> None:
    _, why = approved.servable(row)
    assert why is not None and review.unservable_reason(why) == code


def test_a_reason_the_page_does_not_know_goes_out_as_unknown_never_as_text() -> None:
    assert review.unservable_reason("unreadable:KeyError") == "unreadable"
    assert review.unservable_reason("answer cannot be served whole: no_sentence") == "unknown"
    assert review.unservable_reason("an invented free text") == "unknown"
    assert review.unservable_reason("") == "unknown"


def test_approve_takes_an_optional_note_and_retire_a_required_reason(store: FakeStore) -> None:
    assert client.post("/v1/review/items/a1/approve", headers=AUTH).status_code == 200
    assert store.calls[-2] == ("approve", ("a1", "Invented reviewer", None))
    noted = client.post("/v1/review/items/a1/approve", headers=AUTH, json={"note": " ok "})
    assert noted.status_code == 200 and store.calls[-2][1][2] == "ok"
    for body in ({"note": "x" * 501}, {"reason": "wrong field"}, {"note": 3}, ["note"]):
        bad = client.post("/v1/review/items/a1/approve", headers=AUTH, json=body)
        assert bad.status_code == 422, body
    for body in ({}, {"reason": "   "}, {"reason": "x" * 501}, {"reason": "ok", "note": "x"}):
        bad = client.post("/v1/review/items/a1/retire", headers=AUTH, json=body)
        assert bad.status_code == 422, body
    done = client.post("/v1/review/items/a1/retire", headers=AUTH, json={"reason": "outdated"})
    assert done.status_code == 200 and done.json()["id"] == "a1"
    assert ("retire", ("a1", "Invented reviewer", "outdated")) in store.calls


def test_the_numbers_take_days_from_1_to_90(store: FakeStore) -> None:
    assert client.get("/v1/ops/numbers", headers=AUTH).json() == {"days": 14}
    assert client.get("/v1/ops/numbers?days=90", headers=AUTH).json() == {"days": 90}
    for days in ("0", "91", "abc", "-3"):
        bad = client.get(f"/v1/ops/numbers?days={days}", headers=AUTH)
        assert bad.status_code == 422 and bad.json() == {"message_key": "admin.bad_request"}


def test_a_decision_clears_the_served_store_s_cache_and_a_refusal_does_not(
    store: FakeStore,
) -> None:
    served: Forgetful = app.state.approved_store
    client.post("/v1/review/items/a1/approve", headers=AUTH, json={})
    client.post("/v1/review/items/a1/retire", headers=AUTH, json={"reason": "outdated"})
    assert served.forgotten == 2  # a retired answer is not served from a stale cache (C, #165)
    client.post("/v1/review/items/done/approve", headers=AUTH, json={})  # 409
    client.post("/v1/review/items/a1/retire", headers=AUTH, json={})  # 422
    assert served.forgotten == 2
