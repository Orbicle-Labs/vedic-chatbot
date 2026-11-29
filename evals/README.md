# Evals

Session D owns this folder. See `docs/EVALUATION.md` for how we measure.

| Path | Holds | Notes |
|---|---|---|
| `sets/regression360.c2.jsonl` | The 360 questions from the C2 benchmark | Written by AI. Each row has `record_id`, `verse_id`, `verse_group` and character positions, so the answer can be scored by record and by mantra. Task D0.3 maps them to the new tables |
| `sets/regression360.jsonl` | The same 360 questions on the new IDs | Written from the C2 file by `uv run python -m vedic.evals.regression` |
| `sets/smoke.jsonl` | 30 questions for a quick check before a pull request | Picked from regression360 by `uv run python -m vedic.evals.regression smoke`: the same share of each group, with the Vedas and the styles in turn. Every mantra is in the mini library |
| `configs/` | Pipeline settings that were tested | One file per experiment |
| `history.csv` | One row of numbers per test run | No text. Only session D appends to it, from the nightly and gate runs, with `--history` |

A run's traces and its summary go to `../vedic-local/reports/d/runs/<run_id>`. The commands are `vedic eval run` and `vedic eval compare`; `src/vedic/evals/cli.py` explains their `--max-usd`.

Every other session puts its before and after numbers in the laptop's pull request, and its experiment results in `docs/experiments`.

Question sets from scholars and visitors, traces and reports that contain text live in `../vedic-local`, never here.
