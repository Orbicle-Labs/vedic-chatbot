"""The earlier turns of each session, for follow-up questions (session C's task C2.4).

The API keeps, by session ID, the last three turns: the question as typed, and the answer as
shown (`answer_as_shown`: a partial answer's notice, the parts and sentences and the references,
or the fixed reply, or the clarify question). The pipeline reads
them to understand a follow-up. They are kept in this process's memory only and never logged:
a restart forgets them, which is safe, because a question is then understood alone. A session
not seen for an hour is dropped, and so is the oldest session beyond the limit.
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque
from collections.abc import Mapping
from typing import Any

from vedic.answer.understand import Turn

MAX_TURNS = 3
IDLE_SECONDS = 3600.0
MAX_SESSIONS = 10_000


def answer_as_shown(body: Mapping[str, Any], clarify: str | None = None) -> str:
    """One turn's answer as the visitor saw it, for the next question to lean on (audit 2.3).

    `body` is the API's fold of the answer's events (vedic.api.shown). An answer with sentences
    gives them in order, each part's heading before its first sentence, then the references
    code built, in brackets. A partial answer, approved or not, starts with its partial notice:
    the understand step reads the first part of an earlier answer, so the notice is never the
    part that is cut. An answer with no sentence gives its fixed text, or the question asked
    back. A partial answer once kept its notice alone, and a follow-up about one of its points
    found nothing of them."""
    sentences = list(body.get("sentences") or [])
    fixed = body.get("fixed_text")
    if not sentences:
        return str(fixed or clarify or "")
    partial = "partial" in (body.get("decision"), body.get("original_decision"))
    headings = {part.get("number"): part.get("question") for part in body.get("parts") or []}
    pieces: list[str] = [fixed] if partial and fixed else []
    current = None
    for item in sentences:
        number = item.get("part")
        if number is not None and number != current and headings.get(number):
            pieces.append(headings[number])
        current = number
        pieces.append((item.get("sentence") or {}).get("text", ""))
    shown = [r.get("display") for r in body.get("references") or [] if r.get("display")]
    if shown:
        pieces.append("[" + "; ".join(shown) + "]")
    return " ".join(piece.strip() for piece in pieces if piece and piece.strip())


class SessionTurns:
    def __init__(self) -> None:
        self._sessions: OrderedDict[str, tuple[float, deque[Turn]]] = OrderedDict()
        self.now = time.monotonic  # a test may replace the clock

    def _drop_old(self) -> None:
        limit = self.now() - IDLE_SECONDS
        for session_id in [s for s, (seen, _) in self._sessions.items() if seen < limit]:
            del self._sessions[session_id]
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)

    def earlier(self, session_id: str) -> tuple[Turn, ...]:
        self._drop_old()
        found = self._sessions.get(session_id)
        return tuple(found[1]) if found else ()

    def remember(self, session_id: str, question: str, answer: str) -> None:
        turns = self._sessions.pop(session_id, (0.0, deque(maxlen=MAX_TURNS)))[1]
        turns.append(Turn(question=question, answer=answer))
        self._sessions[session_id] = (self.now(), turns)
        self._drop_old()
