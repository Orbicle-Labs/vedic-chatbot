# E04 Twins and same-text mantras in the pool

Session, date, commit:   B, 30 November 2026, the B2.3 save that carries this file
Library and question set: mini library; `sanskrit100` (100 questions, each answered by one Sanskrit record: 40 Hindi, 40 English, 20 Roman Hindi; AI drafts that no person has checked yet, #100; measured again after X reworded s017, s036 and s097, and with both switches set in every variant) and the 360 regression questions; each only as typed: no understand-step forms, no dense arm
Setup compared:          the pool with `pool.add_twins` and `pool.add_group_mantras` off, against each on and both on; the arms `exact_mantra`, `kw_passage` and `kw_roman`

The rule from `BUILD_PLAN.md` section 5: keep if Sanskrit recall rises and nothing else falls.

The two switches change only the pool (ARCHITECTURE 7.4 steps 2 and 4), not the fused mantras, so mantra recall at 10 cannot move. The measure is whether the pool holds the expected record. For `sanskrit100` that record is the Sanskrit one.

**`sanskrit100`, expected Sanskrit record in the pool:**

| Language | Off | Twins on | Same-text on | Both |
|---|---|---|---|---|
| hi | 0.225 | 0.40 | 0.225 | 0.40 |
| en | 0.25 | 0.25 | 0.25 | 0.25 |
| hi_roman | 0.10 | 0.30 | 0.10 | 0.30 |
| **all 100** | 0.21 | **0.32** (12 won, 1 lost) | 0.21 | 0.32 |

The mantra is in the pool for 0.50 of the questions in every setting.

**regression360, expected record in the pool,** for "nothing else falls":

| Group | Off | Twins on |
|---|---|---|
| en | 0.322 | 0.311 |
| hi | 0.289 | 0.333 |
| hi_roman | 0.400 | 0.444 |
| sa_quote | 0.733 | 0.744 |
| **all 360** | 0.436 | **0.458** (11 won, 3 lost) |

Same-text mantras on change nothing on either set: the pool is already full when step 4 comes.

**What it says.** The twin step brings the Sanskrit record in with its Hindi partner, as ARCHITECTURE 7.4 intends. On the Sanskrit set, 12 questions are won and 1 is lost, and the regression set gains too. English loses one question of 90 (0.322 → 0.311), under the noise line of 0.03. The twins take the places that the other commentaries of the same mantras had.

Cost and time: nothing paid. Four pools per question on the laptop, a few minutes.

Decision:                **Twins kept**, `pool.add_twins: true`. **Same-text mantras dropped** for now, `pool.add_group_mantras: false`.

Why: Sanskrit record in the pool 0.21 → 0.32, and the regression set 0.436 → 0.458. Nothing falls beyond one English question. The same-text step adds nothing while the pool is full at 80.

What is still open:
- **Whether the selector then picks the Sanskrit record** needs model calls, so it runs on the Answer laptop (D-60). Session D's `vedic eval run --set sanskrit100` reports record among the selected. Its next run of that set shows it with the twins on.
- If #102 moves the pool to 40 passages, the twins compete for fewer places. Then this measure runs again at 40.
- The same-text step may matter on the full library, where more mantras share a text. It is measured again there.

## Part 2: caps on the twins, at a pool of 40 and 80 (#129, #102)

Session C saw twins take up to 36 of 80 places for Devanagari questions, with none picked by the selector (#129). A twin record is in the pool if one of its passages is. So `pool.twins_per_hit` lets a hit passage bring at most that many passages of its twin, and `pool.max_twins` caps the twins in all. The same mini library, arms and questions as above.

| Setting | `sanskrit100` record in pool, 80 / 40 | regression360 record in pool, 80 / 40 | regression360 mantra in pool, 40 | Twins in the pool at 80: mean / most |
|---|---|---|---|---|
| twins off | 0.21 / 0.04 | 0.436 / 0.372 | 0.608 | 0 / 0 |
| all twins (part 1) | 0.32 / 0.22 | 0.458 / 0.400 | 0.600 | 8.3 / 45 |
| **one per hit** | **0.32 / 0.22** | **0.464 / 0.406** | **0.608** | **3.4 / 16** |
| at most 8 in all | 0.32 / 0.21 | 0.458 / 0.397 | 0.608 | 4.3 / 8 |
| one per hit, at most 8 | 0.32 / 0.22 | 0.461 / 0.403 | 0.608 | 3.1 / 8 |

**One twin passage per hit keeps the whole gain with far fewer twins:** the mean falls from 8.3 to 3.4 and the most from 45 to 16. Records in the pool rise a little on the regression set, because the places go back to the other commentaries of the same mantras. At 40 passages it also stops the twins from pushing a right mantra out of the pool (0.600 → 0.608).

**The pool size (#102).** At 40 passages the pool loses records with every twin setting: `sanskrit100` 0.32 → 0.22, and regression360 0.464 → 0.406, while the mantra stays (0.608). D's paid run on 30 smoke questions showed the selector about 380 ms faster at 40, with the record in the pool falling on 3 questions and none gained. Records lost before the selector cannot be picked, so the pool stays at 80.

Decision, part 2:        **`pool.twins_per_hit: 1`**, `pool.max_twins` unset. **`pool.max_passages` stays 80.**

Raw numbers, with no text: `../vedic-local/reports/b/e04b_twin_caps_mini.json`. The test that makes them: `tests/integration/search/test_e04b_twin_caps_data.py`.

## Part 3: the selector's side (D's run on #100)

Session D ran `sanskrit100` through the whole pipeline on the Answer laptop (run `s100-twins`, 30 November, mini library). The twins were on, all of them: the run came before `twins_per_hit: 1`. The pool was 80, and `select` ran without thinking. It cost $2.76.

| | all 100 | English (40) | Hindi and Roman Hindi (60) |
|---|---|---|---|
| mantra recall at 10 | 0.59 | 0.70 | 0.517 |
| Sanskrit record in the pool | 0.47 | 0.625 | 0.367 |
| **Sanskrit record among the selected** | **0.32** | 0.45 | 0.233 |
| first sentence, median | 8.31 s | 7.89 s | 8.60 s |

Wrong references 0, inexact quotes 0, supported sentences 1.0.

- **The pool is higher than part 1's measure** (0.47 against 0.32), because the understand step's forms add search keys.
- **The selector keeps the Sanskrit record about two times in three** when it is in the pool (0.32 of 0.47). So the twins' gain in the pool reaches the answer.
- **Hindi and Roman Hindi questions lose the most at both steps.** Their mantra recall is already lower (0.517 against 0.70), so the fusion weights (E8, #133) are the next place to look.

## Part 4: with the dense arm (D's run `s100-dense2` on #148)

The runs in part 3 had no dense arm (#152). This run had all four arms wired, with #141's weights and `twins_per_hit: 1`. It is `sanskrit100` on the mini library, through the whole pipeline. It cost $2.62.

| | all 100 | English (40) | Hindi and Roman Hindi (60) |
|---|---|---|---|
| mantra recall at 10 | 0.94 | 0.95 | 0.933 |
| Sanskrit record in the pool | 0.94 | 0.95 | 0.933 |
| Sanskrit record among the selected | 0.53 | 0.625 | 0.467 |
| **the record or its twin among the selected** | **0.77** | 0.775 | 0.767 |

- **Against keywords only (part 3):** mantra recall 0.59 → 0.94, the record in the pool 0.47 → 0.94, and the record among the selected 0.32 → 0.53.
- **The selector often keeps the twin.** For a Hindi or English question it picks the same commentator's Hindi rendering on the same mantra (C on #148), so the record or its twin is the fair measure. That is 0.77 of all 100, and 0.846 of the 91 with a selection.
- **Hindi and Roman Hindi questions nearly match English now** (0.767 against 0.775). Without the dense arm they trailed by about 0.25.

Raw numbers, with no text: `../vedic-local/reports/b/e04_pool_mini.json`. The test that makes them: `tests/integration/search/test_e04_pool_data.py`.
