"""Parsing the writer's streamed reply, line by line.

The writer's format (prompts/write): the first line is ``ANSWER`` or ``NO_SUPPORT``; then one
point per line, ending with sentence ids in square brackets, such as ``[P1.2, P3.1]``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

_IDS = re.compile(r"\[\s*(P\d+\.\d+(?:\s*[,;]\s*P\d+\.\d+)*)\s*\]")
_ONE_ID = re.compile(r"P\d+\.\d+")
_BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)]|[०-९]+[.)])\s+")

Header = Literal["answer", "no_support", "missing"]


@dataclass(frozen=True, slots=True)
class DraftPoint:
    index: int  # 0-based, in the order written
    claim: str  # the point without its ids
    ids: tuple[str, ...]  # cited sentence ids, in order, without repeats


@dataclass
class LineParser:
    """Feed text pieces as they stream; get back the header once and each finished point."""

    header: Header | None = None
    _buffer: str = ""
    _points: int = 0
    pending: list[DraftPoint] = field(default_factory=list)

    def feed(self, piece: str) -> list[DraftPoint]:
        self._buffer += piece
        done: list[DraftPoint] = []
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            point = self._line(line)
            if point is not None:
                done.append(point)
        return done

    def close(self) -> list[DraftPoint]:
        line, self._buffer = self._buffer, ""
        point = self._line(line)
        if self.header is None:
            self.header = "missing"
        return [point] if point is not None else []

    @property
    def partial(self) -> str:
        """The unfinished current line, for the ``tokens`` stream mode."""
        return _strip(self._buffer) if self.header == "answer" else ""

    def _line(self, line: str) -> DraftPoint | None:
        text = line.strip()
        if not text:
            return None
        if self.header is None:
            word = text.strip("*# ").upper()
            if word.startswith("NO_SUPPORT"):
                self.header = "no_support"
                return None
            if word.startswith("ANSWER"):
                self.header = "answer"
                rest = text[text.upper().index("ANSWER") + len("ANSWER") :].strip(" :")
                return self._point(rest) if rest else None
            self.header = "missing"  # tolerate a missing header; treat the line as a point
        if self.header == "no_support":
            return None
        return self._point(text)

    def _point(self, text: str) -> DraftPoint | None:
        ids = tuple(dict.fromkeys(_ONE_ID.findall(" ".join(_IDS.findall(text)))))
        claim = _strip(_IDS.sub("", text))
        if not claim:
            return None
        point = DraftPoint(self._points, claim, ids)
        self._points += 1
        return point


def _strip(text: str) -> str:
    return _BULLET.sub("", text).strip().rstrip(" ,;")
