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

Two ways to score (#435):
- `score`, one text a forward pass, for a question in the API;
- `score_many`, for a load of many sets or cards. It sorts the texts by token length, so a
  batch pads to similar lengths, and feeds at most `batch` windows a forward pass. It reads
  the same windows, and each text's highest window counts. Its scores equal `score`'s to
  about 1e-8, and no verdict at 0.7 changed on 2,000 texts. Measured on the Answer laptop:
  about 45 texts a second, against 10 for `score`.

`fingerprint` names exactly what scores: the model's name, one SHA-256 over the five files,
and the window settings. A store of scores keys on it, so a changed model, tokenizer or window
rescores and never reuses an old score.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import math
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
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
BATCH = 32  # windows a forward pass in `score_many`: measured best on the Answer laptop (#435)
_CHUNK = 1 << 20  # bytes read at a time when a file is hashed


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


def files_digest(folder: Path) -> str:
    """One SHA-256 over the five files' own SHA-256s, each with its name, in `FILES` order."""
    outer = hashlib.sha256()
    for name in FILES:
        inner = hashlib.sha256()
        with (folder / name).open("rb") as handle:
            while chunk := handle.read(_CHUNK):
                inner.update(chunk)
        outer.update(f"{name}\0{inner.hexdigest()}\n".encode())
    return outer.hexdigest()


def fingerprint_from(name: str, digest: str) -> str:
    """The guard's fingerprint: its name, the files' digest, and the window settings, since a
    window change moves a long text's score."""
    return f"{name}/sha256:{digest}/window{MAX_TOKENS}-stride{STRIDE}"


@contextmanager
def torch_threads(torch: Any, threads: int | None) -> Iterator[None]:
    """`threads` torch threads while the block runs, then the number before. torch's threads
    belong to the whole process: hold them down when a load scores beside the API on one
    machine. None leaves them as they are."""
    if threads is None:
        yield
        return
    if threads < 1:
        raise ValueError(f"threads must be at least 1, not {threads}")
    before = torch.get_num_threads()
    torch.set_num_threads(threads)
    try:
        yield
    finally:
        torch.set_num_threads(before)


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
        # Hashed once, before the files are loaded: about 0.7 s on the Answer laptop.
        self.fingerprint = fingerprint_from(self.name, files_digest(where))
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

    def score_many(
        self, texts: Sequence[str], *, batch: int = BATCH, threads: int | None = None
    ) -> list[float]:
        """Each text's `score`, in the caller's order, from batches: the texts sorted by token
        length, at most `batch` windows a forward pass, so a long card never makes a pass large.
        `threads` holds torch's threads at that number while it runs (see `torch_threads`)."""
        if batch < 1:
            raise ValueError(f"batch must be at least 1, not {batch}")
        if not texts:
            return []
        scores = [0.0] * len(texts)
        with torch_threads(self._torch, threads):
            counted = self._tokenizer(list(texts), verbose=False)["input_ids"]
            order = sorted(range(len(texts)), key=lambda place: len(counted[place]))
            for start in range(0, len(order), batch):
                places = order[start : start + batch]
                windows = self._windows([texts[place] for place in places], batch)
                for place, rows in zip(places, windows, strict=True):
                    scores[place] = top_score(rows, self._index)
        return scores

    def _windows(self, texts: list[str], batch: int) -> list[list[list[float]]]:
        """Each text's windows' logits, as `score` reads them, fed `batch` windows a pass."""
        encoded = self._tokenizer(
            texts,
            truncation=True,
            max_length=MAX_TOKENS,
            stride=STRIDE,
            return_overflowing_tokens=True,
            padding=True,
            return_tensors="pt",
        )
        owners = [int(owner) for owner in encoded.pop("overflow_to_sample_mapping").tolist()]
        rows: list[list[list[float]]] = [[] for _ in texts]
        with self._torch.no_grad():
            for start in range(0, len(owners), batch):
                part = {key: value[start : start + batch] for key, value in encoded.items()}
                logits = self._model(**part).logits.tolist()
                for owner, row in zip(owners[start : start + batch], logits, strict=True):
                    rows[owner].append(row)
        return rows
