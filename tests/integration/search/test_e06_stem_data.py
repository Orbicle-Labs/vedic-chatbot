"""Experiment E6: does light Hindi stemming help keyword search?

BUILD_PLAN section 5: "Does light Hindi stemming help? Keep if fused results rise by 0.02 or
more." On the mini library, the 360 regression questions as typed (no understand-step forms,
no dense arm). Mantra recall at 10, same-text counts. Base: the arms as on `main`, i.e.
`exact_mantra`, `kw_passage` and `kw_roman`, fused. With: the same, with `kw_passage`
searching a stemmed copy of the Devanagari index (`deva_stem`, built here in memory) with
stemmed question words. Numbers only, to ../vedic-local/reports/b/e06_stem_mini.json.

    uv run pytest tests/integration/search/test_e06_stem_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.contracts.models import Hit, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.db import lib_read
from vedic.search.build import exact_index, indexes_root
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.fusion import fuse_mantras
from vedic.search.keyword import (
    KeywordIndex,
    KeywordPassageArm,
    KeywordRomanArm,
    PassageRow,
    load_indexes,
)
from vedic.search.retriever import RetrieverSettings

pytestmark = pytest.mark.data

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
TOP = 10


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def right(ranked: list[str], gold: str, index: MantraTextIndex) -> bool:
    return any(m == gold or index.same_text(m, gold) for m in ranked[:TOP])


def mini_rows() -> Iterator[PassageRow]:
    for batch in lib_read.searched_passages("mini"):
        for row in batch:
            yield PassageRow(row.passage_id, row.mantra_id, row.lang, row.text)


def test_e06_light_hindi_stemming_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    stemmed = {**keyword, "deva_stem": KeywordIndex.build(mini_rows(), "deva_stem")}
    index = exact_index("mini")
    settings = RetrieverSettings.from_pipeline()
    exact, roman = ExactMantraArm(index), KeywordRomanArm(keyword["roman"])
    plain_kw, stem_kw = KeywordPassageArm(keyword), KeywordPassageArm(stemmed, stem=True)
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]

    async def hits(u: Understanding) -> tuple[list[Hit], list[Hit], list[Hit], list[Hit]]:
        k = settings.k
        found = await asyncio.gather(
            exact.search(u, k["exact_mantra"]),
            roman.search(u, k["kw_roman"]),
            plain_kw.search(u, k["kw_passage"]),
            stem_kw.search(u, k["kw_passage"]),
        )
        return found[0], found[1], found[2], found[3]

    rows: dict[str, dict[str, list[bool]]] = {}
    won: dict[str, int] = {}
    lost: dict[str, int] = {}
    for question in questions:
        e, r, plain, stem = asyncio.run(hits(understanding(question)))
        gold, group = question["verse_id"], question["group"]
        base = fuse_mantras(e + r + plain, settings.weights, top=TOP)
        with_stem = fuse_mantras(e + r + stem, settings.weights, top=TOP)
        b = right([m.mantra_id for m in base], gold, index)
        w = right([m.mantra_id for m in with_stem], gold, index)
        g = rows.setdefault(group, {"base": [], "with_stem": []})
        g["base"].append(b)
        g["with_stem"].append(w)
        won[group] = won.get(group, 0) + (w and not b)
        lost[group] = lost.get(group, 0) + (b and not w)

    def share(values: list[bool]) -> float:
        return round(sum(values) / len(values), 3)

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(questions),
        "deva_stem_documents": stemmed["deva_stem"].manifest["documents"],
        "by_group": {
            g: {
                "base": share(r_["base"]),
                "with_stem": share(r_["with_stem"]),
                "won": won[g],
                "lost": lost[g],
            }
            for g, r_ in sorted(rows.items())
        },
        "all": {
            arm: share([x for r_ in rows.values() for x in r_[arm]])
            for arm in ("base", "with_stem")
        },
        "won": sum(won.values()),
        "lost": sum(lost.values()),
    }
    out = get_settings().local_dir / "reports" / "b" / "e06_stem_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
