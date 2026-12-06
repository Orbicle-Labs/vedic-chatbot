"""The answer as the page drew it (task D2.5), kept in ops.ask_log.shown.

The API folds the client events of one question into one dict, in the shapes the stream sends,
so the review screen can draw a reported answer with the chat page's own components, and the
committee can approve it as it was shown. Each sentence carries the number of the part it came
under, as the page's fold gives it: the last `part` event before it.

    sentences          [{"sentence": Sentence, "works": [...], "part": number | None}]
    references         [Reference], related [Reference], reference_numbers {passage_id: n}
    parts              [Part]
    passages           [ShownPassage], in passages-only mode
    listed             ShownList, for a list answer
    mantras            [MantraLine], the line above the answer for named mantras (M1)
    summary            [{"text", "rests_on": [n, ...]}], the summary on top (D-78), when shown
    decision, language, approved_answer_id, fixed_text, original_decision   from the done event

It holds library text (quotes and passages), so it lives in the database only, never in Git.
"""

from __future__ import annotations

from typing import Any

from vedic.api.stream import ClientEvent


class ShownAnswer:
    def __init__(self) -> None:
        self.sentences: list[dict[str, Any]] = []
        self.parts: list[dict[str, Any]] = []
        self.references: list[Any] = []
        self.related: list[Any] = []
        self.reference_numbers: dict[str, int] = {}
        self.passages: list[Any] = []
        self.listed: dict[str, Any] | None = None
        self.mantras: list[Any] = []
        self.summary: list[Any] = []
        self.done: dict[str, Any] = {}
        self._part: int | None = None

    def add(self, event: ClientEvent) -> None:
        data = event.data
        if event.event == "part":
            self.parts.append(data)
            number = data.get("number")
            self._part = number if isinstance(number, int) else None
        elif event.event == "sentence":
            self.sentences.append(
                {"sentence": data["sentence"], "works": data.get("works", []), "part": self._part}
            )
        elif event.event == "references":
            self.references = list(data.get("references", []))
            self.related = list(data.get("related", []))
            self.reference_numbers = dict(data.get("reference_numbers", {}))
        elif event.event == "passages":
            self.passages = list(data.get("passages", []))
        elif event.event == "list":
            self.listed = dict(data)
        elif event.event == "mantra":
            self.mantras = list(data.get("mantras", []))
        elif event.event == "summary":
            self.summary = list(data.get("sentences", []))
        elif event.event in ("done", "error"):
            self.done = {k: v for k, v in data.items() if k != "request_id"}

    def body(self) -> dict[str, Any]:
        return {
            "sentences": self.sentences,
            "parts": self.parts,
            "references": self.references,
            "related": self.related,
            "reference_numbers": self.reference_numbers,
            "passages": self.passages,
            "listed": self.listed,
            "mantras": self.mantras,  # the line above the answer, as shown (M1)
            # the summary on top (D-78), as shown; empty when none was. Its `rests_on` counts the
            # sentences above from 1, so the summary is read against them, never alone.
            "summary": self.summary,
            "decision": self.done.get("decision"),
            "language": self.done.get("language"),
            "approved_answer_id": self.done.get("approved_answer_id"),
            "fixed_text": self.done.get("fixed_text"),
            # an approved answer's own decision, answered or partial (audit 2.1), so an answer
            # reported and approved again keeps it
            "original_decision": self.done.get("original_decision"),
        }
