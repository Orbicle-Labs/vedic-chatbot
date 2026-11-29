"""Passages sent to Claude as documents, and the citations that come back.

Each passage goes as one custom-content document, one text block per sentence, with
citations on. Claude then cites whole blocks: a citation names a document by its position
in the request and a range of its blocks. The gateway maps the position back to our
passage ID, so code, never the model, builds the reference (rule 5).

Block ranges follow the API: `block_start` is the first cited block, 0-based, and
`block_end` is exclusive. A one-sentence citation has `block_end == block_start + 1`.
The API's `cited_text` is the cited blocks joined together. Session C checks quotes
against the stored passage (rule 6); the gateway does not.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class Document(BaseModel):
    """One passage, as session C sends it: its ID, an optional title, and its sentences."""

    model_config = ConfigDict(frozen=True)

    passage_id: str
    blocks: tuple[str, ...]
    title: str | None = None

    @field_validator("passage_id")
    @classmethod
    def _has_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a document needs a passage_id")
        return value

    @field_validator("blocks")
    @classmethod
    def _has_blocks(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value or any(not block.strip() for block in value):
            raise ValueError("a document needs at least one block, and no block may be empty")
        return value

    def as_request_block(self) -> dict[str, Any]:
        block: dict[str, Any] = {
            "type": "document",
            "source": {
                "type": "content",
                "content": [{"type": "text", "text": text} for text in self.blocks],
            },
            "citations": {"enabled": True},
        }
        if self.title:
            block["title"] = self.title
        return block


class Citation(BaseModel):
    """One cited range of one passage."""

    model_config = ConfigDict(frozen=True)

    passage_id: str
    block_start: int
    block_end: int  # exclusive
    cited_text: str


class Segment(BaseModel):
    """A piece of the reply, with the citations that support it. Text with no citation has
    an empty tuple."""

    model_config = ConfigDict(frozen=True)

    text: str
    citations: tuple[Citation, ...] = ()
