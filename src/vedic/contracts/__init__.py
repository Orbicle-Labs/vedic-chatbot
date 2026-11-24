"""Shared types and interfaces. Every session builds against these.

A change here travels in a pull request of its own, with the label `contracts`, that the other
developer approves, because it touches all four sessions.
"""

from vedic.contracts.interfaces import (
    Embedder,
    Retriever,
    SearchArm,
    Selector,
    Verifier,
    Writer,
)
from vedic.contracts.models import (
    Answer,
    Candidate,
    Citation,
    Clarify,
    Decision,
    Hit,
    Passage,
    QuestionForms,
    Reference,
    Route,
    Selection,
    Sentence,
    SentenceChecks,
    StageEvent,
    Support,
    Understanding,
)

__all__ = [
    "Answer",
    "Candidate",
    "Citation",
    "Clarify",
    "Decision",
    "Embedder",
    "Hit",
    "Passage",
    "QuestionForms",
    "Reference",
    "Retriever",
    "Route",
    "SearchArm",
    "Selection",
    "Selector",
    "Sentence",
    "SentenceChecks",
    "StageEvent",
    "Support",
    "Understanding",
    "Verifier",
    "Writer",
]
