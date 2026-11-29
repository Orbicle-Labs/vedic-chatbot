"""The mini library's mantras: C2's test corpus, chosen by C2's own order rule (task A1.6).

C2 ordered the mantras with `verse_order` in `legacy/c2/common/chunk.py`, ported here unchanged:
within each Veda the mantras are ranked by `sha256("7|" + mantra_id)` (first 16 hex
characters), and the four Vedas are interleaved by `(rank + 0.5) / mantras in that Veda`.
C2 then took mantras in that order until 10,000 bge-m3 chunks, which is the first 1,012
(DATA_SCOPE section 6). The tokenizer decides only where the cut falls, and the cut is known,
so the list needs no tokenizer.

The eligible mantras are those with a Hindi, Sanskrit or English passage: all 20,380 in the
export. The list itself lives in `config/tables.yaml` as `mini_library`; a data test checks
that it equals `mini_order(eligible)[:MINI_SIZE]`. Session D rebuilt it on #34.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

SEED = "7"
MINI_SIZE = 1012


def rank_key(mantra_id: str) -> str:
    """C2's `h(f"{SEED}|{verse_id}")`: the first 16 hex characters of the SHA-256."""
    return hashlib.sha256(f"{SEED}|{mantra_id}".encode()).hexdigest()[:16]


def mini_order(mantra_ids: Iterable[str]) -> list[str]:
    """Every mantra in C2's order: hash rank within its Veda, the Vedas interleaved evenly."""
    by_veda: dict[str, list[str]] = {}
    for mantra_id in sorted(set(mantra_ids)):
        by_veda.setdefault(mantra_id.split("/")[0], []).append(mantra_id)
    keyed: list[tuple[float, str, str]] = []
    for ids in by_veda.values():
        ranked = sorted(ids, key=rank_key)
        count = len(ranked)
        keyed += [((i + 0.5) / count, rank_key(m), m) for i, m in enumerate(ranked)]
    return [mantra_id for _, _, mantra_id in sorted(keyed)]
