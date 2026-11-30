"""config/pipeline.yaml: the settings other sessions read from session B's file."""

from __future__ import annotations

import pytest

from vedic.core.config import load_config
from vedic.search.family import family_settings


def test_the_family_settings_of_d56_are_as_agreed_with_c() -> None:
    settings = family_settings()
    assert (settings.scope, settings.max_chars) == ("record", 16000)  # #59


def test_a_wrong_family_scope_fails_loudly() -> None:
    with pytest.raises(ValueError, match=r"family\.scope"):
        family_settings({"family": {"scope": "work", "max_chars": 16000}})


def test_a_wrong_family_limit_fails_loudly() -> None:
    with pytest.raises(ValueError, match=r"family\.max_chars"):
        family_settings({"family": {"scope": "mantra", "max_chars": 0}})


def test_the_unused_whole_record_setting_is_gone() -> None:
    assert "whole_record_max_chars" not in load_config("pipeline")["pool"]


def test_every_arm_has_a_switch_a_weight_and_a_k() -> None:
    for name, spec in load_config("pipeline")["arms"].items():
        extra = {"forms"} if name == "dense_passage" else set()  # #158: all or typed
        assert {"enabled", "weight", "k"} <= set(spec) <= {"enabled", "weight", "k", *extra}, name


def test_the_dense_arm_runs_on_all_forms_or_on_the_typed_question() -> None:
    spec = load_config("pipeline")["arms"]["dense_passage"]
    assert spec.get("forms", "all") in ("all", "typed")
