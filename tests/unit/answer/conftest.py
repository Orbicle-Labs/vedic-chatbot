"""An invented three-mantra library and a fake provider that answers by prompt.

Nothing here is library text: the mantras and commentary are made up for the tests.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

import pytest

from vedic.answer.pipeline import Services
from vedic.contracts import Mantra, Record, RecordField, Role, Work
from vedic.core.config import AppConfig, PipelineConfig, load_yaml
from vedic.library.read import MemoryLibrary
from vedic.llm import Gateway, MemoryCallLog, load_models_config
from vedic.llm.types import Generation, TextRequest, Usage
from vedic.search.indexes import Indexes, MantraInfo, NameEntry
from vedic.search.keyword import KeywordIndex

MANTRAS = {
    "rig/1/1/1": MantraInfo(
        "rig/1/1/1", "कमलं जलं सूर्यं प्रकाशम्", "कमलम् । जलम् ।", "सूर्यः", "कल्पितः", "गायत्री",
        "rig/1/1/1",
    ),
    "rig/1/1/2": MantraInfo(
        "rig/1/1/2", "नदीं पर्वतं वायुं गतिम्", "नदीम् । पर्वतम् ।", "वायुः", "कल्पितः", "त्रिष्टुप्",
        "rig/1/1/2",
    ),
    "atharva/1/1/1": MantraInfo(
        "atharva/1/1/1", "वृक्षं पुष्पं फलं बीजम्", "वृक्षम् । पुष्पम् ।", "सूर्यः", "अन्यः", "अनुष्टुप्",
        "atharva/1/1/1",
    ),
}  # fmt: skip

COMMENTARY = {
    "rig/1/1/1": [
        ("WorkOneEnglish", "en", "The lotus stands for purity. The sun gives light to all."),
        ("WorkTwoHindi", "hi", "कमल पवित्रता का प्रतीक है। सूर्य सबको प्रकाश देता है।"),
    ],
    "rig/1/1/2": [
        ("WorkOneEnglish", "en", "The river moves like the wind. Mountains stand still.")
    ],
    "atharva/1/1/1": [("WorkOneEnglish", "en", "The tree gives flowers, fruit and seed.")],
}

PROMPT_KEYS = {
    "plan": "You prepare a visitor's question",
    "select": "You choose which Vedic mantras",
    "write": "You answer a visitor's question",
    "verify": "You check one point",
    "approved_match": "You decide whether two questions",
    "judge": "You grade one answer",
}


def plan_reply(**overrides: object) -> str:
    plan: dict[str, object] = {
        "language": "en",
        "script": "Latn",
        "standalone_question": "What does the lotus stand for?",
        "hindi": "कमल किसका प्रतीक है?",
        "english": "What does the lotus stand for?",
        "queries": ["lotus purity", "कमल पवित्रता"],
        "mantra_ids": [],
        "out_of_scope": False,
        "unclear": False,
        "clarify_question": "",
        "broad": False,
        "wording": False,
    }
    plan.update(overrides)
    return json.dumps(plan, ensure_ascii=False)


@dataclass
class RoutedProvider:
    """Replies by role, recognised from the prompt. Each handler gets the request."""

    handlers: dict[str, Callable[[TextRequest], str]]
    name: str = "routed"
    calls: list[str] = field(default_factory=list)

    def _reply(self, request: TextRequest) -> str:
        for role, key in PROMPT_KEYS.items():
            if request.system.startswith(key):
                self.calls.append(role)
                return self.handlers[role](request)
        raise AssertionError("unknown prompt")

    def _generation(self, request: TextRequest, text: str) -> Generation:
        parsed = json.loads(text) if request.schema is not None else None
        return Generation(text, "end", Usage(10, 5), request.model_id, parsed=parsed)

    async def generate(self, request: TextRequest) -> Generation:
        return self._generation(request, self._reply(request))

    async def stream(self, request: TextRequest) -> AsyncIterator[str | Generation]:
        text = self._reply(request)
        for start in range(0, len(text), 7):
            yield text[start : start + 7]
        yield self._generation(request, text)


@pytest.fixture
def indexes() -> Indexes:
    ids = list(MANTRAS)
    docs = [
        "\n".join([MANTRAS[m].text, MANTRAS[m].pada, *(t for _, _, t in COMMENTARY[m])])
        for m in ids
    ]
    names = [
        NameEntry("devata", "सूर्यः", "sury", ("rig/1/1/1", "atharva/1/1/1")),
        NameEntry("devata", "वायुः", "vay", ("rig/1/1/2",)),
    ]
    return Indexes(
        fingerprint="test",
        mantra_docs=KeywordIndex.build(ids, docs),
        mantra_text=KeywordIndex.build(ids, [f"{MANTRAS[m].text}\n{MANTRAS[m].pada}" for m in ids]),
        mantras=dict(MANTRAS),
        names=names,
        words={"कमलम्": ["rig/1/1/1"]},
    )


@pytest.fixture
def library() -> MemoryLibrary:
    records = []
    for mantra_id, entries in COMMENTARY.items():
        for work_id, lang, body in entries:
            records.append(
                Record(
                    record_id=f"{work_id}|{mantra_id}|1",
                    work_id=work_id,
                    mantra_id=mantra_id,
                    lang=lang,
                    fields=(
                        RecordField(
                            field_no=1, role=Role.PURPORT, lang=lang, column="Purport", text=body
                        ),
                    ),
                )
            )
    mantras = [
        Mantra(mantra_id=m, veda=m.split("/")[0], ref=m.split("/", 1)[1], text=info.text)
        for m, info in MANTRAS.items()
    ]
    works = [
        Work(work_id="WorkOneEnglish", title="Work One", lang="en"),
        Work(work_id="WorkTwoHindi", title="Work Two", lang="hi"),
    ]
    return MemoryLibrary(mantras, works, records)


@pytest.fixture
def make_services(
    indexes: Indexes, library: MemoryLibrary
) -> Callable[..., tuple[Services, RoutedProvider, MemoryCallLog]]:
    def build(
        handlers: dict[str, Callable[[TextRequest], str]], *, stream_mode: str = "points"
    ) -> tuple[Services, RoutedProvider, MemoryCallLog]:
        provider = RoutedProvider(handlers)
        log = MemoryCallLog()
        gateway = Gateway.with_providers(
            load_models_config(), {"anthropic": provider, "google": provider}, call_log=log
        )
        app = load_yaml("app")
        app["stream"] = {"mode": stream_mode}
        services = Services(
            gateway=gateway,
            library=library,
            indexes=indexes,
            pipeline=PipelineConfig.model_validate(load_yaml("pipeline")),
            app=AppConfig.model_validate(app),
        )
        return services, provider, log

    return build
