"""Theme retrieval (B3.1) on the mini library's real study cards. Runs where the card store is:
the Answer laptop. Prints counts only, never card or library text.

    uv run pytest tests/integration/search/test_themes_data.py -m data -s
"""

from __future__ import annotations

import time

import pytest

from vedic.knowledge import cards_run
from vedic.search.themes import topic_finder

pytestmark = pytest.mark.data


def test_the_mini_library_s_tags_give_each_topic_its_mantras_once() -> None:
    if not (cards_run.store_dir() / "cards.jsonl").is_file():
        pytest.skip("no card store on this laptop: the cards live on the Answer laptop (#139)")
    started = time.perf_counter()
    finder = topic_finder("mini")
    built = time.perf_counter() - started
    assert finder.tagged > 0, "the card store is there, but no card names a topic of the list"

    sizes = {topic: len(finder([topic])) for topic in finder.topics}
    used = [topic for topic, size in sizes.items() if size]
    every = finder(finder.topics)
    assert len(every) == len(set(every)) == finder.tagged

    started = time.perf_counter()
    for topic in used:
        finder([topic])
    per_topic_ms = 1000 * (time.perf_counter() - started) / len(used)
    print(
        f"\nB3.1 on mini: {finder.tagged} tagged mantras, {len(used)} of {len(finder.topics)} "
        f"topics used, largest {max(sizes.values())}, built in {built:.1f} s, "
        f"{per_topic_ms:.2f} ms a topic"
    )
