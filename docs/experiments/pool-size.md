# The pool at 40, 60 and 80 passages (#88, C4.1)

Session, date, commit:   B, 30 November 2026, the save that carries this file
Library and question set: mini library, the 360 regression questions (90 in each group), each only as typed: no understand-step forms, no dense arm
Setup compared:          the same pool cut at 20, 40, 60 and 80 passages, with the arms `exact_mantra`, `kw_passage` and `kw_roman` and the top 12 mantras

Session C found that the selector is where the time to the first sentence can still come from (#88): a median of 1.76 s and a highest of 3.31 s, against a 6 s target for the whole first sentence. Its input is the pool, so its time follows the pool's size. This half needs no model: how often is the right mantra still in the pool at each size? That is the ceiling the selector can reach.

The pool is built in order and stops at its limit, so its first N passages are the pool a limit of N gives. Same-text mantras count.

| Group | 20 | 40 | 60 | 80 |
|---|---|---|---|---|
| en | 0.389 | 0.433 | 0.433 | 0.433 |
| hi | 0.444 | 0.456 | 0.456 | 0.456 |
| hi_roman | 0.544 | 0.556 | 0.556 | 0.556 |
| sa_quote | 0.956 | 0.989 | 0.989 | 0.989 |
| **all 360** | 0.583 | **0.608** | 0.608 | 0.608 |

The median pool is full at 80 passages. The median position of the first passage of the right mantra is 1.

**What it says.** Nothing is lost at 40: every question whose right mantra reaches the pool at 80 has it within the first 40. The pool takes the top 12 mantras in turn, so 40 passages still hold every mantra at least three times over. Only 20 loses questions.

**What it does not say yet.** It does not say whether the selector is faster at 40, or whether its picks stay as good. That needs model calls, so session D runs it on the Answer laptop (D-60): #102, the 30 smoke questions at 40 and at 80, about $3. The dense arm and the understand step's forms add hits, so the full run checks the ceiling again.

Cost and time: nothing paid. One retrieval per question on the laptop, about a minute.

Decision:                Pending #102. `pool.max_passages` stays at 80 until the selector's numbers are in.

Raw numbers, with no text: `../vedic-local/reports/b/pool_size_mini.json`. The test that makes them: `tests/integration/search/test_pool_size_data.py`.
