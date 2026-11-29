"""The read stage: the kept mantras' commentary, as labelled passages for the writer.

Each record becomes a passage ``[P3]``; each of its sentences gets an id ``[P3.2]``. The
writer may cite only these ids, and code turns them back into exact stored text.

What goes in, and in what order, is set by ``read`` in ``config/pipeline.yaml``:
roles in ``role_order`` tier by tier, every mantra in each tier before the next tier, the
reply language's commentary first, until ``token_budget`` is spent. Word meanings and
prose order are given only when the question is about wording or names one mantra.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vedic.contracts import Record, Work
from vedic.core.config import ReadConfig
from vedic.core.text import sentence_spans

# Tokens per character, measured with Claude's tokenizer in the C2 benchmark.
TOKENS_PER_CHAR = {"en": 0.38, "hi": 0.732, "sa": 0.848}
DEFAULT_TOKENS_PER_CHAR = 0.85

_LANGUAGE_ORDER = {"hi": ("hi", "sa", "en"), "en": ("en", "hi", "sa"), "sa": ("sa", "hi", "en")}


@dataclass(frozen=True, slots=True)
class CitedSentence:
    label: str  # "P3.2"
    record_id: str
    work_id: str
    mantra_id: str
    field_no: int
    role: str
    lang: str
    position: int  # index among this field's sentences
    text: str


@dataclass(frozen=True, slots=True)
class Passage:
    label: str  # "P3"
    record: Record
    sentences: tuple[CitedSentence, ...]


@dataclass(frozen=True)
class ReadSet:
    mantra_ids: tuple[str, ...]
    passages: tuple[Passage, ...]
    by_label: Mapping[str, CitedSentence]
    field_sentences: Mapping[tuple[str, int], tuple[str, ...]]  # every sentence of a used field
    tokens: int
    budget_reached: bool

    @property
    def is_empty(self) -> bool:
        return not self.by_label


def estimate_tokens(text: str, lang: str) -> int:
    return int(len(text) * TOKENS_PER_CHAR.get(lang, DEFAULT_TOKENS_PER_CHAR)) + 1


def build_read_set(
    mantra_ids: Sequence[str],
    records: Mapping[str, Sequence[Record]],
    *,
    reply_language: str,
    wording: bool,
    config: ReadConfig,
) -> ReadSet:
    preferred = _LANGUAGE_ORDER.get(reply_language, _LANGUAGE_ORDER["en"])

    def record_order(record: Record) -> tuple[int, str]:
        rank = preferred.index(record.lang) if record.lang in preferred else len(preferred)
        return rank, record.record_id

    ordered = {m: sorted(records.get(m, ()), key=record_order) for m in mantra_ids}
    wording_roles = set(config.wording_roles)
    include_wording = wording or len(mantra_ids) == 1
    tiers = [r for r in config.role_order if include_wording or r not in wording_roles]

    split: dict[tuple[str, int], list[str]] = {}
    chosen: dict[tuple[str, int], int] = {}  # (record, field) -> sentences included
    used = 0
    full = False
    for role in tiers:
        for mantra_id in mantra_ids:
            for record in ordered[mantra_id]:
                for field in record.fields:
                    if field.role != role:
                        continue
                    key = (record.record_id, field.field_no)
                    parts = [field.text[a:b] for a, b in sentence_spans(field.text)]
                    split[key] = parts
                    for sentence in parts:
                        cost = estimate_tokens(sentence, field.lang)
                        if used + cost > config.token_budget:
                            full = True
                            break
                        used += cost
                        chosen[key] = chosen.get(key, 0) + 1

    passages: list[Passage] = []
    by_label: dict[str, CitedSentence] = {}
    field_sentences: dict[tuple[str, int], tuple[str, ...]] = {}
    for mantra_id in mantra_ids:
        for record in ordered[mantra_id]:
            fields = [f for f in record.fields if chosen.get((record.record_id, f.field_no))]
            if not fields:
                continue
            label = f"P{len(passages) + 1}"
            cited: list[CitedSentence] = []
            for field in fields:
                key = (record.record_id, field.field_no)
                field_sentences[key] = tuple(split[key])
                for position, sentence in enumerate(split[key][: chosen[key]]):
                    item = CitedSentence(
                        label=f"{label}.{len(cited) + 1}",
                        record_id=record.record_id,
                        work_id=record.work_id,
                        mantra_id=record.mantra_id,
                        field_no=field.field_no,
                        role=field.role.value,
                        lang=field.lang,
                        position=position,
                        text=sentence,
                    )
                    cited.append(item)
                    by_label[item.label] = item
            passages.append(Passage(label, record, tuple(cited)))
    return ReadSet(tuple(mantra_ids), tuple(passages), by_label, field_sentences, used, full)


def render_passages(
    read_set: ReadSet,
    *,
    works: Mapping[str, Work],
    reference: Mapping[str, str],
    mantra_text: Mapping[str, str],
) -> str:
    """The passages as the writer sees them. ``reference`` maps a mantra id to its display."""
    lines: list[str] = []
    current_mantra = None
    for passage in read_set.passages:
        record = passage.record
        if record.mantra_id != current_mantra:
            current_mantra = record.mantra_id
            lines.append(f"\n## Mantra {reference.get(current_mantra, current_mantra)}")
            if mantra_text.get(current_mantra):
                lines.append(f"Mantra text (not citable): {mantra_text[current_mantra]}")
        work = works.get(record.work_id)
        title = work.title if work else record.work_id
        lines.append(f"\n[{passage.label}] Commentary: {title} ({record.lang})")
        for sentence in passage.sentences:
            lines.append(f"[{sentence.label}] ({sentence.role}) {sentence.text}")
    return "\n".join(lines).strip()
