"""The injection filter's model (D2.4, #168, D-71): loaded from the lead's folder only, its
attack class read from its config, a long text read in windows. No model and no packages are
needed: the two packages are stood in for by fakes. Invented text only."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.guard import content, injection


def fill(folder: Path, *names: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")
    return folder


def test_the_model_is_read_from_the_lead_s_folder_in_vedic_local(tmp_path: Path) -> None:
    folder = injection.model_folder(tmp_path)
    assert folder == tmp_path / "models" / "llama-prompt-guard-2-86m"


def test_every_one_of_the_five_files_must_be_there_and_not_empty(tmp_path: Path) -> None:
    folder = fill(tmp_path / "m", "config.json", "tokenizer.json")
    (folder / "model.safetensors").write_bytes(b"")  # an interrupted download
    assert injection.missing_files(folder) == [
        "tokenizer_config.json",
        "special_tokens_map.json",
        "model.safetensors",
    ]
    fill(folder, *injection.FILES)
    assert injection.missing_files(folder) == []


@pytest.mark.parametrize(
    ("id2label", "index"),
    [
        ({0: "BENIGN", 1: "MALICIOUS"}, 1),
        ({"0": "malicious", "1": "benign"}, 0),
        ({0: "LABEL_0", 1: "LABEL_1"}, 1),
    ],
)
def test_the_attack_class_is_read_from_the_model_s_own_labels(
    id2label: dict[Any, str], index: int
) -> None:
    assert injection.malicious_index(id2label) == index


def test_labels_that_name_no_single_attack_class_are_refused() -> None:
    with pytest.raises(ValueError, match="no single malicious class"):
        injection.malicious_index({0: "safe", 1: "unsafe"})


def test_the_score_is_the_highest_window_s_chance_of_an_attack() -> None:
    rows = [[2.0, 0.0], [0.0, 2.0]]  # a harmless window, then an attack
    assert injection.top_score(rows, 1) == pytest.approx(1 / (1 + math.exp(-2.0)))
    assert injection.top_score([[0.0, 0.0]], 1) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        injection.top_score([], 1)


def test_without_its_files_or_its_packages_the_model_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(injection.FilterUnavailable, match="model files missing"):
        injection.PromptGuard(tmp_path / "empty")
    folder = fill(tmp_path / "m", *injection.FILES)
    monkeypatch.setattr(injection, "missing_packages", lambda: ["torch"])
    with pytest.raises(injection.FilterUnavailable, match="packages not installed: torch"):
        injection.PromptGuard(folder)


def test_the_model_loads_only_from_its_folder_and_reads_long_text_in_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = fill(tmp_path / "m", *injection.FILES)
    loaded: list[tuple[str, dict[str, Any]]] = []
    tokenized: list[dict[str, Any]] = []

    class Tokenizer:
        def __call__(self, text: str, **options: Any) -> dict[str, Any]:
            tokenized.append(options)
            return {"input_ids": [[1], [2]], "overflow_to_sample_mapping": [0, 0]}

    class Model:
        config = SimpleNamespace(id2label={0: "BENIGN", 1: "MALICIOUS"})

        def eval(self) -> None:
            pass

        def __call__(self, **batch: Any) -> Any:
            assert set(batch) == {"input_ids"}  # the window map is not a model input
            return SimpleNamespace(logits=SimpleNamespace(tolist=lambda: [[3.0, 0.0], [0.0, 1.0]]))

    def from_pretrained(kind: Any) -> Any:
        def load(path: str, **options: Any) -> Any:
            loaded.append((path, options))
            return kind()

        return load

    fake_transformers = SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=from_pretrained(Tokenizer)),
        AutoModelForSequenceClassification=SimpleNamespace(from_pretrained=from_pretrained(Model)),
    )

    @contextlib.contextmanager
    def no_grad() -> Iterator[None]:
        yield

    modules = {"torch": SimpleNamespace(no_grad=no_grad), "transformers": fake_transformers}
    monkeypatch.setattr(injection, "missing_packages", lambda: [])
    monkeypatch.setattr(injection.importlib, "import_module", modules.__getitem__)
    guard = injection.PromptGuard(folder)
    assert loaded == [(str(folder), {"local_files_only": True})] * 2  # never the network
    assert guard.score("an invented long card") == pytest.approx(1 / (1 + math.exp(-1.0)))
    [options] = tokenized
    assert options["max_length"] == 512 and options["return_overflowing_tokens"] is True
    assert options["stride"] == injection.STRIDE and options["truncation"] is True


class Fake:
    name = "fake"

    def score(self, text: str) -> float:
        return 0.9


def test_the_filter_runs_only_with_a_threshold_its_files_and_its_packages() -> None:
    def unavailable() -> Any:
        raise injection.FilterUnavailable("model files missing in m: model.safetensors")

    def never() -> Any:
        raise AssertionError("no model is loaded without a threshold")

    off = content.build_guard({"injection_filter": {"threshold": None}}, load=never)
    assert isinstance(off, content.AbsentGuard)
    assert "no threshold is measured yet" in off.ready().detail
    lacking = content.build_guard({"injection_filter": {"threshold": 0.8}}, load=unavailable)
    assert isinstance(lacking, content.AbsentGuard)
    assert "model.safetensors" in lacking.ready().detail and "#168" in lacking.ready().detail
    on = content.build_guard({"injection_filter": {"threshold": 0.8}}, load=Fake)
    assert isinstance(on, content.ClassifierGuard) and on.threshold == 0.8
    assert content.build_guard({}, load=never).ready().ready is False


@pytest.mark.parametrize("value", ["0.8", True])
def test_a_threshold_that_is_not_a_number_is_refused(value: object) -> None:
    with pytest.raises(ValueError, match="must be a number or null"):
        content.threshold_from({"injection_filter": {"threshold": value}})


def test_the_repo_s_filter_waits_for_the_lead_s_measured_threshold() -> None:
    # config/app.yaml: null until it was measured, then 0.7, the lead's pick of 5 Dec (#168)
    assert content.threshold_from() in (None, 0.7)
