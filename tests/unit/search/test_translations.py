"""The search-only translation copies (B2.6): reading them, their points, embedding and loading.
Invented passages and invented copies only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

import vedic.search.embed_cli as embed_cli
import vedic.search.index_cli as index_cli
import vedic.search.translations as translations
from vedic.db import lib_read
from vedic.db.lib_read import IndexPassageRow
from vedic.llm.testing import temp_gateway
from vedic.search.qdrant import point_id
from vedic.search.translations import DenseTranslationArm, copy_point_id, read_copies

runner = CliRunner()


def row(pid: str, mantra: str, lang: str) -> IndexPassageRow:
    return IndexPassageRow(
        passage_id=pid, record_id=f"WorkA|{mantra}|1", mantra_id=mantra, work_id="WorkA",
        lang=lang, sections=["Purport"], text=f"invented text {pid}", veda="rig",
    )  # fmt: skip


PID_HI, PID_SA, PID_EN = "a" * 20, "b" * 20, "c" * 20
LIBRARY = [
    row(PID_HI, "rig/1/1/1", "hi"),
    row(PID_SA, "rig/1/1/2", "sa"),
    row(PID_EN, "rig/1/1/3", "en"),
]


def copy(pid: str, lang: str, english: str, hindi: str) -> dict[str, object]:
    return {"passage_id": pid, "lang": lang, "english": english, "hindi": hindi, "complete": True}


COPIES = [
    copy(PID_HI, "hi", "an invented copy", ""),
    copy(PID_SA, "sa", "old", ""),
    copy(PID_SA, "sa", "a second copy", "एक नकल"),
    copy(PID_EN, "en", "", "  "),
    copy("d" * 20, "hi", "not in this scope", ""),
]


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def searched_passages(
        scope: str = "full", batch_size: int = 2000
    ) -> Iterator[list[IndexPassageRow]]:
        yield LIBRARY

    monkeypatch.setattr(lib_read, "searched_passages", searched_passages)
    path = tmp_path / "translations.jsonl"
    path.write_text("".join(json.dumps(c) + "\n" for c in COPIES), encoding="utf-8")
    monkeypatch.setattr(translations, "translations_file", lambda: path)
    monkeypatch.setattr(embed_cli, "translations_file", lambda: path)
    monkeypatch.setattr(embed_cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    monkeypatch.setattr(index_cli, "vectors_root", lambda model_id: tmp_path / "vectors" / model_id)
    return tmp_path


def test_each_copy_is_its_original_passage_with_the_copys_language_and_text(library: Path) -> None:
    copies = read_copies("mini")
    assert [(c.passage_id, c.lang, c.text) for c in copies] == [
        (PID_HI, "en", "an invented copy"),
        (PID_SA, "en", "a second copy"),  # the last row of a passage wins
        (PID_SA, "hi", "एक नकल"),
    ]
    assert all(c.mantra_id in {"rig/1/1/1", "rig/1/1/2"} and c.work_id == "WorkA" for c in copies)


def test_empty_copies_and_passages_outside_the_scope_are_left_out(library: Path) -> None:
    ids = {c.passage_id for c in read_copies("mini")}
    assert PID_EN not in ids and "d" * 20 not in ids


def test_no_translations_file_means_no_copies(tmp_path: Path) -> None:
    assert read_copies("mini", tmp_path / "missing.jsonl") == []


def test_two_copies_of_one_passage_get_two_point_ids_apart_from_the_passages_own() -> None:
    english, hindi = copy_point_id(PID_SA, "en"), copy_point_id(PID_SA, "hi")
    assert len({english, hindi, point_id(PID_SA)}) == 3


def test_the_arm_names_its_hits_dense_translation() -> None:
    assert DenseTranslationArm.name == "dense_translation"


def test_embedding_the_copies_at_max_usd_zero_counts_them_and_sends_nothing(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(library, monkeypatch.setenv)  # no recordings: a call would fail
    result = runner.invoke(embed_cli.app, ["translations", "--scope", "mini", "--max-usd", "0"])
    assert result.exit_code == 0, result.output
    assert "Items: 3 copies of scope mini; 0 archived already, 3 to embed" in result.output
    assert "Nothing was sent" in result.output


def test_loading_the_copies_without_archived_vectors_loads_nothing(library: Path) -> None:
    result = runner.invoke(
        index_cli.app, ["load", "--collection", "translations", "--scope", "mini"]
    )
    assert result.exit_code == 1
    assert "3 of 3 passages have no archived vector" in result.output


def test_an_unknown_collection_is_refused(library: Path) -> None:
    result = runner.invoke(index_cli.app, ["load", "--collection", "dictionary", "--scope", "mini"])
    assert result.exit_code == 2 and "Unknown collection" in result.output


LINE_SEPARATOR = chr(0x2028)  # U+2028, which str.splitlines() treats as a line end


def test_a_copy_holding_a_unicode_line_separator_stays_one_row(library: Path) -> None:
    # A writes rows with json.dumps(ensure_ascii=False), which leaves U+2028 raw. Only a line
    # feed ends a row (D on #193).
    text = f"one{LINE_SEPARATOR}two"
    row = json.dumps(copy(PID_HI, "hi", text, ""), ensure_ascii=False)
    assert LINE_SEPARATOR in row  # raw in the file, not escaped
    path = library / "translations_u2028.jsonl"
    path.write_text(row + chr(10), encoding="utf-8")
    copies = read_copies("mini", path)
    assert [(c.passage_id, c.text) for c in copies] == [(PID_HI, text)]
