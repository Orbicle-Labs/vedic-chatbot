"""Tests use invented text only. Never paste library text into a test."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from vedic.core import config
from vedic.core.ids import content_hash, mantra_id, parse_mantra_id, record_id
from vedic.core.text import clean_text, search_key


def test_clean_text_is_nfc_and_drops_hidden_characters() -> None:
    raw = "पढ़ना​  अच्छा है﻿\r\n\r\n\r\n\r\nसच\x02"
    cleaned = clean_text(raw)
    assert unicodedata.is_normalized("NFC", cleaned)
    assert "​" not in cleaned and "﻿" not in cleaned and "\x02" not in cleaned
    assert cleaned == "पढ़ना अच्छा है\n\nसच"


def test_clean_text_gives_one_form_for_nukta_letters() -> None:
    precomposed = "ढ़"  # one code point
    decomposed = "ढ़"  # letter plus nukta
    assert clean_text(precomposed) == clean_text(decomposed)


def test_search_key_removes_joiners_but_stored_text_keeps_them() -> None:
    word = "क्‍ष"
    assert "‍" in clean_text(word)
    assert "‍" not in search_key(word)
    assert search_key("  Agni   DEVA ") == "agni deva"


def test_mantra_ids() -> None:
    assert mantra_id("rig", [1, 1, 1]) == "rig/1/1/1"
    assert mantra_id("sama", [1245]) == "sama/1245"
    assert mantra_id("atharva", [8, 10, 4, 15]) == "atharva/8/10/4/15"
    assert parse_mantra_id("yajur/40/1") == ("yajur", (40, 1))
    with pytest.raises(ValueError):
        mantra_id("rig", [1, 1])
    with pytest.raises(ValueError):
        mantra_id("veda", [1])
    with pytest.raises(ValueError):
        mantra_id("yajur", [0, 1])


def test_an_atharvaveda_paryaya_of_zero_is_kept_and_no_other_zero_is() -> None:
    assert mantra_id("atharva", [1, 16, 0, 3]) == "atharva/1/16/0/3"
    assert parse_mantra_id("atharva/1/16/0/3") == ("atharva", (1, 16, 0, 3))
    for veda, parts in (
        ("atharva", [0, 16, 1, 3]),
        ("atharva", [1, 0, 1, 3]),
        ("atharva", [1, 16, 1, 0]),
        ("atharva", [1, 0, 3]),
        ("rig", [1, 0, 3]),
        ("atharva", [1, 16, -1, 3]),
    ):
        with pytest.raises(ValueError):
            mantra_id(veda, parts)


def test_record_id_and_hash_are_stable() -> None:
    assert record_id("SomeWorkHindi", "rig/1/1/1") == "SomeWorkHindi|rig/1/1/1|1"
    first = content_hash("some text", "prompt-v1", "model-a")
    assert first == content_hash("some text", "prompt-v1", "model-a")
    assert first != content_hash("some text", "prompt-v2", "model-a")
    assert len(first) == 20


def test_settings_read_the_env_file_outside_the_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("VEDIC_PG_PASSWORD=p@ss word\nVEDIC_PG_PORT=6000\n", encoding="utf-8")
    monkeypatch.setenv("VEDIC_ENV_FILE", str(env_file))
    config.get_settings.cache_clear()
    try:
        settings = config.get_settings()
        assert settings.pg_port == 6000
        assert settings.anthropic_api_key is None
        assert "p%40ss%20word@" in settings.database_url
        assert "p@ss word" not in repr(settings)
    finally:
        config.get_settings.cache_clear()


def test_one_engine_is_shared_and_does_not_connect_when_made() -> None:
    from vedic.core.database import get_engine

    engine = get_engine()
    assert engine is get_engine()
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.database == "vedic"


def test_config_files_load() -> None:
    models = config.load_config("models")
    pipeline = config.load_config("pipeline")
    assert models["roles"]["write_normal"]["model"] in models["anthropic"]
    assert pipeline["fusion"]["k"] == 60
    for arm in pipeline["arms"].values():
        assert set(arm) == {"enabled", "weight", "k"}
