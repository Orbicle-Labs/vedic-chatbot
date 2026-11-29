"""The topic list (task A2.3): Opus drafts 300 to 500 topics in two or three levels from the
subject lines of the commentaries. The scholars then edit the draft, and their edits become
version 1 in `config/taxonomy`.

The subject lines are the short headings that commentators wrote above a mantra (columns such
as विषय or Subject). There are tens of thousands, many alike, so the model reads a sample: the
most frequent distinct lines, then a fixed random share of the rest, each with its count.
The lines are library text: they go to the model, never into Git. The draft holds labels only.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict, Field

from vedic.core.text import search_key

PROMPT = ("topic_list", 1)
ROLE = "topic_list"
SEED = "a2.3"

# The subject columns of the searched works (Hindi, Sanskrit, English), as the column map
# names them.
SUBJECT_COLUMNS = (
    "विषय",
    "विषयः",
    "Subject",
    "Subject of the mantra",
    "Subject [विषय - स्वामी दयानन्द]",
)
TOP_LINES = 1500  # the most frequent distinct lines
RANDOM_LINES = 1500  # and a fixed random share of the others
MAX_LINE_CHARS = 160
MIN_TOPICS, MAX_TOPICS = 300, 500
MAX_LEVEL = 3


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^t\d{3}$")
    parent: str | None
    label_hi: str
    label_en: str
    label_roman: str


# What the model returns. A comment and not a docstring, so no description goes to the model.
class TopicListOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topics: list[Topic]


def sample_lines(lines: Iterable[str]) -> list[tuple[str, int]]:
    """The lines the model reads, each with how many records carry it: the `TOP_LINES` most
    frequent distinct lines, then `RANDOM_LINES` of the rest in a fixed order. Lines that
    differ only in case and spacing count as one; the most frequent spelling is shown."""
    counts: Counter[str] = Counter()
    shown: dict[str, Counter[str]] = {}
    for line in lines:
        text = " ".join(line.split())[:MAX_LINE_CHARS]
        if not text:
            continue
        key = search_key(text)
        counts[key] += 1
        shown.setdefault(key, Counter())[text] += 1
    ordered = sorted(counts, key=lambda key: (-counts[key], key))
    top, rest = ordered[:TOP_LINES], ordered[TOP_LINES:]
    rest = sorted(rest, key=lambda key: hashlib.sha256(f"{SEED}|{key}".encode()).hexdigest())
    chosen = top + rest[:RANDOM_LINES]
    return [(shown[key].most_common(1)[0][0], counts[key]) for key in chosen]


def user_message(sample: Sequence[tuple[str, int]], total_lines: int) -> str:
    """The changing part of the request: the sample, one line each, with its count."""
    head = (
        f"SUBJECT LINES: {len(sample):,} of the distinct subject lines, from {total_lines:,} "
        "records in all. Each line is a count, a tab, then the line."
    )
    return head + "\n\n" + "\n".join(f"{count}\t{line}" for line, count in sample)


def problems(output: TopicListOutput) -> list[str]:
    """What is wrong with a draft: its size, its IDs, its parents and its depth."""
    found: list[str] = []
    topics = output.topics
    if not MIN_TOPICS <= len(topics) <= MAX_TOPICS:
        found.append(f"{len(topics)} topics, not {MIN_TOPICS} to {MAX_TOPICS}")
    ids = [topic.id for topic in topics]
    if len(set(ids)) != len(ids):
        found.append("an ID is used twice")
    parent_of = {topic.id: topic.parent for topic in topics}
    for topic in topics:
        if topic.parent is not None and topic.parent not in parent_of:
            found.append(f"{topic.id}: its parent {topic.parent} is not in the list")
            continue
        depth, seen, node = 1, {topic.id}, topic.parent
        while node is not None and node in parent_of:
            depth += 1
            if node in seen or depth > MAX_LEVEL:
                found.append(f"{topic.id}: deeper than {MAX_LEVEL} levels, or a loop")
                break
            seen.add(node)
            node = parent_of[node]
        if not (topic.label_hi.strip() and topic.label_en.strip() and topic.label_roman.strip()):
            found.append(f"{topic.id}: a label is empty")
    return found
