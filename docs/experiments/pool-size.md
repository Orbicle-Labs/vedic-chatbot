# E09 Pool size: the pool at 20 to 120 passages (#88, C4.1)

This is E9 of `BUILD_PLAN.md` section 5 ("Pool size: 50, 80 or 120"). Part 1 below is the first measure, of 30 November. Part 2, of 1 December, adds 50 and 120 passages and the expected record.

## Part 1. The right mantra at 20 to 80 passages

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

Decision:                **`pool.max_passages` stays at 80** (#102, 30 November).

Why:
- Without the dense arm, a pool of 40 loses records before the selector sees them: `sanskrit100` 0.32 → 0.22 and regression360 0.464 → 0.406, with the twins on (`E04-pool-twins.md`, part 2).
- With the dense arm (D's `smoke80-dense`), the selector is not the slow step. Of a 9.3 s median first sentence, search takes about 1 s with the query embedding, `select` 1.7 s and writing 7.4 s. So 40 would save little, and D's 380 ms at 40 (keywords only) is small against the writer.
- If the selector's time matters again, the twin cap (`twins_per_hit: 1`) already took places out of the pool.

Raw numbers, with no text: `../vedic-local/reports/b/pool_size_mini.json`. The test that makes them: `tests/integration/search/test_pool_size_data.py`.

## Part 2. 50 and 120 passages, and the expected record (1 December)

Session, date, commit:   B, 1 December 2026, the save that carries this part
Library and question set: mini library; `regression360` and `sanskrit100`, each question only as typed; no dense arm
Setup compared:          the pool of `config/pipeline.yaml` (twins on, `twins_per_hit: 1`, `fusion.without_dense` weights), its limit raised to 120 for the run only and cut at 20, 40, 50, 60, 80 and 120 passages

**The right mantra in the pool** (360 regression questions): 0.578 at 20, then 0.608 at every size from 40 to 120. The 20 is 0.005 below part 1's 0.583, because the twins now take places. The median pool is full at 120.

**The expected record in the pool.** The selector can pick only a record that is in the pool, and part 1's decision rested on it:

| Set | 20 | 40 | 50 | 60 | 80 | 120 |
|---|---|---|---|---|---|---|
| `sanskrit100` (the Sanskrit record) | 0.13 | 0.22 | 0.24 | 0.26 | 0.32 | **0.43** |
| `regression360` (its record) | 0.353 | 0.406 | 0.417 | 0.428 | 0.464 | **0.514** |

The values at 40 and 80 are those of `E04-pool-twins.md` part 2, so the two tests agree.

**What it says.** Without the dense arm, records keep coming in past 80. At 120, `sanskrit100` rises by 0.11 and `regression360` by 0.05, both above the 0.03 of noise. 50 is only a little better than 40.

**What it does not say.** The service searches with the dense arm, and with it `sanskrit100`'s Sanskrit record is already in the pool at 80 for 0.978 of the questions (#148). So these numbers overstate what 120 adds in the service. The same measure with the dense arm is a test for session D (D-60), one embedding per question, under one cent: `test_the_expected_record_in_the_pool_at_20_to_120_passages_with_the_dense_arm`, in the same file. Only if records rise by 0.03 or more there is a judged run at 120 against 80 worth its cost, since a pool of 120 also gives the selector half as much again to read.

Cost and time: nothing paid. Two retrievals a question on the laptop, about a minute.

Decision:                **`pool.max_passages` stays at 80 until D's measure with the dense arm.** 50 is dropped: like 40, it loses records against 80 (0.24 against 0.32, and 0.417 against 0.464). 120 is open.

Raw numbers, with no text: `../vedic-local/reports/b/pool_size_records_mini.json` and `pool_size_mini.json`.

## Part 3. The expected record with the dense arm (1 December, #231)

Session, date, commit:   D ran B's test on the Answer laptop, 1 December 2026, at f72b967, the `answer` branch's merge of `main` that holds #233 (2c008b9)
Library and question set: mini library; `sanskrit100` and `regression360`, each question only as typed
Setup compared:          as part 2, with the dense arm on the question as typed (`embedding.query_forms: typed`) and today's weights, as the service searches

| Set | 20 | 40 | 50 | 60 | 80 | 120 |
|---|---|---|---|---|---|---|
| `sanskrit100` (the Sanskrit record) | 0.89 | 0.95 | 0.96 | 0.96 | 0.96 | 0.97 |
| `regression360` (its record) | 0.794 | 0.839 | 0.847 | 0.861 | 0.864 | 0.886 |

The pool at 120 holds the pool at 80, so a question can only gain a record. The bar for a judged run at 120, set before the run (#231): at least 6 of the 100 `sanskrit100` questions, or 11 of the 360 `regression360` questions.

| Set | Gained from 80 to 120 | Bar |
|---|---|---|
| `sanskrit100` | 1 | 6 |
| `regression360` | 8 | 11 |

**What it says:**
- With the dense arm, `sanskrit100` has 96 of its 100 records in the pool by 80, so part 2's rise past 80 was mostly what the keyword arms miss.
- `regression360` still lacks about 49 of its 360 records at 80, and 120 brings in only 8 of them. That gap is one of ranking, which a bigger pool does not close (A on #238).
- 120 adds 1 and 8 questions, under both bars, and gives the selector half as much again to read.
- At 40, 9 `regression360` records and 1 `sanskrit100` record are lost against 80. #102's choice holds with the dense arm too.

Cost and time: $0.0035, one embedding call (session D, D-60).

Decision:                **Kept: `pool.max_passages` stays at 80.** 40, 50 and 120 are dropped. E9 is closed.

Why: 80 keeps the records that 40 and 50 lose. 120 gains too few to earn a judged run, and it costs selector time on every question.

Raw numbers, with no text: `../vedic-local/reports/b/pool_size_records_dense_mini.json` on the Answer laptop, pasted on #231.
