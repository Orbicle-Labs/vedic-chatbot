"""Pasted mantra text finds its own mantra: the failures of exact-v0's first run (#65) and a
fixed sample of the whole library. Mantra IDs and counts only; no text is printed.

    uv run pytest tests/integration/search/test_exact_cases_data.py -m data -s
"""

from __future__ import annotations

import hashlib

import pytest

from vedic.db import lib_read
from vedic.library.mantras import mantra_key
from vedic.search.build import exact_index
from vedic.search.exact import MantraTextIndex

pytestmark = pytest.mark.data

# From session D's first exact-v0 run (#65): plain text that found another mantra first, or none.
PLAIN = ["sama/215", "sama/757", "sama/1141", "sama/1875", "yajur/31/16", "atharva/13/4/1/5"]
PADA = ["sama/509", "sama/627", "atharva/5/10/1"]
SAMPLE = 2000


@pytest.fixture(scope="module")
def library() -> tuple[MantraTextIndex, dict[str, lib_read.LookupMantraRow]]:
    rows = {row.mantra_id: row for row in lib_read.mantras_for_lookup("full")}
    if not rows:
        pytest.skip("the library is not loaded")
    return exact_index("full"), rows


def first(index: MantraTextIndex, text: str) -> str | None:
    found = index.match_text(text)
    return found[0].mantra_id if found else None


def right_for_text(index: MantraTextIndex, found: str | None, gold: str) -> bool:
    return found is not None and (found == gold or index.same_text(found, gold))


def test_the_plain_text_failures_of_exact_v0_find_their_own_mantra(
    library: tuple[MantraTextIndex, dict[str, lib_read.LookupMantraRow]],
) -> None:
    index, rows = library
    wrong = [m for m in PLAIN if not right_for_text(index, first(index, rows[m].text), m)]
    assert wrong == []


def test_the_pada_failures_of_exact_v0_find_a_mantra_with_that_pada(
    library: tuple[MantraTextIndex, dict[str, lib_read.LookupMantraRow]],
) -> None:
    index, rows = library
    wrong = []
    for m in PADA:
        found = first(index, rows[m].pada)
        same_pada = found is not None and mantra_key(rows[found].pada) == mantra_key(rows[m].pada)
        if not (found == m or same_pada):
            wrong.append(m)
    assert wrong == []


def test_a_fixed_sample_of_pasted_mantras_finds_itself_first(
    library: tuple[MantraTextIndex, dict[str, lib_read.LookupMantraRow]],
) -> None:
    index, rows = library
    order = sorted(rows, key=lambda m: hashlib.sha256(f"b-exact|{m}".encode()).hexdigest())
    sample = order[:SAMPLE]
    right = sum(right_for_text(index, first(index, rows[m].text), m) for m in sample)
    share = right / len(sample)
    print(f"pasted plain text, {len(sample)} mantras: {right} right, share {share:.4f}")
    assert share >= 0.99
