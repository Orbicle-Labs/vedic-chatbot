"""vedic embed and the --max-usd contract of CLAUDE.md rule 4, in replay mode."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

import vedic.search.embed_cli as cli
from vedic.llm.testing import register_vectors, temp_gateway
from vedic.search.embed import format_text, shorten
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
