"""config/pipeline.yaml: the settings other sessions read from session B's file."""

from __future__ import annotations

from vedic.core.config import load_config


def test_the_read_settings_of_d56_are_there_and_valid() -> None:
    read = load_config("pipeline")["read"]
    assert read["family"] in ("record", "mantra")
    assert isinstance(read["max_chars"], int) and read["max_chars"] > 0
    assert read == {"family": "record", "max_chars": 12000}  # agreed with session C on #56


def test_the_unused_whole_record_setting_is_gone() -> None:
    assert "whole_record_max_chars" not in load_config("pipeline")["pool"]


def test_every_arm_has_a_switch_a_weight_and_a_k() -> None:
    for name, spec in load_config("pipeline")["arms"].items():
        assert set(spec) == {"enabled", "weight", "k"}, name
