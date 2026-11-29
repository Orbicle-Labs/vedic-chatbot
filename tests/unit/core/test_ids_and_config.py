from __future__ import annotations

from pathlib import Path

import pytest

from vedic.core import config
from vedic.core.ids import content_hash, mantra_id, mantra_sort_key, parse_mantra_id, record_id


def test_mantra_ids() -> None:
    assert mantra_id("rig", [1, 1, 1]) == "rig/1/1/1"
    assert mantra_id("sama", [1245]) == "sama/1245"
    assert mantra_id("atharva", [8, 10, 4, 15]) == "atharva/8/10/4/15"
    assert parse_mantra_id("yajur/40/1") == ("yajur", (40, 1))
    assert mantra_id("atharva", [1, 16, 0, 3]) == "atharva/1/16/0/3"  # paryaya 0 exists
    with pytest.raises(ValueError):
        mantra_id("atharva", [1, 0, 3])  # only the paryaya may be 0
    for veda, parts in (("rig", [1, 1]), ("veda", [1]), ("yajur", [0, 1])):
        with pytest.raises(ValueError):
            mantra_id(veda, parts)
    with pytest.raises(ValueError):
        parse_mantra_id("rig/a/b/c")


def test_library_order_is_rig_sama_yajur_atharva() -> None:
    ids = ["atharva/1/1/1", "rig/10/1/1", "sama/2", "rig/2/1/1", "yajur/1/1"]
    assert sorted(ids, key=mantra_sort_key) == [
        "rig/2/1/1",
        "rig/10/1/1",
        "sama/2",
        "yajur/1/1",
        "atharva/1/1/1",
    ]


def test_record_id_and_hash_are_stable() -> None:
    assert record_id("SomeWorkHindi", "rig/1/1/1") == "SomeWorkHindi|rig/1/1/1|1"
    first = content_hash("some text", "prompt-v1", "model-a")
    assert first == content_hash("some text", "prompt-v1", "model-a")
    assert first != content_hash("some text", "prompt-v2", "model-a")
    assert len(first) == 20


def test_settings_read_the_env_file_and_hide_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("VEDIC_PG_PASSWORD=p@ss word\nVEDIC_PG_PORT=6000\n", encoding="utf-8")
    monkeypatch.setenv("VEDIC_ENV_FILE", str(env_file))
    config.get_settings.cache_clear()
    settings = config.get_settings()
    assert settings.pg_port == 6000
    assert settings.anthropic_api_key is None
    assert settings.secret("anthropic_api_key") is None
    assert settings.secret("pg_password") == "p@ss word"
    assert "p%40ss%20word@" in settings.database_url
    assert "p@ss word" not in repr(settings)
    with pytest.raises(ValueError):
        settings.secret("pg_host")


def test_vedic_home_moves_the_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEDIC_HOME", str(tmp_path))
    monkeypatch.delenv("VEDIC_ENV_FILE")
    assert config.workspace_dir() == tmp_path
    assert config.env_file_path() == tmp_path / "vedic-secrets" / ".env"


def test_the_repo_config_files_are_valid() -> None:
    app = config.AppConfig.model_validate(config.load_yaml("app"))
    pipeline = config.PipelineConfig.model_validate(config.load_yaml("pipeline"))
    assert app.stream.mode in ("points", "tokens")
    assert set(app.scope.searched_languages) == {"hi", "sa", "en"}
    assert pipeline.search.rrf_k == 60
    assert pipeline.read.mantras_broad >= pipeline.read.mantras_default
