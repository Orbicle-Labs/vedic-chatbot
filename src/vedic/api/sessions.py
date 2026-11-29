"""The earlier turns of each session, for follow-up questions (session C's task C2.4).

The API keeps, by session ID, the last three turns: the question as typed, and the answer as
shown (the shown sentences, or the fixed reply, or the clarify question). The pipeline reads
them to understand a follow-up. They are kept in this process's memory only and never logged:
a restart forgets them, which is safe, because a question is then understood alone. A session
not seen for an hour is dropped, and so is the oldest session beyond the limit.
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque

from vedic.answer.understand import Turn

MAX_TURNS = 3
IDLE_SECONDS = 3600.0
MAX_SESSIONS = 10_000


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
