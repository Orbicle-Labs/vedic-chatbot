"""The call log keeps every record when several processes append at once (30 Nov: two runs at
once overwrote one record, which the daily cap then could not count)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from vedic.llm import ledger

WRITER = """
import sys
from pathlib import Path
from vedic.llm import ledger
from vedic.llm.ledger import CallRecord

path, who, count = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
for n in range(count):
    ledger.append(
        CallRecord(
            ts="2026-11-30T09:00:00.000+00:00", day="2026-11-30", call_id=f"{who}-{n}",
            attempt=1, provider="anthropic", model="m", status="ok", cost_usd=0.001,
        ),
        path,
    )
"""


def test_four_processes_appending_at_once_lose_no_record(tmp_path: Path) -> None:
    path = tmp_path / "llm_calls.jsonl"
    script = tmp_path / "writer.py"
    script.write_text(WRITER, encoding="utf-8")
    each = 300
    writers = [
        subprocess.Popen([sys.executable, str(script), str(path), f"w{i}", str(each)])
        for i in range(4)
    ]
    for writer in writers:
        assert writer.wait(timeout=120) == 0
    records, broken = ledger.read(path)
    assert broken == 0
    assert len(records) == 4 * each
    assert len({r.call_id for r in records}) == 4 * each
