"""Father and children (D-56): the writer reads the whole record of a selected passage.

Search and the selector work on passages of about 500 characters. A record (the father) is
one work's commentary on one mantra, and its passages are the children. A piece alone can miss
the sentence before or after it, so after the selector has picked, code adds the selected
passages' brothers before the writer reads:

- Family `record`: the other passages of the same record. The default.
- Family `mantra`: the record first, then every other commentator on the same mantra. It is
  there to be measured against `record`.

Brothers come nearest first, one ring at a time across all selected passages, so that every
selected passage gets its neighbours before any gets its far ones. A brother that does not fit
under the reading limit closes that side of its selected passage: nothing farther on that side
is added, so the writer never reads a far piece without the near ones. The selected passages
are always read, whatever the limit.

The writer then reads each family's passages in their library order, families in the order of
their first selected passage. Each passage stays its own document, so the citations, the
exact-quote check and the support check work as before.

The two settings live in session B's `config/pipeline.yaml`, as `family.scope` and
`family.max_chars` (agreed on #59). Until that block exists, the defaults below hold.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast, get_args

from vedic.contracts.models import Passage
from vedic.core.config import load_config

Family = Literal["record", "mantra"]
DEFAULT_FAMILY: Family = "record"
DEFAULT_MAX_CHARS = 16_000  # all the writer reads, the selected passages included


@dataclass(frozen=True)
class ReadSettings:
    """What the writer reads besides the selected passages."""

    family: Family = DEFAULT_FAMILY
    max_chars: int = DEFAULT_MAX_CHARS

    def __post_init__(self) -> None:
        if self.family not in get_args(Family):
            raise ValueError(f"family.scope must be one of {get_args(Family)}, not {self.family!r}")
        if self.max_chars <= 0:
            raise ValueError(f"family.max_chars must be above 0, not {self.max_chars}")

    @classmethod
    def from_pipeline(cls, pipeline: Mapping[str, Any] | None = None) -> ReadSettings:
        """The `family` block of config/pipeline.yaml, or the defaults where it says nothing."""
        config = load_config("pipeline") if pipeline is None else pipeline
        block = config.get("family") or {}
        return cls(
            family=cast(Family, block.get("scope", DEFAULT_FAMILY)),
            max_chars=int(block.get("max_chars", DEFAULT_MAX_CHARS)),
        )


def _groups(passages: Sequence[Passage], key: str) -> dict[str, list[Passage]]:
    """The passages by record or by mantra, each group in the order given."""
    groups: dict[str, list[Passage]] = {}
    for passage in passages:
        groups.setdefault(getattr(passage, key), []).append(passage)
    return groups


def _grow(
    seeds: Sequence[tuple[Sequence[Passage], int]], chosen: dict[str, Passage], room: int
) -> int:
    """Add the neighbours of each seed, ring by ring, while they fit into `room` characters.

    A seed is a family's passages and the place of a selected passage in it. Returns the room
    that is left."""
    open_sides = {(seed, side) for seed in range(len(seeds)) for side in (-1, 1)}
    ring = 1
    while open_sides:
        for seed, (members, at) in enumerate(seeds):
            for side in (-1, 1):
                if (seed, side) not in open_sides:
                    continue
                place = at + side * ring
                if not 0 <= place < len(members):
                    open_sides.discard((seed, side))
                    continue
                brother = members[place]
                if brother.passage_id in chosen:
                    continue  # read already: go on past it
                if len(brother.text) > room:
                    open_sides.discard((seed, side))  # no hole: nothing beyond it either
                    continue
                chosen[brother.passage_id] = brother
                room -= len(brother.text)
        ring += 1
    return room


def _seeds(
    selected: Sequence[Passage], groups: Mapping[str, Sequence[Passage]], key: str
) -> list[tuple[Sequence[Passage], int]]:
    seeds: list[tuple[Sequence[Passage], int]] = []
    for passage in selected:
        members = groups.get(getattr(passage, key), ())
        places = [i for i, m in enumerate(members) if m.passage_id == passage.passage_id]
        if places:
            seeds.append((members, places[0]))
    return seeds


def with_family(
    selected: Sequence[Passage],
    library: Sequence[Passage],
    *,
    family: Family = DEFAULT_FAMILY,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> list[Passage]:
    """The passages the writer reads: the selected ones and their brothers within the limit.

    `library` holds the selected passages' mantras' passages in work, record and passage
    order, as session A's `searched_passages_for_mantras` returns them. A selected passage
    that is not in it is read alone."""
    selected = list({p.passage_id: p for p in selected}.values())
    chosen: dict[str, Passage] = {p.passage_id: p for p in selected}
    room = max_chars - sum(len(p.text) for p in selected)
    records = _groups(library, "record_id")
    room = _grow(_seeds(selected, records, "record_id"), chosen, room)
    mantras = _groups(library, "mantra_id")
    if family == "mantra":
        _grow(_seeds(selected, mantras, "mantra_id"), chosen, room)

    # Families in the order of their first selected passage, each in library order.
    key = "record_id" if family == "record" else "mantra_id"
    groups = records if family == "record" else mantras
    read: list[Passage] = []
    seen: set[str] = set()
    for passage in selected:
        group = getattr(passage, key)
        if group in seen:
            continue
        seen.add(group)
        members = [m for m in groups.get(group, ()) if m.passage_id in chosen]
        in_group = {m.passage_id for m in members}
        # A selected passage missing from the library is read alone, in its place.
        alone = [p for p in selected if getattr(p, key) == group and p.passage_id not in in_group]
        read.extend([*members, *alone])
    return read
