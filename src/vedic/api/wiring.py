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
from typing import Any, cast, get_args

import structlog

from vedic.answer.collect import DeepReading, DeepShow
from vedic.answer.paths import NamedAllocation
from vedic.answer.pipeline import (
    Attribution,
    GapRule,
    Mode,
    SelectorDoubt,
    SelectorFailurePolicy,
    UncheckedPolicy,
    answer_question,
)
from vedic.answer.services import build_services
from vedic.answer.understand import Turn
from vedic.db.lib_read import Scope
from vedic.guard import privacy
from vedic.search.family import FamilyScope, FamilySettings

log = structlog.get_logger("vedic.api")

SCOPE_ENV = "VEDIC_API_SCOPE"
SCOPES: tuple[str, ...] = get_args(Scope)

LivePipeline = Callable[[str, str, Sequence[Turn]], AsyncIterator[Any]]


def scope_from(value: str) -> Scope:
    if value not in SCOPES:
        raise ValueError(f"{SCOPE_ENV} must be one of {', '.join(SCOPES)}, not {value!r}")
    return "mini" if value == "mini" else "full"


FAMILIES = ("off", "record", "mantra")


def _word_dictionary(scope: Scope) -> Any:
    """Session C's dictionary over session A's word meanings for the scope (C2.5, 7661aab).
    Imported here, as the other measured settings are, so the API never loads it."""
    from vedic.answer.services import DbDictionary

    return DbDictionary(scope)


def family_for(choice: str, current: FamilySettings) -> FamilySettings:
    """D-56's family for a measuring run. `off`: the writer reads the selected passages only,
    because a limit of one character leaves no room for a brother. `record` and `mantra` keep
    config/pipeline.yaml's limit."""
    if choice not in FAMILIES:
        raise ValueError(f"family must be one of {', '.join(FAMILIES)}, not {choice!r}")
    if choice == "off":
        return FamilySettings(scope="record", max_chars=1)
    return FamilySettings(scope=cast(FamilyScope, choice), max_chars=current.max_chars)


# "mend": session C's attribution mend (e020c6a), session C's default since landing 99 (the
# lead's rule of 10 Dec, D's measure in docs/experiments/attribution-mend.md): an uncited
# sentence that names a work takes the next sentence's citations and gets its own support
# check. "check", the rule before it, stays for measured runs.
ATTRIBUTIONS = ("off", "check", "name_and_check", "mend")
# Session C's gap rules (f02fffb): any, or missing_only, a gap only for a part no document
# covers.
GAP_RULES: tuple[str, ...] = get_args(GapRule)
# Session C's selector doubt (ac14bd7): decline, or write from the passages the selector
# kept when it doubts it can answer, partial at most.
SELECTOR_DOUBTS: tuple[str, ...] = get_args(SelectorDoubt)
# Session C's named-mantra pool (audit 4.3): storage, the library's order and today's default,
# or balanced, a named commentator first and then every mantra and work in turn.
NAMED_ALLOCATIONS: tuple[str, ...] = get_args(NamedAllocation)
# What a selector whose call failed leads to (audit 3.3): write, today's default, sends the
# pool's first passages to the writer as answerable; partial marks the answer partial at most;
# decline declines with related mantras.
SELECTOR_FAILURES: tuple[str, ...] = get_args(SelectorFailurePolicy)
# How the deep path reads within its token limit (audit 6.3): rank, today's default, mantra by
# mantra in rank order; bounded, the limit shared across the plan's parts and across works.
DEEP_READINGS: tuple[str, ...] = get_args(DeepReading)
# How a deep answer is shown (M2): whole, today's default, or by_part, each part as its check
# is done.
DEEP_SHOWS: tuple[str, ...] = get_args(DeepShow)
# What happens to a sentence whose support check gave no verdict (audit 3.1): show, today's
# rule (D-57) and the default, or withhold.
UNCHECKED_POLICIES: tuple[str, ...] = get_args(UncheckedPolicy)
# Session B's pool settings for a measured run: max_passages (#102), add_twins and
# add_group_mantras (E4). Only the settings named change.
PoolChanges = dict[str, int | bool]
POOL_SETTINGS = ("max_passages", "add_twins", "add_group_mantras")


def retriever_with(retriever: Any, changes: PoolChanges) -> Any:
    """Session B's retriever over the same arms and store, with other pool settings."""
    unknown = set(changes) - set(POOL_SETTINGS)
    if unknown:
        raise ValueError(f"unknown pool settings: {', '.join(sorted(unknown))}")
    return retriever.with_settings(dataclasses.replace(retriever.settings, **changes))


async def live_pipeline(
    scope: Scope,
    *,
    support_check: bool = True,
    family: str | None = None,
    attribution: str | None = None,
    pool: PoolChanges | None = None,
    gap_rule: str | None = None,
    selector_doubt: str | None = None,
    select_prompt: int | None = None,
    understand_prompt: int | None = None,
    on_services: Callable[[Any], None] | None = None,
    approved: Any = None,
    named_allocation: str | None = None,
    selector_failure: str | None = None,
    deep_reading: str | None = None,
    deep_read_tokens: int | None = None,
    deep_show: str | None = None,
    unchecked_sentence: str | None = None,
    deadline_s: float | None = None,
    redact_contacts: bool | None = None,
    word_lookup: bool = False,
    write_prompt: int | None = None,
    request_check: bool = False,
    topics: str | None = None,
    find_quoted: bool = False,
    summary: bool = True,
) -> LivePipeline:
    """For measuring runs only; the API always takes the defaults. `support_check=False`, such
    as the run that gives check-v0 its points: session C's pipeline then makes no support call
    and shows every sentence that passed the code checks as not checked. `family`: off, record
    or mantra in place of config/pipeline.yaml's, for the D-56 measure. `attribution`: off,
    check, name_and_check or mend, session C's ways against a sentence that points to the wrong
    source (docs/experiments/attribution.md), for the lead's choice. `redact_contacts`: D-67's
    redaction at the start of session C's answer path; None reads config/app.yaml's
    privacy.redact_contacts (off since D-71), the setting the API's intake follows too.
    `summary=False`: D-78's summary on top is left out, as a measured run asks by default
    (vedic.evals.runner). It only ever turns the summary off: session C's build_services alone
    turns it on, and True keeps whatever that built."""
    services = await build_services(scope)
    if redact_contacts is None:
        redact_contacts = privacy.redact_contacts_on()
    if getattr(services, "redact_contacts", False) != redact_contacts:
        services = dataclasses.replace(services, redact_contacts=redact_contacts)
    # The service log names the search arms that were wired, so a start without the dense
    # arm shows in the log as plainly as in a measured run (#144).
    log.info("services_wired", scope=scope, arms=list(getattr(services, "arms", ())))
    if not support_check:
        services = dataclasses.replace(services, support_check=False)
    if not summary and getattr(services, "summary", None) is not None:
        # D-78: no summary on top. By name, so this holds before and after C's field lands.
        off: dict[str, Any] = {"summary": None}
        services = dataclasses.replace(services, **off)
    if family is not None:
        services = dataclasses.replace(services, family=family_for(family, services.family))
    if attribution is not None:
        if attribution not in ATTRIBUTIONS:
            raise ValueError(f"attribution must be one of {', '.join(ATTRIBUTIONS)}")
        services = dataclasses.replace(services, attribution=cast(Attribution, attribution))
    if gap_rule is not None:
        if gap_rule not in GAP_RULES:
            raise ValueError(f"gap rule must be one of {', '.join(GAP_RULES)}")
        services = dataclasses.replace(services, gap_rule=cast(GapRule, gap_rule))
    if selector_doubt is not None:
        if selector_doubt not in SELECTOR_DOUBTS:
            raise ValueError(f"selector doubt must be one of {', '.join(SELECTOR_DOUBTS)}")
        services = dataclasses.replace(services, selector_doubt=cast(SelectorDoubt, selector_doubt))
    if approved is not None:  # the API serves the committee's answers (D2.5)
        services = dataclasses.replace(services, approved=approved)
    if select_prompt is not None:  # a measured run with another select prompt (#174)
        from vedic.search.select import HaikuSelector  # session B's selector

        services = dataclasses.replace(services, selector=HaikuSelector(select_prompt))
    if understand_prompt is not None:  # a measured run with another understand prompt (#222)
        services = dataclasses.replace(
            services, understand_prompt=("understand", understand_prompt)
        )
    if named_allocation is not None:  # a measured run of the named-mantra pool (audit 4.3)
        if named_allocation not in NAMED_ALLOCATIONS:
            raise ValueError(f"named allocation must be one of {', '.join(NAMED_ALLOCATIONS)}")
        services = dataclasses.replace(
            services, named_allocation=cast(NamedAllocation, named_allocation)
        )
    if selector_failure is not None:  # a measured run of what a failed selector does (3.3)
        if selector_failure not in SELECTOR_FAILURES:
            raise ValueError(f"selector failure must be one of {', '.join(SELECTOR_FAILURES)}")
        services = dataclasses.replace(
            services, selector_failure=cast(SelectorFailurePolicy, selector_failure)
        )
    if unchecked_sentence is not None:  # a measured run of the release policy (audit 3.1)
        if unchecked_sentence not in UNCHECKED_POLICIES:
            raise ValueError(f"unchecked sentence must be one of {', '.join(UNCHECKED_POLICIES)}")
        services = dataclasses.replace(
            services, unchecked_sentence=cast(UncheckedPolicy, unchecked_sentence)
        )
    if deadline_s is not None:  # a measured run with a request-wide deadline (audit 6.4)
        if deadline_s <= 0:
            raise ValueError("the deadline must be above 0 seconds")
        services = dataclasses.replace(services, deadline_s=float(deadline_s))
    if word_lookup:  # a measured run of C2.5's word-meaning path; the API keeps it off
        services = dataclasses.replace(services, dictionary=_word_dictionary(scope))
    if write_prompt is not None:  # a measured run with another normal writer prompt (C4.2)
        services = dataclasses.replace(services, write_prompt=("write_normal", write_prompt))
    if request_check:  # a measured run with C's request check beside understand (#222)
        from vedic.answer.request_check import check_request

        services = dataclasses.replace(services, request_check=check_request)
    if topics is not None:  # a measured run of the deep planner's topic shortlist (#361)
        from vedic.answer.planner import whole_list

        try:
            shortlist = whole_list(topics)
        except Exception as error:  # A's reader: no such list, or one it cannot read
            raise ValueError(f"topic list {topics!r} cannot be read: {error}") from error
        setattr(shortlist, "topic_list", topics)  # noqa: B010 - for the run's manifest
        services = dataclasses.replace(services, topics=shortlist)
    if find_quoted:  # #382's route guard, named by a run; on in build_services since D-76
        from vedic.answer.services import db_quote_finder

        services = dataclasses.replace(services, find_quoted=db_quote_finder(scope))
    if deep_reading is not None or deep_read_tokens is not None or deep_show is not None:
        # A measured run of the deep path's reading (audit 6.3): rank, today's, or bounded,
        # and the token limit it reads within. Only the deep path's own settings change.
        if services.deep is None:
            raise ValueError("this service has no deep path: its reading cannot be set")
        changes: dict[str, Any] = {}
        if deep_reading is not None:
            if deep_reading not in DEEP_READINGS:
                raise ValueError(f"deep reading must be one of {', '.join(DEEP_READINGS)}")
            changes["reading"] = deep_reading
        if deep_read_tokens is not None:
            if deep_read_tokens <= 0:
                raise ValueError("the deep path's read tokens must be above 0")
            changes["max_read_tokens"] = deep_read_tokens
        if deep_show is not None:  # M2's paired run: whole against by_part
            if deep_show not in DEEP_SHOWS:
                raise ValueError(f"deep show must be one of {', '.join(DEEP_SHOWS)}")
            changes["show"] = deep_show
        services = dataclasses.replace(services, deep=services.deep.model_copy(update=changes))
    if pool:
        services = dataclasses.replace(services, retriever=retriever_with(services.retriever, pool))
    # Last, so the caller sees the services exactly as every question will use them: a measured
    # run records the arms and, in its manifest, every setting they ended up with.
    if on_services is not None:
        on_services(services)

    async def pipeline(
        question: str,
        request_id: str,
        earlier: Sequence[Turn] = (),
        mode: Mode = "normal",
        may_pay: bool = True,
        detailed: bool = False,
    ) -> AsyncIterator[Any]:
        async for event in answer_question(
            question,
            request_id=request_id,
            services=services,
            earlier=earlier,
            mode=mode,
            may_pay=may_pay,
            detailed=detailed,
        ):
            yield event

    return pipeline
