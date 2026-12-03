"""vedic embed and the --max-usd contract of CLAUDE.md rule 4, in replay mode."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

import vedic.search.embed_cli as cli
from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow
from vedic.llm.testing import register_vectors, temp_gateway
from vedic.search.embed import format_text, shorten
from vedic.search.qdrant import DensePassage, passage_key
from vedic.search.vectors import FULL_DIM

runner = CliRunner()
TEXTS = [format_text("doc-v1", text) for text in cli.SAMPLE_TEXTS]


def full_vector(seed: int) -> list[float]:
    return [float((seed * 5 + index) % 13 + 1) for index in range(FULL_DIM)]


def record_both_sizes(recordings: Path, *, agree: bool) -> None:
    full = [full_vector(n) for n in range(len(TEXTS))]
    short = [shorten(vector, cli.CHECK_DIM) for vector in full]
    if not agree:
        short[3] = list(reversed(short[3]))
    register_vectors(recordings, texts=TEXTS, dim=FULL_DIM, vectors=full, input_tokens=900)
    register_vectors(recordings, texts=TEXTS, dim=cli.CHECK_DIM, vectors=short, input_tokens=900)


def test_max_usd_zero_prints_the_estimate_and_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # no recordings: any call would fail
    result = runner.invoke(cli.app, ["shortening-check", "--max-usd", "0"])
    assert result.exit_code == 0
    assert "Items: 20 invented texts" in result.output
    assert "Cost estimate: at most $" in result.output
    assert "Nothing was sent" in result.output


def test_an_estimate_above_the_ceiling_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    result = runner.invoke(cli.app, ["shortening-check", "--max-usd", "0.000001"])
    assert result.exit_code == 1 and "Refused: the estimate is above" in result.output


def test_without_a_ceiling_and_nobody_to_type_it_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    monkeypatch.setattr(cli, "can_type", lambda: False)
    result = runner.invoke(cli.app, ["shortening-check"])
    assert result.exit_code == 2 and "nobody here can type a yes" in result.output


def test_an_empty_answer_is_not_a_yes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    monkeypatch.setattr(cli, "can_type", lambda: True)
    result = runner.invoke(cli.app, ["shortening-check"], input="\n")
    assert result.exit_code == 1 and "Not started." in result.output


def test_a_typed_yes_runs_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    record_both_sizes(env.recordings, agree=True)
    monkeypatch.setattr(cli, "can_type", lambda: True)
    result = runner.invoke(cli.app, ["shortening-check"], input="yes\n")
    assert result.exit_code == 0 and "PASSED" in result.output


def test_the_check_passes_when_our_shortening_matches_the_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    record_both_sizes(env.recordings, agree=True)
    result = runner.invoke(cli.app, ["shortening-check", "--max-usd", "0.05"])
    assert result.exit_code == 0, result.output
    assert "Lowest cosine of ours against the API's: 1.000000" in result.output


def test_the_check_fails_when_one_vector_differs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    record_both_sizes(env.recordings, agree=False)
    result = runner.invoke(cli.app, ["shortening-check", "--max-usd", "0.05"])
    assert result.exit_code == 1 and "FAILED" in result.output


def test_the_sample_texts_are_twenty() -> None:
    assert len(cli.SAMPLE_TEXTS) == 20 == len(set(cli.SAMPLE_TEXTS))


# ---------------------------------------------------------------- vedic embed passages (B1.1)

PASSAGES = [
    IndexPassageRow(
        passage_id=f"p0{n}",
        record_id=f"WorkA|rig/1/1/{n}|1",
        mantra_id=f"rig/1/1/{n}",
        work_id="WorkA",
        lang=lang,
        sections=["Purport"],
        text=text,
        veda="rig",
    )
    for n, lang, text in [
        (1, "hi", "नदी पुरानी चक्की के पास से बहती है।"),
        (2, "en", "A small lamp burns in the window."),
        (3, "hi", "सुबह की धूप आँगन में पड़ती है।"),
    ]
]


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def searched_passages(scope: str = "full", batch_size: int = 2000):  # type: ignore[no-untyped-def]
        yield PASSAGES[:2]
        yield PASSAGES[2:]

    monkeypatch.setattr(lib_read, "searched_passages", searched_passages)
    monkeypatch.setattr(cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    return tmp_path


def record_passages(recordings: Path, rows: list[IndexPassageRow]) -> None:
    texts = [cli.passage_item(row).sent for row in rows]
    vectors = [full_vector(n) for n in range(len(texts))]
    register_vectors(recordings, texts=texts, dim=FULL_DIM, vectors=vectors, input_tokens=120)


def test_passages_at_max_usd_zero_count_them_and_send_nothing(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(library, monkeypatch.setenv)  # no recordings: a call would fail
    result = runner.invoke(cli.app, ["passages", "--scope", "mini", "--max-usd", "0"])
    assert result.exit_code == 0, result.output
    assert "Items: 3 passages of scope mini; 0 archived already, 3 to embed" in result.output
    assert "Nothing was sent" in result.output


def test_embedding_the_passages_twice_pays_once(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(library, monkeypatch.setenv)
    record_passages(env.recordings, PASSAGES)
    first = runner.invoke(cli.app, ["passages", "--scope", "mini", "--max-usd", "0.05"])
    assert first.exit_code == 0, first.output
    assert "Embedded 3 in 1 calls" in first.output
    second = runner.invoke(cli.app, ["passages", "--scope", "mini", "--max-usd", "0.05"])
    assert second.exit_code == 0, second.output
    assert "3 archived already, 0 to embed" in second.output
    assert "Nothing was sent" in second.output


def test_the_pilot_takes_the_first_passages_of_one_language(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(library, monkeypatch.setenv)
    hindi = [row for row in PASSAGES if row.lang == "hi"]
    record_passages(env.recordings, hindi[:1])
    args = ["passages", "--scope", "mini", "--lang", "hi", "--limit", "1", "--max-usd", "0.05"]
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert "Items: 1 passages of scope mini, language hi" in result.output
    assert "Embedded 1 in 1 calls" in result.output


def test_a_passage_is_keyed_as_the_vector_index_load_reads_it() -> None:
    row = PASSAGES[0]
    dense = DensePassage(row.passage_id, row.mantra_id, row.work_id, row.lang, row.veda, row.text)
    assert cli.passage_item(row).key("model-x") == passage_key(dense, "model-x")


def test_an_unknown_scope_is_refused_before_anything_is_read(library: Path) -> None:
    result = runner.invoke(cli.app, ["passages", "--scope", "everything", "--max-usd", "0"])
    assert result.exit_code == 2 and "--scope must be one of" in result.output


@pytest.mark.parametrize(
    ("command", "tag"),
    [
        ("passages", "embed-passages-mini"),
        ("translations", "embed-translations-mini"),
        ("questions", "embed-questions-mini"),
        ("cards", "embed-cards-mini"),
    ],
)
def test_every_paid_embed_call_carries_its_job_as_its_tag(
    command: str, tag: str, library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#271: a call with no tag is of unknown origin in `vedic ops spend`, so each embed
    command names its job, as `vedic eval check` names its set."""
    from vedic.knowledge.for_search import CardForSearch, SetForSearch
    from vedic.llm import ledger
    from vedic.search.embed import RunResult

    one_set = SetForSearch(
        set_id="s1", mantra_id="rig/1/1/1", passage_id="p01",
        question_hi="गढ़ा प्रश्न", question_en="an invented question",
    )  # fmt: skip
    one_card = CardForSearch(
        card_id="c1", mantra_id="rig/1/1/1", gist_hi="गढ़ा सार", gist_en="an invented gist",
        key_terms=(), exact_points=(), listed_topics=(),
    )  # fmt: skip
    one_copy = DensePassage("p01", "rig/1/1/1", "WorkA", "en", "rig", "an invented copy")
    monkeypatch.setattr(cli, "sets_for_search", lambda scope, root=None: [one_set])
    monkeypatch.setattr(cli, "cards_for_search", lambda scope: [one_card])
    monkeypatch.setattr(cli, "read_copies", lambda scope: [one_copy])
    seen: list[str | None] = []

    async def no_call(items: object, archive: object, *, model_id: str) -> RunResult:
        seen.append(ledger._TAG.get())
        return RunResult(embedded=1, already_archived=0, calls=1, input_tokens=None, cost_usd=0.0)

    monkeypatch.setattr(cli, "embed_into_archive", no_call)
    result = runner.invoke(cli.app, [command, "--scope", "mini", "--max-usd", "0.05"])
    assert result.exit_code == 0, result.output
    assert seen == [tag]
    assert ledger._TAG.get() is None  # the tag ends with the job (A on #272)


def test_the_shortening_check_s_calls_carry_its_tag(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#271: the one paid command without a scope names itself too (A on #272)."""
    from types import SimpleNamespace

    from vedic.llm import ledger

    seen: list[str | None] = []
    full = [full_vector(n) for n in range(len(TEXTS))]

    async def both_sizes(texts: list[str]) -> tuple[SimpleNamespace, SimpleNamespace]:
        seen.append(ledger._TAG.get())
        short = [shorten(vector, cli.CHECK_DIM) for vector in full]
        return SimpleNamespace(vectors=full, cost_usd=0.0), SimpleNamespace(
            vectors=short, cost_usd=0.0
        )

    monkeypatch.setattr(cli, "_both_sizes", both_sizes)
    result = runner.invoke(cli.app, ["shortening-check", "--max-usd", "0.05"])
    assert result.exit_code == 0, result.output
    assert seen == ["embed-shortening-check"]
    assert ledger._TAG.get() is None


def test_an_experiment_s_set_questions_are_read_from_its_own_store_and_tagged(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2 (#38): the two settings of the sets are kept apart by session A, so the embed reads
    the one named and tags its calls with it."""
    from vedic.knowledge import sets_run
    from vedic.knowledge.for_search import SetForSearch
    from vedic.llm import ledger
    from vedic.search.embed import RunResult

    one_set = SetForSearch(
        set_id="s1", mantra_id="rig/1/1/1", passage_id="p01",
        question_hi="गढ़ा प्रश्न", question_en="an invented question",
    )  # fmt: skip
    roots: list[object] = []

    def reader(scope: str, root: object = None) -> list[SetForSearch]:
        roots.append(root)
        return [one_set]

    seen: list[str | None] = []

    async def no_call(items: object, archive: object, *, model_id: str) -> RunResult:
        seen.append(ledger._TAG.get())
        return RunResult(embedded=1, already_archived=0, calls=1, input_tokens=None, cost_usd=0.0)

    monkeypatch.setattr(cli, "sets_for_search", reader)
    monkeypatch.setattr(cli, "embed_into_archive", no_call)
    args = ["questions", "--scope", "mini", "--experiment", "no-thinking", "--max-usd", "0.05"]
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert roots == [sets_run.store_dir("no-thinking")]
    assert seen == ["embed-questions-mini-no-thinking"]
    assert "experiment no-thinking" in result.output


def test_a_bad_experiment_name_is_refused_before_anything_is_read(library: Path) -> None:
    result = runner.invoke(
        cli.app, ["questions", "--scope", "mini", "--experiment", "../x", "--max-usd", "0"]
    )
    assert result.exit_code == 2 and "--experiment" in result.output
