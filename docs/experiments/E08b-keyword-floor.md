# E08b A keyword floor in the top mantras (a follow-up to E8)

Session, date, commit:   B, 5 December 2026. To be run by session D on the Answer laptop (D-60), after it is on `main`
Library and question set: mini library (`passages_mini`, vectors at 1,536, and the mini sets' question vectors), the 360 regression questions with E8's halves: 172 to tune, 188 to confirm; each question only as typed
Setup compared:          today's arms with `dense_question` at 2.0 (version 1 as B2.8 will freeze it), without and with `fusion.with_floor`

**Status: run on 5 December, and dropped.** Nothing is wired. `with_floor` stays in `src/vedic/search/fusion.py` with its unit tests, and no config names it.

## Why

G2's full run had 20 wrong declines from the selector's doubt (#363). Of those, 4 had the gold mantra absent from the pool and 4 had it low and not picked.

B looked at those 8 with the free arms only (#363, 7424662053):
- the keyword side alone put the gold of q1005 at rank 3 and of q1084 at rank 1;
- in G2 those two were absent or low.

The weights explain it. With E8's weights (keyword 0.25, Roman 1.0, dense 2.0, RRF k 60):
- a keyword rank 1 adds 0.25 / 61, about 0.0041, and a Roman rank 1 adds 1.0 / 61, about 0.016;
- a dense hit at rank 50, its last, adds 2.0 / 110, about 0.018.

So a mantra that only a keyword arm finds ranks below every mantra in the dense top 50, even at rank 1. Once the dense arms fill the top 12, it cannot reach the pool. E8 chose those weights for recall at 10, and raising the keyword weight cost English (#133). A floor is a narrower change: it touches only the last places of the top 12.

## What `with_floor` does

- Each named arm's best `n` mantras are kept.
- A kept mantra that fusion left below the top 12 is lifted into the place of the last mantra in the top 12 that no named arm keeps, best fused first.
- At most 2 are lifted, so places 1 to 10 never move.

## The line, written before the run

**Settings:**
- floor arms: `kw_passage`; `kw_passage` and `kw_roman`; or `kw_passage`, `kw_roman` and `exact_mantra`;
- `n` of 1 or 2;
- 2 places reserved. That makes 6 settings, against today.

**Measures**, same-text mantras count:
- `pool12`: the gold mantra is in the top 12, which fill the selector's pool;
- `recall10`: the gold mantra is in the first 10, as in E8.
- Also counted: the questions whose gold a keyword arm has at rank 3 or better, outside today's top 12.

**Choice:** the best `pool12` on the tuning half. Ties go to fewer arms, then to the smaller `n`.

**Kept if, on the confirming half:**
- `pool12` rises by 0.03 or more (the README's noise line);
- `recall10` does not fall;
- no question group loses more than one question.

If it is kept, a `fusion.floor` block goes into `config/pipeline.yaml` (shared, so it needs approval), and the retriever applies it after fusion. That would be a new pipeline version, or a part of version 1 if B2.8 has not frozen yet.

**Cost:** one embedding of the 360 questions, under one cent. The set-question vectors are already archived (E2). The floors themselves cost nothing.

    uv run pytest tests/integration/search/test_e08b_keyword_floor_data.py -m "data and paid" -s

## Result

Run by session D on the Answer laptop on 5 December (#363, 7429347898): 1 passed in 55.6 s, under one cent. Report: `../vedic-local/reports/b/e08b_keyword_floor_mini.json`. Weights: exact 2.0, keyword 0.25, Roman 1.0, dense 2.0, `dense_question` 2.0.

| Setting | Tune `pool12` | **Confirm `pool12`** | Confirm `recall10` | Won | Lost |
|---|---|---|---|---|---|
| today, no floor | 0.953 | **0.926** | 0.920 | | |
| `n` 1, any of the three arm sets (the same numbers) | 0.948 | 0.926 | 0.920 | 0 | 0 |
| `n` 2, any of the three arm sets (the same numbers) | 0.953 | 0.920 | 0.920 | 0 | 1 (hi) |

Confirm `pool12` by group: today and `n` 1 give en 0.923, hi 0.909, hi_roman 0.875 and sa_quote 1.0. `n` 2 drops hi to 0.886.

Questions whose gold only a keyword arm had at rank 3 or better, outside today's top 12: **1 on the tuning half, 0 on the confirming half.**

Cost and time:           under one cent, 56 s
Decision:                **Dropped.** The choice on the tuning half is `kw_passage` with `n` 2 (it ties today at 0.953, and fewer arms win the tie). On the confirming half it loses 0.006 and one Hindi question, against a rise of 0.03.

Why: what the weights allow almost never happens on these questions as typed. One of the 360 had its gold found only by a keyword arm and lost from the top 12. In G2 (#363, D's traces 7428510910), q1005's gold was absent from the pool of 80, and q1084's gold was in it at places 19 to 27 but not picked. So the selector's doubts that sit on the search side are not this mechanism. Their likely cause is the understand step's rewording, or dense recall itself.

What would change it: a question set where keyword-only finds are common, such as typed Sanskrit terms the dense arm misses. `human-v0` (#61) is the place to look again.
