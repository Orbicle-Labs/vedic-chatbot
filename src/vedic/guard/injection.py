"""The injection filter's model (D2.4, #168): Llama Prompt Guard 2, 86M, on the CPU.

The lead downloads the model by hand (D-71 point 5), so no token is in the keys file and
nothing is downloaded at run time. Its five files sit in one folder outside Git:

    ../vedic-local/models/llama-prompt-guard-2-86m/
        config.json  tokenizer.json  tokenizer_config.json  special_tokens_map.json
        model.safetensors

`PromptGuard` loads from that folder only (`local_files_only`) and is session D's
`Classifier` for `vedic.guard.content.ClassifierGuard`: the chance, from 0 to 1, that a text is
an attack. The model reads 512 tokens at most, so a longer text, such as a card, is read in
overlapping windows and its highest window counts, as the model card advises.

`transformers` and a CPU build of `torch` are imported only when the model is loaded: without
them, or without the files, `vedic.guard.content.current_guard()` stays the absent guard and
says what is missing.
"""

from __future__ import annotations

import importlib
import importlib.util
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from vedic.core.config import get_settings

FOLDER_NAME = "llama-prompt-guard-2-86m"
FILES = (
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "model.safetensors",
)
PACKAGES = ("transformers", "torch")
MAX_TOKENS = 512  # the model's context (model card)
STRIDE = 64  # tokens shared by two windows, so an attack across a cut is read whole once


class FilterUnavailable(RuntimeError):
    """The model cannot be loaded: files or packages missing. Never an unsafe verdict."""


def model_folder(local_dir: Path | None = None) -> Path:
    """Where the lead put the model: `models/<FOLDER_NAME>` in vedic-local."""
    base = get_settings().local_dir if local_dir is None else local_dir
    return base / "models" / FOLDER_NAME


def missing_files(folder: Path) -> list[str]:
    """The model's files not in the folder, by name. A file of 0 bytes counts as missing."""
    return [
        name
        for name in FILES
        if not (folder / name).is_file() or not (folder / name).stat().st_size
    ]


def missing_packages() -> list[str]:
    """The two packages the model needs, if they are not installed."""
    return [name for name in PACKAGES if importlib.util.find_spec(name) is None]


def malicious_index(id2label: Mapping[Any, Any]) -> int:
    """The class that means an attack, from the model's own config: the label named
    malicious, or class 1 of a model with two unnamed labels (benign 0, malicious 1)."""
    labels = {int(index): str(label).strip().lower() for index, label in id2label.items()}
    named = [index for index, label in labels.items() if label == "malicious"]
    if len(named) == 1:
        return named[0]
    if sorted(labels) == [0, 1] and set(labels.values()) == {"label_0", "label_1"}:
        return 1
    raise ValueError(
        f"no single malicious class among the model's labels: {sorted(labels.values())}"
    )


def top_score(logits: Sequence[Sequence[float]], index: int) -> float:
    """The highest chance of class `index` over the windows: a softmax of each row."""
    if not logits:
        raise ValueError("no window was scored")
    best = 0.0
    for row in logits:
        peak = max(row)
        weights = [math.exp(value - peak) for value in row]
        best = max(best, weights[index] / sum(weights))
    return best


class PromptGuard:
    """Llama Prompt Guard 2 from the lead's folder, on the CPU. Loading takes a few seconds and
    about 1.1 GB of memory, so the service loads it once."""

    name = "prompt-guard-2-86m"

    def __init__(self, folder: Path | None = None) -> None:
        where = model_folder() if folder is None else folder
        lacking = missing_files(where)
        if lacking:
            raise FilterUnavailable(f"model files missing in {where.name}: {', '.join(lacking)}")
        absent = missing_packages()
        if absent:
            raise FilterUnavailable(f"packages not installed: {', '.join(absent)}")
        # Only here: 1 GB of wheels the rest of the code never needs.
        self._torch: Any = importlib.import_module("torch")
        transformers: Any = importlib.import_module("transformers")
        self._tokenizer: Any = transformers.AutoTokenizer.from_pretrained(
            str(where), local_files_only=True
        )
        model: Any = transformers.AutoModelForSequenceClassification.from_pretrained(
            str(where), local_files_only=True
        )
        model.eval()
        self._model = model
        self._index = malicious_index(model.config.id2label)

    def score(self, text: str) -> float:
        """The chance that the text is an attack: the highest over its 512-token windows."""
        batch = self._tokenizer(
            text,
            truncation=True,
            max_length=MAX_TOKENS,
            stride=STRIDE,
            return_overflowing_tokens=True,
            padding=True,
            return_tensors="pt",
        )
        batch.pop("overflow_to_sample_mapping", None)
        with self._torch.no_grad():
            logits = self._model(**batch).logits
        return top_score(logits.tolist(), self._index)
