"""Session C's pipeline on live services, for the API and the test runner (task D1.8).

    pipeline = await live_pipeline("mini")
    async for event in pipeline(question, request_id, earlier): ...

The services are built once, by session C's `build_services`: session B's retriever and
selector over session A's tables and B's indexes for the scope, the works table and the
library. They are reused for every question. The API wires the pipeline in at start when
`VEDIC_API_SCOPE` names a scope ("mini" or "full"), and answers 501 otherwise.
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any, get_args

from vedic.answer.pipeline import answer_question
from vedic.answer.services import build_services
from vedic.answer.understand import Turn
from vedic.db.lib_read import Scope

SCOPE_ENV = "VEDIC_API_SCOPE"
SCOPES: tuple[str, ...] = get_args(Scope)

LivePipeline = Callable[[str, str, Sequence[Turn]], AsyncIterator[Any]]


def scope_from(value: str) -> Scope:
    if value not in SCOPES:
        raise ValueError(f"{SCOPE_ENV} must be one of {', '.join(SCOPES)}, not {value!r}")
    return "mini" if value == "mini" else "full"


async def live_pipeline(scope: Scope, *, support_check: bool = True) -> LivePipeline:
    """`support_check=False` only for a measuring run, such as the one that gives check-v0 its
    points: session C's pipeline then makes no support call and shows every sentence that
    passed the code checks as not checked. The API always keeps the check."""
    services = await build_services(scope)
    if not support_check:
        services = dataclasses.replace(services, support_check=False)

    async def pipeline(
        question: str, request_id: str, earlier: Sequence[Turn] = ()
    ) -> AsyncIterator[Any]:
        async for event in answer_question(
            question, request_id=request_id, services=services, earlier=earlier
        ):
            yield event

    return pipeline
