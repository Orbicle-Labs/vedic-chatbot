"""The pool at 40, 60 and 80 passages (#88, C4.1): how often the right mantra is still in it.

The selector's time follows the pool's size, so a smaller pool is faster. This measures the
ceiling the selector can reach at each size, with no model: the 360 regression questions as
typed, the mini library, the exact, keyword and Roman arms (no dense arm, no understand-step
forms). The pool is built in order and stops at its limit, so its first N passages are the
pool a limit of N would give. Same-text mantras count. Numbers only, to
../vedic-local/reports/b/pool_size_mini.json.

    uv run pytest tests/integration/search/test_pool_size_data.py -m data -s
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import Candidate, QuestionForms, Route, Understanding
from vedic.core.config import REPO_ROOT, get_settings
from vedic.search.build import exact_index, indexes_root
from vedic.search.exact import ExactMantraArm, MantraTextIndex
from vedic.search.keyword import KeywordPassageArm, KeywordRomanArm, load_indexes
from vedic.search.retriever import PipelineRetriever, RetrieverSettings
from vedic.search.store import DbPassageStore

pytestmark = pytest.mark.data

QUESTIONS = REPO_ROOT / "evals" / "sets" / "regression360.c2.jsonl"
SIZES = (20, 40, 60, 80)


def understanding(question: dict[str, Any]) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="hi" if question["q_lang"].startswith("hi") else "en",
        user_script="Latn",
        standalone_question=question["question"],
        forms=QuestionForms(original=question["question"]),
    )


def first_right(pool: list[Candidate], gold: str, index: MantraTextIndex) -> int | None:
    """The position (from 1) of the first passage of the right mantra, or None."""
    for position, candidate in enumerate(pool, start=1):
        mantra = candidate.passage.mantra_id
        if mantra == gold or index.same_text(mantra, gold):
            return position
    return None


def test_the_pool_at_40_60_and_80_passages_on_the_mini_library() -> None:
    keyword = load_indexes(indexes_root("mini"))
    if "roman" not in keyword:
        pytest.skip("no Roman copy: run uv run vedic index keyword --scope mini")
    index = exact_index("mini")
    arms: list[SearchArm] = [
        ExactMantraArm(index),
        KeywordPassageArm(keyword),
        KeywordRomanArm(keyword["roman"]),
    ]
    settings = RetrieverSettings.from_pipeline()
    assert settings.max_passages >= max(SIZES)
    retriever = PipelineRetriever(arms, DbPassageStore("mini"), settings)
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]

    async def run_all() -> list[tuple[str, int | None, int]]:
        found = []
        for question in questions:
            pool = await retriever.retrieve(understanding(question))
            found.append(
                (question["group"], first_right(pool, question["verse_id"], index), len(pool))
            )
        return found

    results = asyncio.run(run_all())
    groups = sorted({group for group, _, _ in results})

    def share(rows: list[tuple[str, int | None, int]], size: int) -> float:
        return round(sum(1 for _, at, _ in rows if at is not None and at <= size) / len(rows), 3)

    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "mini",
        "questions": len(results),
        "arms": [arm.name for arm in arms],
        "right_mantra_in_pool": {
            "all": {str(size): share(results, size) for size in SIZES},
            **{
                group: {
                    str(size): share([r for r in results if r[0] == group], size) for size in SIZES
                }
                for group in groups
            },
        },
        "pool_size_median": sorted(n for _, _, n in results)[len(results) // 2],
        "first_right_position_median": sorted(at for _, at, _ in results if at is not None)[
            len([r for r in results if r[1] is not None]) // 2
        ],
    }
    out = get_settings().local_dir / "reports" / "b" / "pool_size_mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
