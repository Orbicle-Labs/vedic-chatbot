# Evaluation sets and results

See `docs/EVALUATION.md` for how we measure.

| Path | Holds |
|---|---|
| `sets/regression360.c2.jsonl` | 360 AI-written questions from the C2 benchmark, 90 per group (Hindi, English, Roman Hindi, Sanskrit quote). Each row names its gold `verse_id` (the same form as our `mantra_id`, such as `rig/1/1/1`), its same-text group `verse_group`, and the work in `author_id`. Relative search numbers only |
| `history.csv` | One row per evaluation run: numbers, the git commit and the role-to-model map. No text |

Question sets written by the team or sent by the society, and traces and reports that quote library text, live in `vedic-local/evals/` and `vedic-local/reports/`, never here.
