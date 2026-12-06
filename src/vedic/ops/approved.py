"""The committee's answers (task D2.5): qa.approved_answers, qa.review_log, and the review of
reported answers in ops.ask_log and ops.feedback. Only session D's code writes these tables.

    DbApprovedStore        session C's `ApprovedStore`: `exact(key, language)` with no call,
                           `nearest(vector, k)` by cosine over the approved answers
    list_items, get_item   the review screen's lists and items, in X's shapes (#101)
    approve, retire        the committee's two decisions, each written to qa.review_log
    add_draft              an answer waiting for a decision, such as a theme draft, stored once
                           for its source request (#402, rule 10)
    draft_for, asked_before  whether a request already has a row here, or an audit row
    numbers                the page of numbers (X4.1): questions, cost, stages, decisions

An approved answer keeps its question twice (session C, D-62): `question` is the standalone
form, which the usual match embeds with C's `question_text`; `question_key` is C's `exact_key`
of the question as typed, and empty for an answer approved from a follow-up, which the exact
match never serves. `language` is the reply language C compares with the user's.

The tables hold library text (the answers and their quotes), so they stay in the database.
Logs carry IDs, counts and the reviewer's label only.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import statistics
import time
import unicodedata
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import sqlalchemy as sa
import structlog
from sqlalchemy.dialects import postgresql

from vedic.core.database import get_engine
from vedic.ops.audit import ask_log, feedback, spend_daily

log = structlog.get_logger("vedic.ops")

qa = sa.MetaData(schema="qa")
JSONB = postgresql.JSONB

approved_answers = sa.Table(
    "approved_answers",
    qa,
    sa.Column("approved_answer_id", sa.Text, primary_key=True),
    sa.Column("status", sa.Text),
    sa.Column("source", sa.Text),
    sa.Column("source_request_id", sa.Text),
    sa.Column("question", sa.Text),
    sa.Column("question_key", sa.Text),
    sa.Column("language", sa.Text),
    sa.Column("decision", sa.Text),
    sa.Column("answer", JSONB),
    sa.Column("vector", postgresql.ARRAY(sa.REAL)),
    sa.Column("created", sa.DateTime(timezone=True)),
    sa.Column("decided", sa.DateTime(timezone=True)),
)

review_log = sa.Table(
    "review_log",
    qa,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("ts", sa.DateTime(timezone=True)),
    sa.Column("item_id", sa.Text),
    sa.Column("approved_answer_id", sa.Text),
    sa.Column("action", sa.Text),
    sa.Column("reviewer", sa.Text),
    sa.Column("note", sa.Text),
)

Kind = Literal["draft", "reported", "approved", "retired"]
KINDS: tuple[Kind, ...] = ("draft", "reported", "approved", "retired")
MAX_PAGE = 50
TOP_MIN_COUNT = 3
TOP_QUESTIONS = 20
ANSWERED = ("answered", "approved")
# A decline whose writer's paid call was cut off or refused (session C's calls_ended, "write.")
# is a fault, not the library holding no answer: the numbers page keeps it out of the share of
# declines (X on #203) and names it on its own in the decisions.
WRITER_CUT_OFF = "writer_cut_off"


class ReviewError(Exception):
    """A refusal the API maps to its message key: not_found (404), wrong_status (409), or
    unservable (409): an answer that cannot be served whole is not approved, and `why` is
    `servable()`'s code, such as sentence_uncited or unreadable:KeyError (audit 2.1)."""

    def __init__(
        self, key: Literal["not_found", "wrong_status", "unservable"], why: str = ""
    ) -> None:
        super().__init__(key)
        self.key = key
        self.why = why  # for the log only: IDs and states, never text


# ---------------------------------------------------------------- the answer in X's shapes


def review_sentences(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The shown sentences as the review screen reads them: text, part, works, citations."""
    out = []
    for item in answer.get("sentences") or []:
        sentence = item.get("sentence") or {}
        out.append(
            {
                "text": sentence.get("text", ""),
                "part": item.get("part"),
                "works": list(item.get("works") or []),
                "citations": [
                    {"passage_id": c.get("passage_id"), "cited_text": c.get("cited_text")}
                    for c in sentence.get("citations") or []
                ],
            }
        )
    return out


def cited_passages(
    answer: Mapping[str, Any],
    read: Callable[[Sequence[str]], Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Each numbered passage, whole as stored, with its reference: for the committee only."""
    numbers: Mapping[str, int] = answer.get("reference_numbers") or {}
    references = list(answer.get("references") or [])
    if not numbers:
        return []
    if read is None:
        from vedic.db.lib_read import passages_by_ids  # session A's read, read only

        read = passages_by_ids
    found = read(list(numbers))
    out = []
    for passage_id, number in sorted(numbers.items(), key=lambda pair: pair[1]):
        row = found.get(passage_id)
        if row is None or not 1 <= number <= len(references):
            continue
        out.append(
            {"passage_id": passage_id, "reference": references[number - 1], "text": row.text}
        )
    return out


SHOWN_DECISIONS = ("answered", "partial")  # what an approved answer was shown as


def original_decision(decision: str | None, answer: Mapping[str, Any]) -> str | None:
    """The decision an answer was shown with, answered or partial. An answer that was itself
    served as approved carries it in its shown body (audit 2.1); else it is not known."""
    if decision in SHOWN_DECISIONS:
        return decision
    kept = answer.get("original_decision")
    return kept if kept in SHOWN_DECISIONS else None


def approved_answer(row: Mapping[str, Any]) -> Any:
    """A stored approved answer as session C's `ApprovedAnswer`, with everything the page drew
    (audit 2.1): each citation's number, each sentence's part, the parts, the decision it was
    shown with, its partial notice and its mantra line. Raises on a row it cannot read;
    `DbApprovedStore` then leaves the row out."""
    from vedic.answer.approved import ApprovedAnswer  # session C's model

    answer = row["answer"] or {}
    items = list(answer.get("sentences") or [])
    decision = original_decision(row.get("decision"), answer)
    parts = tuple(item.get("part") for item in items)
    return ApprovedAnswer(
        approved_answer_id=row["approved_answer_id"],
        question=row["question"],
        language=row["language"],
        sentences=tuple(item["sentence"] for item in items),
        references=tuple(answer.get("references") or []),
        related=tuple(answer.get("related") or []),
        reference_numbers=dict(answer.get("reference_numbers") or {}),
        sentence_parts=parts if any(part is not None for part in parts) else (),
        parts=tuple(answer.get("parts") or []),
        decision=decision,
        notice=answer.get("fixed_text") if decision == "partial" else None,
        # the named mantras' line the page drew above it (M1), served again first; none on a
        # row stored before M1
        mantras=tuple(answer.get("mantras") or []),
    )


def servable(row: Mapping[str, Any]) -> tuple[Any, str | None]:
    """The approved answer of a row and None, or None and why it cannot be served whole: a row
    that cannot be read, or one that lost its numbers, its parts or its decision. Such a row is
    not served (the question takes the mode's own way) and the review screen names it."""
    from vedic.answer.approved import unservable  # session C's rule

    try:
        answer = approved_answer(row)
    except (KeyError, TypeError, ValueError) as error:  # pydantic's errors are ValueErrors
        return None, f"unreadable:{type(error).__name__}"
    why = unservable(answer)
    return (None, why) if why is not None else (answer, None)


# ---------------------------------------------------------------- session C's store


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class DbApprovedStore:
    """Session C's `ApprovedStore` over qa.approved_answers. The approved answers are few,
    so `nearest` compares the question's vector with each of them; their vectors are read
    again at most once in `cache_s` seconds. `exact` reads the table each time and returns
    None on a miss; a database error rises, and C's pipeline then answers the normal way."""

    def __init__(self, engine: sa.Engine | None = None, cache_s: float = 60.0) -> None:
        self._engine = engine
        self._cache_s = cache_s
        self._at: float | None = None
        self._rows: list[dict[str, Any]] = []
        self._named: set[str] = set()  # unservable rows logged since the last read of the table
        # (language, script) of each answer that would be served, for the rows read last (6.2)
        self._kinds: set[tuple[str, str]] = set()
        self._kinds_of: list[dict[str, Any]] | None = None

    def _connect(self) -> sa.Connection:
        return (self._engine or get_engine()).connect()

    def _approved(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._at is None or now - self._at >= self._cache_s:
            stmt = sa.select(approved_answers).where(
                approved_answers.c.status == "approved", approved_answers.c.vector.is_not(None)
            )
            with self._connect() as conn:
                self._rows = [dict(row._mapping) for row in conn.execute(stmt)]
            self._at = now
            self._named = set()
        return self._rows

    def forget(self) -> None:
        """Read the approved answers again at the next nearest match: the review routes call
        it after a decision, so a retired answer stops being served at once (C on #165)."""
        self._at = None
        self._named = set()

    def _served(self, row: Mapping[str, Any]) -> Any:
        """The row's answer, or None when it cannot be served whole (audit 2.1). The log names
        the answer and why, never its text, once for each read of the table, not on every
        question that meets it."""
        answer, why = servable(row)
        answer_id = str(row.get("approved_answer_id"))
        if why is not None and answer_id not in self._named:
            self._named.add(answer_id)
            log.warning("approved_unservable", approved_answer_id=answer_id, why=why)
        return answer

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[Any, float]]:
        """The k closest approved answers that can be served whole. Rows are read closest
        first, and no further than the k-th whole one."""
        rows = await asyncio.to_thread(self._approved)
        scored = sorted(
            ((row, cosine(vector, row["vector"])) for row in rows),
            key=lambda pair: -pair[1],
        )
        found: list[tuple[Any, float]] = []
        for row, score in scored:
            if len(found) >= k:
                break
            answer = self._served(row)
            if answer is not None:
                found.append((answer, score))
        return found

    async def has_servable(self, language: str, script: str | None) -> bool:
        """Whether an approved answer could be served in this language (and script, if given)
        by the usual match, read from the cached rows: with none, C's match makes no embedding
        (audit 6.2). Only an answer served whole counts."""
        kinds = await asyncio.to_thread(self._servable_kinds)
        return any(lang == language and script in (None, written) for lang, written in kinds)

    def _servable_kinds(self) -> set[tuple[str, str]]:
        from vedic.answer.approved import answer_script  # session C's rule

        rows = self._approved()
        if self._kinds_of is not rows:  # the table was read again
            served = (self._served(row) for row in rows)
            self._kinds = {(a.language, answer_script(a)) for a in served if a is not None}
            self._kinds_of = rows
        return self._kinds

    async def exact(self, key: str, language: str) -> Any:
        def read() -> dict[str, Any] | None:
            stmt = sa.select(approved_answers).where(
                approved_answers.c.status == "approved",
                approved_answers.c.question_key == key,
                approved_answers.c.language == language,
            )
            with self._connect() as conn:
                row = conn.execute(stmt).first()
            return dict(row._mapping) if row is not None else None

        row = await asyncio.to_thread(read)
        return self._served(row) if row is not None else None

    def _all_approved(self) -> list[dict[str, Any]]:
        """Every approved answer, the exact-only ones (no vector) too."""
        stmt = sa.select(approved_answers).where(approved_answers.c.status == "approved")
        with self._connect() as conn:
            return [dict(row._mapping) for row in conn.execute(stmt)]

    def identity(self) -> dict[str, Any]:
        """Which approved answers this store would serve, for a run's manifest (1.1): how many,
        and a short hash over their IDs and approval times, sorted. No text. Never raises."""
        try:
            rows = self._all_approved()
            served = sorted(
                f"{row['approved_answer_id']}|{_iso(row.get('decided'))}"
                for row in rows
                if servable(row)[1] is None
            )
        except Exception as error:  # the database is down: say so, do not stop the run
            return {"answers": None, "sha": None, "error": type(error).__name__}
        sha = hashlib.sha256("\n".join(served).encode("utf-8")).hexdigest()[:12]
        return {"answers": len(served), "sha": sha}


# ---------------------------------------------------------------- the review


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value else None


def _open_reports(conn: sa.Connection, request_ids: Sequence[str]) -> dict[str, int]:
    if not request_ids:
        return {}
    stmt = (
        sa.select(feedback.c.request_id, sa.func.count())
        .where(feedback.c.request_id.in_(list(request_ids)), feedback.c.handled_at.is_(None))
        .group_by(feedback.c.request_id)
    )
    return {rid: int(n) for rid, n in conn.execute(stmt)}


def _summary_of_answer(row: Mapping[str, Any], reports: int) -> dict[str, Any]:
    return {
        "id": row["approved_answer_id"],
        "kind": row["status"],
        "question": row["question"],
        "language": row["language"],
        "decision": row["decision"],
        "created_at": _iso(row["created"]),
        "reports": reports,
        "status": row["status"],
        "has_answer": True,
        # why an approved answer is not served, so the committee can retire it (audit 2.1)
        "unservable": servable(row)[1] if row["status"] == "approved" else None,
    }


def list_items(
    kind: str, limit: int = MAX_PAGE, cursor: str | None = None, *, engine: sa.Engine | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """One page of one kind, newest first. The cursor is the offset, as text."""
    if kind not in KINDS:
        raise ValueError("unknown kind")
    limit = max(1, min(MAX_PAGE, limit))
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    with (engine or get_engine()).connect() as conn:
        if kind == "reported":
            open_ = (
                sa.select(feedback.c.request_id)
                .where(feedback.c.handled_at.is_(None))
                .distinct()
                .scalar_subquery()
            )
            stmt = (
                sa.select(ask_log)
                .where(ask_log.c.request_id.in_(open_))
                .order_by(ask_log.c.ts.desc(), ask_log.c.request_id)
                .offset(offset)
                .limit(limit + 1)
            )
            rows = [dict(row._mapping) for row in conn.execute(stmt)]
            counts = _open_reports(conn, [r["request_id"] for r in rows[:limit]])
            items = [
                {
                    "id": r["request_id"],
                    "kind": "reported",
                    "question": r["question"],
                    "language": r["language"],
                    "decision": r["decision"],
                    "created_at": _iso(r["ts"]),
                    "reports": counts.get(r["request_id"], 0),
                    "status": "reported",
                    "has_answer": r.get("shown") is not None,
                }
                for r in rows[:limit]
            ]
        else:
            stmt = (
                sa.select(approved_answers)
                .where(approved_answers.c.status == kind)
                .order_by(approved_answers.c.created.desc(), approved_answers.c.approved_answer_id)
                .offset(offset)
                .limit(limit + 1)
            )
            rows = [dict(row._mapping) for row in conn.execute(stmt)]
            sources = [r["source_request_id"] for r in rows[:limit] if r["source_request_id"]]
            counts = _open_reports(conn, sources)
            items = [
                _summary_of_answer(r, counts.get(r["source_request_id"] or "", 0))
                for r in rows[:limit]
            ]
    following = str(offset + limit) if len(rows) > limit else None
    return items, following


def _history(conn: sa.Connection, ids: Sequence[str]) -> list[dict[str, Any]]:
    stmt = (
        sa.select(review_log)
        .where(
            sa.or_(review_log.c.item_id.in_(list(ids)), review_log.c.approved_answer_id.in_(ids))
        )
        .order_by(review_log.c.ts, review_log.c.id)
    )
    return [
        {"action": r.action, "by": r.reviewer, "at": _iso(r.ts), "note": r.note}
        for r in conn.execute(stmt)
    ]


def _reports(conn: sa.Connection, request_id: str | None) -> list[dict[str, Any]]:
    if not request_id:
        return []
    stmt = sa.select(feedback).where(feedback.c.request_id == request_id).order_by(feedback.c.ts)
    return [{"kind": r.kind, "note": r.note, "created_at": _iso(r.ts)} for r in conn.execute(stmt)]


def _detail(
    base: dict[str, Any],
    answer: Mapping[str, Any],
    reports: list[dict[str, Any]],
    history: list[dict[str, Any]],
    read: Callable[[Sequence[str]], Mapping[str, Any]] | None,
) -> dict[str, Any]:
    return {
        **base,
        "parts": list(answer.get("parts") or []),
        "sentences": review_sentences(answer),
        "references": list(answer.get("references") or []),
        "reference_numbers": dict(answer.get("reference_numbers") or {}),
        "passages": cited_passages(answer, read),
        "related": list(answer.get("related") or []),
        # the fixed reply a visitor saw, such as "not found", when no sentence was shown (X)
        "fixed_text": answer.get("fixed_text"),
        # the named mantras' line the visitor saw above the answer (M1), so the committee
        # approves what is later served (X)
        "mantras": list(answer.get("mantras") or []),
        # the summary the visitor saw on top (D-78), each sentence with the statements it
        # rests on, from 1. Shown to the committee only: an approved answer is served with
        # none (D-78), so approving keeps the statements and never the summary.
        "summary": list(answer.get("summary") or []),
        "reports": reports,
        "history": history,
    }


def get_item(
    item_id: str,
    *,
    engine: sa.Engine | None = None,
    read: Callable[[Sequence[str]], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """One item with its answer, its cited passages, its reports and its history."""
    with (engine or get_engine()).connect() as conn:
        row = conn.execute(
            sa.select(approved_answers).where(approved_answers.c.approved_answer_id == item_id)
        ).first()
        if row is not None:
            stored = dict(row._mapping)
            source = stored["source_request_id"]
            base = {
                "id": item_id,
                "kind": stored["status"],
                "status": stored["status"],
                "question": stored["question"],
                "language": stored["language"],
                "decision": stored["decision"],
                "created_at": _iso(stored["created"]),
                "approved_answer_id": item_id if stored["status"] != "draft" else None,
                "unservable": servable(stored)[1] if stored["status"] == "approved" else None,
            }
            ids = [item_id, *([source] if source else [])]
            return _detail(
                base, stored["answer"] or {}, _reports(conn, source), _history(conn, ids), read
            )
        asked = conn.execute(sa.select(ask_log).where(ask_log.c.request_id == item_id)).first()
        if asked is None:
            raise ReviewError("not_found")
        r = dict(asked._mapping)
        reports = _reports(conn, item_id)
        if not reports:
            raise ReviewError("not_found", "no report on this answer")
        history = _history(conn, [item_id])
        status, approved_id = _reported_status(conn, item_id, history)
    base = {
        "id": item_id,
        "kind": "reported",
        "status": status,
        "question": r["question"],
        "language": r["language"],
        "decision": r["decision"],
        "created_at": _iso(r["ts"]),
        "approved_answer_id": approved_id,
    }
    return _detail(base, r.get("shown") or {}, reports, history, read)


def _reported_status(
    conn: sa.Connection, request_id: str, history: list[dict[str, Any]]
) -> tuple[str, str | None]:
    """A reported answer is `reported` while a report is open; then as the committee decided."""
    if _open_reports(conn, [request_id]).get(request_id):
        return "reported", None
    stmt = (
        sa.select(review_log.c.action, review_log.c.approved_answer_id)
        .where(review_log.c.item_id == request_id)
        .order_by(review_log.c.ts.desc(), review_log.c.id.desc())
    )
    last = conn.execute(stmt).first()
    if last is None:
        return "reported", None
    return ("approved" if last.action == "approved" else "retired"), last.approved_answer_id


def _log(
    conn: sa.Connection,
    item_id: str,
    action: str,
    reviewer: str,
    note: str | None,
    answer_id: str | None,
) -> None:
    conn.execute(
        sa.insert(review_log).values(
            item_id=item_id,
            approved_answer_id=answer_id,
            action=action,
            reviewer=reviewer,
            note=note,
        )
    )


def _handle_reports(conn: sa.Connection, request_id: str, reviewer: str) -> None:
    conn.execute(
        sa.update(feedback)
        .where(feedback.c.request_id == request_id, feedback.c.handled_at.is_(None))
        .values(handled_at=sa.func.now(), handled_by=reviewer, status="handled")
    )


Embed = Callable[[str], Any]  # the standalone question -> its vector, or None


def approve(
    item_id: str,
    reviewer: str,
    note: str | None = None,
    *,
    embed_question: Embed | None = None,
    engine: sa.Engine | None = None,
) -> str:
    """Approve a draft, or store a reported answer as a new approved answer. Returns the
    approved answer's ID. `embed_question` gives the standalone question's vector for the
    usual match, also for a draft stored without one; without it the answer is served on the
    exact match only."""
    db = engine or get_engine()
    with db.begin() as conn:
        row = conn.execute(
            sa.select(approved_answers)
            .where(approved_answers.c.approved_answer_id == item_id)
            .with_for_update()
        ).first()
        if row is not None:
            if row.status != "draft":
                raise ReviewError("wrong_status", f"answer is {row.status}")
            _, why = servable(dict(row._mapping))
            if why is not None:  # it could not be served whole: approving it would change nothing
                raise ReviewError("unservable", why)
            if row.vector is None and embed_question is not None:
                # A draft stored without a vector, such as a theme draft (#402), gets one now, as
                # a reported answer does, so it is served on the usual match, not only the exact.
                vector = embed_question(row.question)
                if vector is not None:
                    conn.execute(
                        sa.update(approved_answers)
                        .where(approved_answers.c.approved_answer_id == item_id)
                        .values(vector=list(vector))
                    )
            _set_status(conn, item_id, "approved")
            _log(conn, item_id, "approved", reviewer, note, item_id)
            return item_id
        asked = conn.execute(sa.select(ask_log).where(ask_log.c.request_id == item_id)).first()
        if asked is None:
            raise ReviewError("not_found")
        r = dict(asked._mapping)
        if not _open_reports(conn, [item_id]).get(item_id):
            raise ReviewError("wrong_status", "no open report")
    values = approved_values(r, embed_question=embed_question)
    new_id = uuid.uuid4().hex
    with db.begin() as conn:
        _insert(conn, new_id, **values)
        _handle_reports(conn, item_id, reviewer)
        _log(conn, item_id, "approved", reviewer, note, new_id)
    return new_id


def approved_values(asked: Mapping[str, Any], *, embed_question: Embed | None) -> dict[str, Any]:
    """The approved answer's row, from a reported answer's ask-log row: the answer as the page
    drew it, whole, and the decision it was shown with (audit 2.1). Refused before any
    embedding when the answer cannot be served whole, such as a sentence with no citation or a
    citation with no reference number: approving it would serve nothing."""
    shown = asked.get("shown")
    if not shown or not shown.get("sentences"):
        raise ReviewError("wrong_status", "no shown answer kept")
    record = asked.get("record") or {}
    typed = asked["question"]
    standalone = record.get("standalone_question") or typed
    values: dict[str, Any] = {
        "status": "approved",
        "source": "reported",
        "source_request_id": asked["request_id"],
        "question": standalone,
        # C (D-62): the exact match keys the question as typed and skips follow-ups.
        "question_key": None if asked.get("earlier") else _exact_key(typed),
        "language": asked["language"] or shown.get("language") or "",
        "decision": original_decision(asked.get("decision"), shown),
        # D-78: an approved answer is served with no summary, so its row keeps none; the ask-log
        # row keeps the summary the visitor saw
        "answer": {key: value for key, value in shown.items() if key != "summary"},
    }
    _, why = servable({"approved_answer_id": asked["request_id"], **values})
    if why is not None:
        raise ReviewError("unservable", why)
    values["vector"] = embed_question(standalone) if embed_question is not None else None
    return values


def _exact_key(question: str) -> str:
    from vedic.answer.approved import exact_key  # session C's key, D-62

    return exact_key(question)


def _set_status(conn: sa.Connection, answer_id: str, status: str) -> None:
    try:
        conn.execute(
            sa.update(approved_answers)
            .where(approved_answers.c.approved_answer_id == answer_id)
            .values(status=status, decided=sa.func.now())
        )
    except sa.exc.IntegrityError as error:  # another approved answer holds the same key
        raise ReviewError("wrong_status", "an approved answer has the same question") from error


def _insert(conn: sa.Connection, answer_id: str, **values: Any) -> None:
    try:
        conn.execute(
            sa.insert(approved_answers).values(
                approved_answer_id=answer_id,
                decided=sa.func.now() if values.get("status") != "draft" else None,
                **values,
            )
        )
    except sa.exc.IntegrityError as error:
        raise ReviewError("wrong_status", "an approved answer has the same question") from error


def retire(item_id: str, reviewer: str, reason: str, *, engine: sa.Engine | None = None) -> None:
    """Retire an approved answer, turn a draft down, or close a reported answer's reports.
    A reported answer that was served from an approved answer retires that answer too."""
    with (engine or get_engine()).begin() as conn:
        row = conn.execute(
            sa.select(approved_answers)
            .where(approved_answers.c.approved_answer_id == item_id)
            .with_for_update()
        ).first()
        if row is not None:
            if row.status == "retired":
                raise ReviewError("wrong_status", "answer is retired")
            _set_status(conn, item_id, "retired")
            _log(conn, item_id, "retired", reviewer, reason, item_id)
            return
        asked = conn.execute(sa.select(ask_log).where(ask_log.c.request_id == item_id)).first()
        if asked is None:
            raise ReviewError("not_found")
        if not _open_reports(conn, [item_id]).get(item_id):
            raise ReviewError("wrong_status", "no open report")
        served = (asked.shown or {}).get("approved_answer_id")
        _handle_reports(conn, item_id, reviewer)
        _log(conn, item_id, "retired", reviewer, reason, served)
        if served:
            current = conn.execute(
                sa.select(approved_answers.c.status).where(
                    approved_answers.c.approved_answer_id == served
                )
            ).scalar()
            if current == "approved":
                _set_status(conn, served, "retired")
                _log(conn, served, "retired", reviewer, reason, served)


def add_draft(
    question: str,
    language: str,
    answer: Mapping[str, Any],
    *,
    typed: str | None = None,
    vector: Sequence[float] | None = None,
    source_request_id: str | None = None,
    engine: sa.Engine | None = None,
) -> str:
    """An answer waiting for the committee, such as a theme draft, in the shown shape
    (`ShownAnswer.body()`). Returns the draft's ID.

    It must carry the whole shape (every sentence cited, reference_numbers, parts and a
    decision, answered or partial), or it is refused here with `ReviewError("unservable")`,
    before any write: approve() would refuse it too (audit 2.1).

    `source_request_id` is the request the answer came from, whose audit row it shares, such as
    a theme draft's `gen-themes-<key>` (#402, rule 10). A second call with the same ID stores
    nothing and returns the first row's ID, whatever the committee decided on it."""
    values = draft_values(
        question,
        language,
        answer,
        question_key=_exact_key(typed) if typed else None,
        vector=vector,
        source_request_id=source_request_id,
    )
    answer_id, _ = store_draft(values, engine=engine)
    return answer_id


def draft_values(
    question: str,
    language: str,
    answer: Mapping[str, Any],
    *,
    question_key: str | None,
    vector: Sequence[float] | None = None,
    source_request_id: str | None = None,
) -> dict[str, Any]:
    """A draft's row, or `ReviewError("unservable", why)` for an answer the committee could not
    approve: one not shown as answered or partial (an answer served as approved is no new
    draft), or one that cannot be served whole."""
    decision = answer.get("decision")
    if decision not in SHOWN_DECISIONS:
        raise ReviewError("unservable", "decision_not_answered_or_partial")
    values: dict[str, Any] = {
        "status": "draft",
        "source": "draft",
        "source_request_id": source_request_id,
        "question": question,
        "question_key": question_key,
        "language": language,
        "decision": decision,
        "answer": dict(answer),
        "vector": list(vector) if vector is not None else None,
    }
    _, why = servable({"approved_answer_id": source_request_id or "draft", **values})
    if why is not None:
        raise ReviewError("unservable", why)
    return values


def store_draft(values: Mapping[str, Any], *, engine: sa.Engine | None = None) -> tuple[str, bool]:
    """Write a draft's row from `draft_values`. Returns its ID and whether it is new: a row with
    the same `source_request_id` is kept as it is, in any status. The lock on that ID makes two
    writers of the same draft wait for each other, so neither stores it twice."""
    source = values.get("source_request_id")
    with (engine or get_engine()).begin() as conn:
        if source:
            conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext(source))))
            found = _draft_for(conn, source)
            if found is not None:
                return found, False
        new_id = uuid.uuid4().hex
        _insert(conn, new_id, **values)
    return new_id, True


def _draft_for(conn: sa.Connection, source_request_id: str) -> str | None:
    stmt = (
        sa.select(approved_answers.c.approved_answer_id)
        .where(approved_answers.c.source_request_id == source_request_id)
        .order_by(approved_answers.c.created, approved_answers.c.approved_answer_id)
        .limit(1)
    )
    found = conn.execute(stmt).scalar()
    return str(found) if found is not None else None


def draft_for(source_request_id: str, *, engine: sa.Engine | None = None) -> str | None:
    """The ID of the row that came from this request, in any status, or None (#402, rule 10).
    A draft the committee turned down is found too, so a second run does not bring it back."""
    with (engine or get_engine()).connect() as conn:
        return _draft_for(conn, source_request_id)


def asked_before(request_id: str, *, engine: sa.Engine | None = None) -> str | None:
    """The decision of this request's audit row in ops.ask_log, or None if it was never asked
    (#402, rule 10). A decline or a cut-off was paid for too, so a theme run skips its key.
    A row with no decision gives "unknown"."""
    stmt = sa.select(ask_log.c.decision).where(ask_log.c.request_id == request_id)
    with (engine or get_engine()).connect() as conn:
        row = conn.execute(stmt).first()
    if row is None:
        return None
    return str(row.decision) if row.decision else "unknown"


# ---------------------------------------------------------------- the numbers (X4.1)


def question_key(text: str) -> str:
    """For the most-asked list: NFC, case folded, spaces joined."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _p(values: Sequence[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _writer_cut(record: Mapping[str, Any]) -> bool:
    ended = record.get("calls_ended") or {}
    return any(str(key).startswith("write.") for key in ended)


def summarise_numbers(
    asked: Sequence[Mapping[str, Any]],
    spend: Mapping[date, float],
    days: int,
    today: date,
) -> dict[str, Any]:
    """The page of numbers from the window's ask-log rows (ts, question, decision, record)."""
    first = today - timedelta(days=days - 1)
    per_day: dict[date, Counter[str]] = {first + timedelta(days=i): Counter() for i in range(days)}
    stages: dict[str, list[int]] = defaultdict(list)
    decisions: Counter[str] = Counter()
    questions: dict[str, Counter[str]] = defaultdict(Counter)
    for row in asked:
        day = row["ts"].astimezone(UTC).date()
        if day not in per_day:
            continue
        decision = row.get("decision") or "other"
        if decision == "declined" and _writer_cut(row.get("record") or {}):
            decision = WRITER_CUT_OFF  # counted under "other" for the day
        bucket = (
            "answered"
            if decision in ANSWERED
            else decision
            if decision in ("partial", "declined")
            else "other"
        )
        per_day[day]["questions"] += 1
        per_day[day][bucket] += 1
        decisions[decision] += 1
        for stage, ms in ((row.get("record") or {}).get("stage_ms") or {}).items():
            stages[stage].append(int(ms))
        text = row.get("question") or ""
        questions[question_key(text)][text] += 1
    total = sum(decisions.values())
    top = sorted(
        ((sum(forms.values()), forms.most_common(1)[0][0]) for forms in questions.values()),
        key=lambda pair: (-pair[0], pair[1]),
    )
    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "days": days,
        "per_day": [
            {
                "date": day.isoformat(),
                "questions": c["questions"],
                "usd": round(spend.get(day, 0.0), 4),
                "declined": c["declined"],
                "answered": c["answered"],
                "partial": c["partial"],
                "other": c["other"],
            }
            for day, c in sorted(per_day.items())
        ],
        "stage_ms": [
            {"stage": stage, "count": len(v), "p50": int(statistics.median(v)), "p90": _p(v, 0.9)}
            for stage, v in sorted(stages.items())
        ],
        "decisions": [
            {"decision": d, "count": n, "share": round(n / total, 3) if total else 0.0}
            for d, n in decisions.most_common()
        ],
        "top_questions": {
            "min_count": TOP_MIN_COUNT,
            "items": [
                {"question": text, "count": n}
                for n, text in top[:TOP_QUESTIONS]
                if n >= TOP_MIN_COUNT
            ],
        },
    }


def numbers(days: int, *, engine: sa.Engine | None = None) -> dict[str, Any]:
    today = datetime.now(UTC).date()
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time(), tzinfo=UTC)
    with (engine or get_engine()).connect() as conn:
        asked = [
            dict(row._mapping)
            for row in conn.execute(
                sa.select(
                    ask_log.c.ts, ask_log.c.question, ask_log.c.decision, ask_log.c.record
                ).where(ask_log.c.ts >= since)
            )
        ]
        spend: dict[date, float] = defaultdict(float)
        for day, usd in conn.execute(
            sa.select(spend_daily.c.day, spend_daily.c.cost_usd).where(
                spend_daily.c.day >= since.date()
            )
        ):
            spend[day] += float(usd or 0)
    return summarise_numbers(asked, spend, days, today)
