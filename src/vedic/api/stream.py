"""The event stream of POST /v1/ask: one server-sent event per pipeline event (ARCHITECTURE 6.5).

    event: sentence
    data: {"sentence": {...}}

The page sees ten kinds, and only what this module lets through:

    stage       the contracts' StageEvent: stage name, start or done, a message key
    mantra      the named mantras' line above the answer (#137, M1): each mantra's ID, its
                reference built by code (`display`) and its text exactly as stored. Sent once,
                after the understand stage and before anything else is shown
    clarify     a question and its choices
    sentence    one checked sentence with its citations, and the works it cites
    (an answer that ends in `error` after sentences: the page clears what it showed)
    references  the references code built, the related mantras, and the number of each
                cited passage, so the page puts the marker [n] after a sentence
    part        the deep path: a part's number and its question, before that part's
                sentences, once the Opus check is done
    passages    passages_only mode: the matching passages as they are stored, each with its
                reference built by code. The `done` that follows carries the fixed text
    list        a list answered by code (D-54, D-58): its kind, the total, each stored name
                with its count and its first mantras as references, and whether the list is
                complete (D-59). The `done` that follows carries the reply text
    done       request_id, decision, language, approved_answer_id and fixed_text (the fixed
                reply code chose for not found, out of scope, blocked or partial). An approved
                answer's adds original_decision, answered or partial, the decision it was
                approved with: a partial one's fixed_text is then its partial notice. A
                reply in another script than its language's usual one adds script, such as Latn
                for Hindi in Roman letters. Nothing else
    error       request_id and the safe text code chose, or else a safe message key. Never
                the error's text

The pipeline's audit record rides on its `done` and `error` events and never leaves the server.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

# The script a language is written in unless `done` says otherwise. Hindi typed in Roman
# letters is the case that matters: the page then tags the answer hi-Latn, not hi.
USUAL_SCRIPT = {
    "en": "Latn",
    "hi": "Deva",
    "sa": "Deva",
    "mr": "Deva",
    "ne": "Deva",
    "gu": "Gujr",
    "bn": "Beng",
    "pa": "Guru",
    "or": "Orya",
    "ta": "Taml",
    "te": "Telu",
    "kn": "Knda",
    "ml": "Mlym",
    "ur": "Arab",
}

Kind = Literal[
    "stage",
    "mantra",
    "clarify",
    "sentence",
    "part",
    "references",
    "passages",
    "list",
    "summary",
    "done",
    "error",
]
SAFE_ERROR_KEY = "error.generic"


class ClientEvent(BaseModel):
    """What the page receives. Also the line format of tests/fixtures/stream_invented.jsonl."""

    model_config = ConfigDict(frozen=True)

    event: Kind
    data: dict[str, Any]


def _dump(value: Any) -> Any:
    return value.model_dump(mode="json") if isinstance(value, BaseModel) else value


def client_event(event: Any, request_id: str) -> ClientEvent:
    """Turn one pipeline event into what the page may see."""
    kind = getattr(event, "kind", None)
    if kind == "stage":
        data = _dump(event.stage)
    elif kind == "mantra":
        # session C's MantraLine: mantra_id, display (built by code), text as stored (M1)
        data = {"mantras": [_dump(line) for line in event.mantras]}
    elif kind == "clarify":
        data = _dump(event.clarify)
    elif kind == "sentence":
        # works: the works the sentence cites, in order. The page starts a new commentator
        # block when they change.
        data = {"sentence": _dump(event.sentence), "works": list(getattr(event, "works", ()))}
    elif kind == "references":
        data = {
            "references": [_dump(reference) for reference in event.references],
            "related": [_dump(reference) for reference in event.related],
            "reference_numbers": dict(event.reference_numbers),
        }
    elif kind == "part":
        # session C's Part of the deep path: its number and its question
        data = _dump(event.part)
    elif kind == "passages":
        # session C's ShownPassage: the stored passage, shown whole, with its code-built reference
        data = {"passages": [_dump(p) for p in event.passages]}
    elif kind == "list":
        # session C's ShownList: kind, total, rows of {name, count, references}, complete
        data = _dump(event.listed)
    elif kind == "summary":
        # D-78: session C's summary on top, once, after the last sentence and before `done`.
        # Each sentence names the statements it rests on, from 1, in the order the page got
        # them; the page builds their reference marks from those statements (rule 5).
        data = {
            "request_id": request_id,
            "sentences": [
                {"text": line.text, "rests_on": list(line.rests_on)}
                for line in getattr(event, "summary", ())
            ],
        }
    elif kind == "done":
        answer = event.answer
        decision = event.decision or (answer.decision if answer is not None else None)
        data = {
            "request_id": request_id,
            "decision": str(decision) if decision is not None else None,
            "language": answer.language if answer is not None else None,
            "approved_answer_id": answer.approved_answer_id if answer is not None else None,
            "fixed_text": event.fixed_text,
        }
        original = getattr(event, "original_decision", None)
        if original is not None:  # an approved answer's own decision (audit 2.1)
            data["original_decision"] = str(original)
        script = getattr(event, "script", None)
        if script and script != USUAL_SCRIPT.get(str(data["language"])):
            data["script"] = script  # such as Latn for Hindi in Roman letters (audit 2.4)
    elif kind == "error":
        fixed = getattr(event, "fixed_text", None)
        data = {"request_id": request_id, "fixed_text": fixed}
        if fixed is None:
            data["message_key"] = SAFE_ERROR_KEY
    else:
        raise ValueError(f"unknown pipeline event kind {kind!r}")
    return ClientEvent(event=kind, data=data)


SUMMARY_PLANNED = "summary_planned"


def summary_planned(event: ClientEvent) -> ClientEvent:
    """D-78: the question's first `stage` event, marked so the page knows a summary MAY come on
    top: it then keeps the statements in their closed fold and types the summary first. Set
    only when the service's summary switch is on and the question may pay in normal mode, and
    never false: a `done` with no `summary` before it tells the page none came (an approved
    answer, a list, a fixed text, too few statements, or a late, failed or empty summary)."""
    return ClientEvent(event=event.event, data={**event.data, SUMMARY_PLANNED: True})


def blocked(request_id: str, language: str, script: str, fixed_text: str) -> ClientEvent:
    """The `done` of a question the API refused before the pipeline, such as one the injection
    filter withheld (#168): decision blocked and the fixed text, in the shape of every `done`."""
    data: dict[str, Any] = {
        "request_id": request_id,
        "decision": "blocked",
        "language": language,
        "approved_answer_id": None,
        "fixed_text": fixed_text,
    }
    if script != USUAL_SCRIPT.get(language):
        data["script"] = script
    return ClientEvent(event="done", data=data)


def safe_error(request_id: str) -> ClientEvent:
    """The API's own guard, for an error the pipeline did not catch."""
    data = {"request_id": request_id, "fixed_text": None, "message_key": SAFE_ERROR_KEY}
    return ClientEvent(event="error", data=data)


def sse(event: ClientEvent) -> str:
    """One server-sent event. JSON keeps the text on one line."""
    return f"event: {event.event}\ndata: {json.dumps(event.data, ensure_ascii=False)}\n\n"
