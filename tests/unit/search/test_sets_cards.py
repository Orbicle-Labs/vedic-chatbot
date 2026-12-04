"""B2.1 and B2.2: the set-question and study-card arms, and the shared question vector.
Invented rows and vectors only; Qdrant in its in-memory mode; no model call."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from pathlib import Path

import pytest
from qdrant_client import AsyncQdrantClient

from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.knowledge.for_search import (
    CardForSearch,
    CardPointForSearch,
    CardTopic,
    SetForSearch,
)
from vedic.search.embed import SharedQueries, format_text
from vedic.search.keyword import build_indexes, load_indexes
from vedic.search.qdrant import MissingVectors, load_structs
from vedic.search.retriever import RetrieverSettings
from vedic.search.sets_cards import (
    KeywordCardArm,
    card_rows,
    card_text,
    card_title,
    card_units,
    dense_card_arm,
    dense_question_arm,
    question_units,
    unit_points,
)
from vedic.search.vectors import VectorArchive

MODEL = "test-model"
FULL, DIM = 8, 4

SETS = [
    SetForSearch(
        set_id="s1", mantra_id="rig/1/1/1", passage_id="a" * 20,
        question_hi="अग्नि कौन है", question_en="who is the invented fire",
    ),
    SetForSearch(
        set_id="s2", mantra_id="rig/1/1/2", passage_id="b" * 20,
        question_hi="  ", question_en="what does the invented river carry",
    ),
]  # fmt: skip

CARD = CardForSearch(
    card_id="c1",
    mantra_id="yajur/40/1",
    gist_hi="एक गढ़ा हुआ सार",
    gist_en="an invented gist",
    key_terms=("शब्द", "पद"),
    exact_points=(
        CardPointForSearch(passage_id="c" * 20, point_hi="गढ़ी बात", point_en="invented point"),
    ),
    listed_topics=(CardTopic(topic_id="t1", label_en="invented topic", label_hi="गढ़ा विषय"),),
)


def asked(text: str) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="en",
        user_script="Latn",
        standalone_question=text,
        forms=QuestionForms(original=text),
    )


# The units


def test_a_set_gives_one_question_unit_per_language_and_skips_an_empty_one() -> None:
    units = question_units(SETS)
    assert [(u.unit_id, u.lang) for u in units] == [("s1", "hi"), ("s1", "en"), ("s2", "en")]
    assert all(u.unit == "question" for u in units)
    assert units[0].passage_id == "a" * 20 and units[0].mantra_id == "rig/1/1/1"


def test_a_set_question_is_embedded_like_a_visitors_question() -> None:
    unit = question_units(SETS)[1]
    item = unit.item()
    assert item.format_id == "query-v1"
    assert item.sent == format_text("query-v1", "who is the invented fire")


def test_a_card_gives_a_hindi_and_an_english_document_with_its_title() -> None:
    hindi, english = card_units([CARD])
    assert (hindi.lang, english.lang) == ("hi", "en")
    assert hindi.unit == english.unit == "card" and hindi.passage_id is None
    assert card_title("yajur/40/1") == "Yajurveda 40.1, study card"
    assert english.item().sent == format_text("doc-v1", english.text, "Yajurveda 40.1, study card")


def test_a_card_document_holds_its_gist_terms_points_and_topics_in_its_language() -> None:
    assert card_text(CARD, "en").split("\n") == [
        "an invented gist",
        "शब्द, पद",
        "invented point",
        "invented topic",
    ]
    assert card_text(CARD, "hi").split("\n") == ["एक गढ़ा हुआ सार", "शब्द, पद", "गढ़ी बात", "गढ़ा विषय"]


def test_a_card_with_nothing_in_one_language_has_no_document_in_it() -> None:
    bare = CARD.model_copy(
        update={"gist_en": "", "key_terms": (), "exact_points": (), "listed_topics": ()}
    )
    assert [u.lang for u in card_units([bare])] == ["hi"]


def test_point_ids_are_stable_and_differ_by_language_and_kind() -> None:
    first = question_units(SETS)[0]
    again = question_units(SETS)[0]
    ids = {u.point_id() for u in [*question_units(SETS), *card_units([CARD])]}
    assert first.point_id() == again.point_id()
    assert len(ids) == 5


# Archive and Qdrant


def archive_with(
    tmp_path: Path, units: Sequence[object], vectors: list[list[float]]
) -> VectorArchive:
    archive = VectorArchive(tmp_path / "vectors", model_id=MODEL, dim=FULL)
    keys = [u.item().key(MODEL) for u in units]  # type: ignore[attr-defined]
    formats = [u.item().format_id for u in units]  # type: ignore[attr-defined]
    archive.add(keys, formats, vectors)
    return archive


def axis(i: int) -> list[float]:
    vector = [0.0] * FULL
    vector[i] = 1.0
    vector[4:] = [9.0] * 4  # the tail is cut off by the shortening
    return vector


def test_a_missing_vector_stops_the_load_before_any_point_is_made(tmp_path: Path) -> None:
    units = question_units(SETS)
    archive = archive_with(tmp_path, units[:2], [axis(0), axis(1)])
    with pytest.raises(MissingVectors) as stopped:
        unit_points(units, archive, model_id=MODEL, dim=DIM)
    assert stopped.value.passage_ids == ["s2"]


def test_points_carry_the_unit_and_a_unit_length_vector(tmp_path: Path) -> None:
    units = question_units(SETS)
    archive = archive_with(tmp_path, units, [axis(0), axis(1), axis(2)])
    points = unit_points(units, archive, model_id=MODEL, dim=DIM)
    assert points[0].payload == {
        "unit_id": "s1", "mantra_id": "rig/1/1/1", "passage_id": "a" * 20, "lang": "hi",
    }  # fmt: skip
    vector = points[0].vector
    assert isinstance(vector, list) and len(vector) == DIM
    assert math.isclose(sum(v * v for v in vector), 1.0)


class FixedEmbedder:
    """Every question lands on one axis, and each call is counted."""

    def __init__(self, at: int) -> None:
        self.at = at
        self.calls = 0

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        return [axis(self.at)[:DIM] for _ in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


def test_the_question_and_card_arms_name_their_units(tmp_path: Path) -> None:
    questions = question_units(SETS)
    cards = card_units([CARD])

    async def run() -> tuple[list[object], list[object], int]:
        client = AsyncQdrantClient(location=":memory:")
        q_archive = archive_with(tmp_path / "q", questions, [axis(0), axis(1), axis(2)])
        c_archive = archive_with(tmp_path / "c", cards, [axis(3), axis(2)])
        q_points = unit_points(questions, q_archive, model_id=MODEL, dim=DIM)
        c_points = unit_points(cards, c_archive, model_id=MODEL, dim=DIM)
        await load_structs(client, "questions_mini", q_points, DIM)
        await load_structs(client, "cards_mini", c_points, DIM)
        embedder = FixedEmbedder(at=2)
        shared = SharedQueries(embedder)
        question_arm = dense_question_arm(client, shared, "questions_mini")
        card_arm = dense_card_arm(client, shared, "cards_mini")
        u = asked("an invented question")
        found_q = await question_arm.search(u, 1)
        found_c = await card_arm.search(u, 1)
        await client.close()
        return found_q, found_c, embedder.calls

    found_q, found_c, calls = asyncio.run(run())
    (q,) = found_q
    (c,) = found_c
    assert (q.arm, q.unit, q.unit_id, q.passage_id) == (
        "dense_question",
        "question",
        "s2",
        "b" * 20,
    )  # type: ignore[attr-defined]
    assert (c.arm, c.unit, c.unit_id, c.passage_id) == ("dense_card", "card", "c1", None)  # type: ignore[attr-defined]
    assert calls == 1  # one question vector for both arms


# The shared question vector


def test_one_text_is_embedded_once_for_every_arm_that_asks() -> None:
    embedder = FixedEmbedder(at=0)
    shared = SharedQueries(embedder)

    async def run() -> None:
        await asyncio.gather(
            shared.embed_queries(["an invented question "]),
            shared.embed_queries(["an invented question"]),
        )
        await shared.embed_queries(["an invented question", "another invented one"])

    asyncio.run(run())
    assert embedder.calls == 2  # the first text once, then only the new one


def test_a_failed_call_is_made_again_on_the_next_ask() -> None:
    class Flaky(FixedEmbedder):
        failed = False

        async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
            if not self.failed:
                self.failed = True
                self.calls += 1
                raise ConnectionError("invented: the first call fails")
            return await super().embed_queries(texts)

    embedder = Flaky(at=0)
    shared = SharedQueries(embedder)

    async def run() -> list[list[float]]:
        with pytest.raises(ConnectionError):
            await shared.embed_queries(["an invented question"])
        return await shared.embed_queries(["an invented question"])

    assert len(asyncio.run(run())[0]) == DIM
    assert embedder.calls == 2  # the failed call, then one more


def test_one_arms_cancelled_wait_does_not_cancel_the_call_another_arm_awaits() -> None:
    class Slow(FixedEmbedder):
        async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
            await asyncio.sleep(0.01)
            return await super().embed_queries(texts)

    shared = SharedQueries(Slow(at=0))

    async def run() -> list[list[float]]:
        first = asyncio.ensure_future(shared.embed_queries(["an invented question"]))
        second = asyncio.ensure_future(shared.embed_queries(["an invented question"]))
        await asyncio.sleep(0)
        first.cancel()
        return await second

    assert len(asyncio.run(run())[0]) == DIM


# kw_card and the fallback weights


def test_kw_card_finds_a_card_by_its_words_and_names_no_passage(tmp_path: Path) -> None:
    build_indexes(card_rows(card_units([CARD])), tmp_path / "cards")
    arm = KeywordCardArm(load_indexes(tmp_path / "cards"))
    hits = asyncio.run(arm.search(asked("invented topic"), 5))
    assert hits and hits[0].arm == "kw_card" and hits[0].unit == "card"
    assert (hits[0].unit_id, hits[0].mantra_id, hits[0].passage_id) == ("c1", "yajur/40/1", None)


def test_any_dense_arm_that_answered_keeps_the_arms_own_weights() -> None:
    settings = RetrieverSettings(
        weights={"kw_passage": 0.25, "dense_card": 1.0},
        k={"kw_passage": 10, "dense_card": 10},
        without_dense={"kw_passage": 1.0},
    )
    assert settings.weights_for({"kw_passage", "dense_card"})["kw_passage"] == 0.25
    assert settings.weights_for({"kw_passage"})["kw_passage"] == 1.0


def test_a_missing_store_is_named_in_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """A on #251: the reader raises FileNotFoundError with a message only, so the command
    prints the error itself, never `None`."""
    from typer.testing import CliRunner

    import vedic.search.index_cli as index_cli

    def no_store(scope: str = "full") -> list[CardForSearch]:
        raise FileNotFoundError("no cards.jsonl in invented/store")

    monkeypatch.setattr(index_cli, "cards_for_search", no_store)
    result = CliRunner().invoke(index_cli.app, ["card-keywords", "--scope", "mini"])
    assert result.exit_code == 1
    assert "no cards.jsonl in invented/store" in result.output and "None" not in result.output


@pytest.mark.parametrize(("command", "reader"), [("questions", "sets"), ("cards", "cards")])
def test_a_missing_store_stops_the_embed_command_before_anything_is_sent(
    command: str, reader: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A on #254: the two embed commands name the reader's error too, and stop before the
    estimate, so nothing is sent and nothing is spent."""
    from typer.testing import CliRunner

    import vedic.search.embed_cli as embed_cli

    def no_store(scope: str = "full", root: object = None) -> list[object]:
        raise FileNotFoundError(f"no {reader}.jsonl in invented/store")

    monkeypatch.setattr(embed_cli, f"{reader}_for_search", no_store)
    result = CliRunner().invoke(embed_cli.app, [command, "--scope", "mini", "--max-usd", "0"])
    assert result.exit_code == 1
    assert f"no {reader}.jsonl in invented/store" in result.output
    assert "None" not in result.output and "Items:" not in result.output
