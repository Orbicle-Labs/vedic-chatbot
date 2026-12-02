"""The selector: Haiku reads the question and the pool and keeps up to 8 passages.

Ported from the C2 Haiku reranker (legacy/c2/B/rerank_models.py), which reached 96% of what
its candidate lists allowed. Prompt `prompts/select/v1.md`, output `prompts/select/schema.json`.

- The passages are numbered in pool order. The model returns numbers only. Code turns them
  into passage IDs, drops numbers out of range, repeats and `related` picks, and keeps at
  most 8. `can_answer` is false when no `answers` or `supports` pick survives.
- The question and each passage sit in their own tags, and the prompt says to treat them as
  text to judge, never as instructions, so a question cannot steer the selector (C on #33).
  Each passage tag carries its number and a header: its mantra, its work and its language
  (`vedic.search.embed.passage_title`), as C2 showed its header.
- A reply that does not fit the schema, a refusal or a cut-off reply is logged and comes back
  as a `SelectorFailure` (audit 3.3): the pool's first 8 passages in fusion order, as before,
  with what failed and the paid call that ended, so the pipeline can tell a failure from the
  model's own choice. Other gateway errors, such as the spend cap, are not caught: the
  pipeline gives the safe reply.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field

from vedic.contracts.models import Candidate, Passage, Selection, Understanding
from vedic.llm import BadOutput, CallEnded, complete_structured
from vedic.search.embed import passage_title

log = structlog.get_logger("vedic.search")

PROMPT = ("select", 1)
MAX_PICKS = 8


class Pick(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n: int
    label: Literal["answers", "supports", "related"]


class SelectorFailure(Selection):
    """The selector failed: its reply did not fit, was refused or was cut off (audit 3.3). It
    carries today's fallback, the pool's first passages marked answerable, so a caller that
    reads only a `Selection` behaves as before; the pipeline reads `failure` and decides by
    its `selector_failure` setting. Not the selector's doubt, which is a valid reply."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    failure: str  # BadOutput, Refused or Truncated
    # The paid call that gave no answer, for the record. Left out of a dump: it is an
    # exception, not data.
    ended: CallEnded | None = Field(default=None, exclude=True)


class SelectOut(BaseModel):
    """The model's reply, as in prompts/select/schema.json."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    picks: list[Pick]
    can_answer: bool
    missing: str | None


def escape(text: str) -> str:
    """`&`, `<`, `>` and `"` as entities, so no typed text can open or close a tag (A on #35)."""
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def user_message(question: str, passages: Sequence[Passage]) -> str:
    """The changing part of the request: the question and the numbered passages, each in its
    own tag, so the model reads them as text to judge and never as instructions (C on #33).
    The text inside the tags is escaped."""
    parts = [f"<question>\n{escape(question)}\n</question>", "<passages>"]
    for number, passage in enumerate(passages, 1):
        header = escape(f"{passage_title(passage.mantra_id, passage.work_id)} ({passage.lang})")
        text = escape(passage.text)
        parts.append(f'<passage n="{number}" header="{header}">\n{text}\n</passage>')
    parts.append("</passages>")
    return "\n\n".join(parts)


KEPT_LABELS = ("answers", "supports")  # a `related` pick does not answer, so it is left out


def picked_numbers(out: SelectOut, count: int) -> list[int]:
    """The 0-based positions of the `answers` and `supports` picks: in range, each once, in the
    model's order, at most 8. A `related` pick is left out (C on #33)."""
    chosen: list[int] = []
    for pick in out.picks:
        position = pick.n - 1
        if pick.label in KEPT_LABELS and 0 <= position < count and position not in chosen:
            chosen.append(position)
    return chosen[:MAX_PICKS]


class HaikuSelector:
    """The `Selector` contract, through the gateway's role `select`. `prompt_version` picks
    `prompts/select/v<N>.md`. The pipeline's `select.prompt_version` names the one in use; a
    measured run may build a selector with another (#170)."""

    def __init__(self, prompt_version: int = PROMPT[1]) -> None:
        self.prompt = (PROMPT[0], prompt_version)

    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        if not candidates:
            return Selection(passage_ids=[], can_answer=False, missing=None)
        passages = [candidate.passage for candidate in candidates]
        user = user_message(understanding.standalone_question, passages)
        try:
            out = (await complete_structured("select", self.prompt, user, SelectOut)).value
        except (BadOutput, CallEnded) as error:  # CallEnded: refused or cut off (#81)
            log.warning("selector_fallback", error=type(error).__name__, pool=len(passages))
            ids = [passage.passage_id for passage in passages[:MAX_PICKS]]
            return SelectorFailure(
                passage_ids=ids,
                can_answer=True,
                missing=None,
                failure=type(error).__name__,
                ended=error if isinstance(error, CallEnded) else None,
            )
        positions = picked_numbers(out, len(passages))
        return Selection(
            passage_ids=[passages[position].passage_id for position in positions],
            can_answer=out.can_answer and bool(positions),
            missing=out.missing,
        )
