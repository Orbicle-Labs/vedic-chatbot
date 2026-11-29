"""The understand prompt and its output shape are well-formed files. No model is called."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FOLDER = ROOT / "prompts" / "understand"


def test_v1_is_nfc_text() -> None:
    text = (FOLDER / "v1.md").read_text(encoding="utf-8")
    assert text.strip()
    assert unicodedata.is_normalized("NFC", text)


def test_schema_is_closed_and_every_field_required() -> None:
    schema = json.loads((FOLDER / "schema.json").read_text(encoding="utf-8"))
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])
