"""The mini library's order rule, and the list in config/tables.yaml. IDs only, no text."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from vedic.library.mini import MINI_SIZE, mini_order, rank_key
from vedic.library.tables import load_tables

REGRESSION = Path(__file__).resolve().parents[3] / "evals" / "sets" / "regression360.jsonl"


def test_the_rank_key_is_c2s_seeded_hash() -> None:
    assert rank_key("rig/1/1/1") == "6ad08da1ca9a7cc4"
    expected = hashlib.sha256(b"7|sama/12").hexdigest()[:16]
    assert rank_key("sama/12") == expected


def test_within_a_veda_the_mantras_follow_their_rank_key() -> None:
    ids = [f"rig/1/1/{n}" for n in range(1, 30)]
    assert mini_order(ids) == sorted(ids, key=rank_key)


def test_the_vedas_are_interleaved_by_their_share() -> None:
    rig = [f"rig/1/1/{n}" for n in range(1, 7)]
    sama = ["sama/1", "sama/2"]
    order = mini_order(rig + sama)
    # sama's two mantras sit at shares 0.25 and 0.75; rig's six at 1/12, 3/12, ... 11/12
    shares = {m: (i + 0.5) / 6 for i, m in enumerate(sorted(rig, key=rank_key))}
    shares |= {m: (i + 0.5) / 2 for i, m in enumerate(sorted(sama, key=rank_key))}
    assert [shares[m] for m in order] == sorted(shares.values())
    assert sorted(order) == sorted(rig + sama)


def test_a_repeated_id_counts_once_and_the_input_order_does_not_matter() -> None:
    ids = ["yajur/1/1", "yajur/1/2", "atharva/1/1/1/1", "yajur/1/1"]
    assert mini_order(ids) == mini_order(list(reversed(ids)))
    assert len(mini_order(ids)) == 3


def test_the_config_holds_1012_distinct_mantras_spread_over_the_four_vedas() -> None:
    ids = load_tables().mini_library
    assert len(ids) == MINI_SIZE == len(set(ids))
    by_veda = Counter(mantra_id.split("/")[0] for mantra_id in ids)
    assert by_veda == {"rig": 524, "atharva": 297, "yajur": 98, "sama": 93}


def test_every_mantra_of_the_regression_set_is_in_the_mini_library() -> None:
    # Rows end at a line feed only: splitlines() also cuts at U+2028, which JSON leaves raw (#193).
    lines = REGRESSION.read_text(encoding="utf-8").split("\n")
    wanted = {json.loads(line)["mantra_id"] for line in lines if line.strip()}
    assert len(wanted) == 360
    assert wanted <= set(load_tables().mini_library)
