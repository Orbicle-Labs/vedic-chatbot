"""The live pipeline's wiring (task D1.8): session C's services are built once and every
question goes through `answer_question` with them; the API wires it in at start only when
VEDIC_API_SCOPE names a scope. C's and B's builders are stubbed: no database, no model."""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.answer.understand import PROMPT as UNDERSTAND_PROMPT
from vedic.api import app as api
from vedic.api import wiring


async def test_the_pipeline_uses_the_services_it_built_for_every_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[str] = []
    seen: list[tuple[str, str, Any, Sequence[Any]]] = []

    async def build(scope: str) -> str:
        built.append(scope)
        return f"services-{scope}"

    async def answer(
        question: str,
        *,
        request_id: str,
        services: Any,
        earlier: Sequence[Any],
        mode: str = "normal",
        **_: Any,
    ) -> AsyncIterator[str]:
        seen.append((question, request_id, services, earlier))
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    pipeline = await wiring.live_pipeline("mini")
    assert [e async for e in pipeline("q1?", "r1", ())] == ["done"]
    assert [e async for e in pipeline("q2?", "r2", ("turn",))] == ["done"]
    assert built == ["mini"]
    assert seen == [
        ("q1?", "r1", "services-mini", ()),
        ("q2?", "r2", "services-mini", ("turn",)),
    ]


@dataclasses.dataclass(frozen=True)
class InventedServices:
    support_check: bool = True
    gap_rule: str = "any"
    understand_prompt: tuple[str, int] = UNDERSTAND_PROMPT
    redact_contacts: bool = True  # the opposite of D-71's default, so the wiring must set it


async def test_a_measuring_run_sets_c_s_gap_rule_and_refuses_an_unknown_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []

    async def build(scope: str) -> InventedServices:
        return InventedServices()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.gap_rule)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    strict = await wiring.live_pipeline("mini", gap_rule="missing_only")
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in strict("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == ["missing_only", "any"]
    with pytest.raises(ValueError, match="gap rule must be one of any, missing_only"):
        await wiring.live_pipeline("mini", gap_rule="some")


async def test_a_measuring_run_may_send_another_understand_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #222: C's Services.understand_prompt; the API never names one, so it sends PROMPT.
    from vedic.answer.understand import PROMPT

    seen: list[tuple[str, int]] = []

    async def build(scope: str) -> InventedServices:
        return InventedServices()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.understand_prompt)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    measured = await wiring.live_pipeline("mini", understand_prompt=6)
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in measured("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == [("understand", 6), PROMPT]


async def test_a_measuring_run_sets_c_s_named_mantra_pool_and_refuses_an_unknown_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The audit's 4.3: storage is today's order and the default; a run may measure balanced.
    @dataclasses.dataclass(frozen=True)
    class Services:
        named_allocation: str = "storage"

    seen: list[str] = []

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.named_allocation)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    balanced = await wiring.live_pipeline("mini", named_allocation="balanced")
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in balanced("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == ["balanced", "storage"]
    with pytest.raises(ValueError, match="named allocation must be one of storage, balanced"):
        await wiring.live_pipeline("mini", named_allocation="fair")


async def test_a_measuring_run_sets_the_deep_path_s_reading_and_its_limit_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The audit's 6.3: rank is today's reading and the default; a run may measure bounded,
    # and a lower read limit, without touching config/pipeline.yaml.
    from vedic.answer.collect import DeepSettings

    @dataclasses.dataclass(frozen=True)
    class Services:
        deep: DeepSettings | None
        unchecked_sentence: str = "show"
        deadline_s: float | None = None

    seen: list[DeepSettings | None] = []
    policies: list[tuple[str, float | None]] = []

    async def build(scope: str) -> Services:
        return Services(deep=DeepSettings(max_mantras=7))

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.deep)
        policies.append((services.unchecked_sentence, services.deadline_s))
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    measured = await wiring.live_pipeline(
        "mini",
        deep_reading="bounded",
        deep_read_tokens=30_000,
        unchecked_sentence="withhold",
        deadline_s=30.0,
    )
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in measured("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen[0] == DeepSettings(max_mantras=7, reading="bounded", max_read_tokens=30_000)
    assert seen[1] == DeepSettings(max_mantras=7)  # rank, and the limit as it was
    # The release policy for an unchecked sentence (3.1) and the request's deadline (6.4): a
    # measured run names them, and every other run keeps D-57 and no deadline.
    assert policies == [("withhold", 30.0), ("show", None)]
    with pytest.raises(ValueError, match="unchecked sentence must be one of show, withhold"):
        await wiring.live_pipeline("mini", unchecked_sentence="hide")
    with pytest.raises(ValueError, match="deadline must be above 0"):
        await wiring.live_pipeline("mini", deadline_s=0)
    with pytest.raises(ValueError, match="deep reading must be one of rank, bounded"):
        await wiring.live_pipeline("mini", deep_reading="wide")
    with pytest.raises(ValueError, match="above 0"):
        await wiring.live_pipeline("mini", deep_read_tokens=-5)

    # M2: a measured run shows deep answers part by part; every other run shows them whole.
    shown = await wiring.live_pipeline("mini", deep_show="by_part")
    assert [e async for e in shown("q?", "r3", ())] == ["done"]
    assert seen[-1] == DeepSettings(max_mantras=7, show="by_part")
    with pytest.raises(ValueError, match="deep show must be one of whole, by_part"):
        await wiring.live_pipeline("mini", deep_show="parts")

    async def no_deep(scope: str) -> Services:
        return Services(deep=None)  # a service with no deep path

    monkeypatch.setattr(wiring, "build_services", no_deep)
    with pytest.raises(ValueError, match="no deep path"):
        await wiring.live_pipeline("mini", deep_reading="bounded")


async def test_the_service_log_names_the_wired_arms(monkeypatch: pytest.MonkeyPatch) -> None:
    from structlog.testing import capture_logs

    @dataclasses.dataclass(frozen=True)
    class Wired:
        arms: tuple[str, ...] = ("exact_mantra", "kw_passage")

    async def build(scope: str) -> Wired:
        return Wired()

    monkeypatch.setattr(wiring, "build_services", build)
    with capture_logs() as logs:
        await wiring.live_pipeline("full")
    [line] = [entry for entry in logs if entry["event"] == "services_wired"]
    assert line["scope"] == "full" and line["arms"] == ["exact_mantra", "kw_passage"]


async def test_a_measured_run_sees_the_services_it_built(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    async def build(scope: str) -> InventedServices:
        return InventedServices()

    monkeypatch.setattr(wiring, "build_services", build)
    await wiring.live_pipeline("mini", gap_rule="missing_only", on_services=seen.append)
    assert [s.gap_rule for s in seen] == ["missing_only"]  # after every change of the run


async def test_a_measuring_run_turns_the_support_check_off_on_its_own_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[bool] = []

    async def build(scope: str) -> InventedServices:
        return InventedServices()

    async def answer(
        question: str,
        *,
        request_id: str,
        services: Any,
        earlier: Sequence[Any],
        mode: str = "normal",
        **_: Any,
    ) -> AsyncIterator[str]:
        seen.append(services.support_check)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    off = await wiring.live_pipeline("mini", support_check=False)
    on = await wiring.live_pipeline("mini")
    assert [e async for e in off("q?", "r1", ())] == ["done"]
    assert [e async for e in on("q?", "r2", ())] == ["done"]
    assert seen == [False, True]


def test_a_measuring_run_may_read_without_the_family_or_with_a_wider_one() -> None:
    from vedic.search.family import FamilySettings

    configured = FamilySettings(scope="record", max_chars=16000)
    off = wiring.family_for("off", configured)
    assert off.max_chars == 1  # no brother fits: the selected passages only
    assert wiring.family_for("mantra", configured) == FamilySettings(
        scope="mantra", max_chars=16000
    )
    with pytest.raises(ValueError, match="off, record, mantra"):
        wiring.family_for("everyone", configured)


def test_a_scope_must_be_mini_or_full() -> None:
    assert wiring.scope_from("full") == "full"
    with pytest.raises(ValueError, match="mini, full"):
        wiring.scope_from("everything")


@pytest.fixture
def unwired() -> Any:
    saved = api.app.state.pipeline
    api.app.state.pipeline = None
    yield api.app
    api.app.state.pipeline = saved


def test_the_api_wires_the_pipeline_at_start_only_when_a_scope_is_named(
    unwired: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    stores: list[str] = []

    redacting: list[Any] = []

    async def fake(
        scope: str, approved: Any = None, on_services: Any = None, redact_contacts: Any = None
    ) -> str:
        asked.append(scope)
        stores.append(type(approved).__name__)
        redacting.append(redact_contacts)
        return "a live pipeline"

    monkeypatch.setattr(wiring, "live_pipeline", fake)
    monkeypatch.delenv(wiring.SCOPE_ENV, raising=False)
    with TestClient(unwired):
        assert unwired.state.pipeline is None
    monkeypatch.setenv(wiring.SCOPE_ENV, "mini")
    with TestClient(unwired):
        assert unwired.state.pipeline == "a live pipeline"
    assert asked == ["mini"]
    assert stores == ["DbApprovedStore"]  # the service serves the committee's answers (D2.5)
    # the answer path redacts exactly when the intake does: one setting, off since D-71
    assert redacting == [unwired.state.redact_contacts] == [False]


def test_a_measured_run_changes_only_the_named_pool_settings() -> None:
    @dataclasses.dataclass(frozen=True)
    class Settings:
        max_passages: int = 80
        add_twins: bool = False
        add_group_mantras: bool = False

    class Retriever:
        def __init__(self, settings: Settings) -> None:
            self.settings = settings

        def with_settings(self, settings: Settings) -> Retriever:
            return Retriever(settings)

    first = Retriever(Settings())
    copy = wiring.retriever_with(first, {"max_passages": 40})
    assert copy.settings == Settings(max_passages=40) and first.settings == Settings()
    with pytest.raises(ValueError, match="unknown pool settings"):
        wiring.retriever_with(first, {"top_mantras": 5})


async def test_the_answer_path_redacts_contacts_only_as_the_setting_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # D-71 reversed D-67: config/app.yaml's privacy.redact_contacts (off) sets C's
    # Services.redact_contacts; a caller may name it, as the API does from its own reading.
    from vedic.guard import privacy

    seen: list[Any] = []

    async def build(scope: str) -> InventedServices:
        return InventedServices()

    monkeypatch.setattr(wiring, "build_services", build)
    await wiring.live_pipeline("mini", on_services=seen.append)
    await wiring.live_pipeline("mini", redact_contacts=True, on_services=seen.append)
    monkeypatch.setattr(privacy, "redact_contacts_on", lambda: True)
    await wiring.live_pipeline("mini", on_services=seen.append)
    assert [s.redact_contacts for s in seen] == [False, True, True]


async def test_a_measuring_run_wires_c_s_word_lookup_only_when_it_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # C2.5: Services.dictionary stays None for the API and every other run; a run with the
    # lookup on gets session C's DbDictionary for its scope.
    from vedic.answer import services as answer_services

    @dataclasses.dataclass(frozen=True)
    class Services:
        dictionary: Any = None

    seen: list[Any] = []

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.dictionary)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    monkeypatch.setattr(answer_services, "DbDictionary", lambda scope: f"dictionary-{scope}")
    looked = await wiring.live_pipeline("mini", word_lookup=True)
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in looked("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == ["dictionary-mini", None]


async def test_a_measuring_run_sets_c_s_writer_prompt_only_when_it_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # C4.2: Services.write_prompt stays None for the API and every other run, so C's settings
    # choose the writer; a run that names a version gets write_normal at that version.
    @dataclasses.dataclass(frozen=True)
    class Services:
        write_prompt: tuple[str, int] | None = None

    seen: list[Any] = []

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.write_prompt)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    other = await wiring.live_pipeline("mini", write_prompt=6)
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in other("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == [("write_normal", 6), None]


async def test_a_measuring_run_gives_the_planner_a_topic_list_only_when_it_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #361: Services.topics stays C's `no_topics` for the API and every other run; a run that
    # names a list gets every topic of it, marked with the list for the run's manifest.
    from vedic.answer import planner

    @dataclasses.dataclass(frozen=True)
    class Services:
        topics: Any = planner.no_topics

    seen: list[Any] = []

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.topics)
        yield "done"

    def whole_list(version: str) -> Any:
        if version != "v1":
            raise FileNotFoundError(f"no topic list {version}.yaml")

        def shortlist(understanding: Any) -> list[Any]:
            return []

        return shortlist

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    monkeypatch.setattr(planner, "whole_list", whole_list)
    listed = await wiring.live_pipeline("mini", topics="v1")
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in listed("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen[0] is not planner.no_topics and seen[0].topic_list == "v1"
    assert seen[1] is planner.no_topics
    with pytest.raises(ValueError, match="topic list 'v9' cannot be read"):
        await wiring.live_pipeline("mini", topics="v9")


async def test_a_measuring_run_sets_c_s_request_check_only_when_it_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #222: Services.request_check stays None for the API and every other run until the lead's
    # word; a measuring run that asks gets C's check beside understand.
    from vedic.answer.request_check import check_request

    @dataclasses.dataclass(frozen=True)
    class Services:
        request_check: Any = None

    seen: list[Any] = []

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.request_check)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    checked = await wiring.live_pipeline("mini", request_check=True)
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in checked("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == [check_request, None]


async def test_a_measuring_run_sets_c_s_route_guard_only_when_it_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #382: a run that names the guard gets it over B's exact index of its own scope; a run that
    # does not keeps whatever build_services set (on since D-76, `no_quotes` in this fake).
    from vedic.answer import services as c_services
    from vedic.answer.quoted import no_quotes

    @dataclasses.dataclass(frozen=True)
    class Services:
        find_quoted: Any = no_quotes

    seen: list[Any] = []
    scopes: list[str] = []

    def finder(question: str) -> str | None:
        return None

    def db_quote_finder(scope: str) -> Any:
        scopes.append(scope)
        return finder

    async def build(scope: str) -> Services:
        return Services()

    async def answer(question: str, *, services: Any, **_: Any) -> AsyncIterator[str]:
        seen.append(services.find_quoted)
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    monkeypatch.setattr(c_services, "db_quote_finder", db_quote_finder)
    guarded = await wiring.live_pipeline("mini", find_quoted=True)
    usual = await wiring.live_pipeline("mini")
    assert [e async for e in guarded("q?", "r1", ())] == ["done"]
    assert [e async for e in usual("q?", "r2", ())] == ["done"]
    assert seen == [finder, no_quotes]
    assert scopes == ["mini"]  # built once, for the run that asked, over its own scope
