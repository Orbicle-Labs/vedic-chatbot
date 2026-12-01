# The selector's prompt v2: a passage's language counts for nothing (#170, #174)

Session, date, commit:   B, 1 December 2026. Run by session D on the Answer laptop (D-60, #174), all four arms, #141's weights. `sanskrit100` on 7811730 (30 November); the 80 regression questions on c9439ca (1 December), with the attribution check on
Library and question set: mini library; `sanskrit100` (100 questions, every expected record Sanskrit) and the 80 `hi` questions of `regression360` that C's #170 read
Setup compared:          `prompts/select/v1.md` against `v2.md`, which adds one rule: "A passage's language counts neither for nor against it…". Nothing else changes, and the passage header keeps its language

Why: in D's `attr-check-dense` run, a Hindi question kept its expected passage 93% of the time when that passage was Hindi, 65% when English and 43% when Sanskrit, counting only questions whose passage was in the pool (C on #170).

**The rule, written before the runs (#174):** v2 replaces v1 if (1) the Sanskrit and English rows of the record among the selected rise, (2) the judge's marks do not fall in any row, and (3) the writer's drops do not rise beyond noise.

**1. The record among the selected** (v2 against v1, question by question). The rows en, hi and sa are the **expected passage's** language (`chunk_lang`), not the question's: all 80 regression questions are asked in Hindi.

| Row | n | record, v1 → v2 | won / lost | record or twin, v1 → v2 | won / lost |
|---|---|---|---|---|---|
| regression, en | 29 | 0.448 → 0.448 | 1 / 1 | 0.448 → 0.448 | 1 / 1 |
| regression, hi | 29 | 0.483 → 0.517 | 2 / 1 | 0.483 → 0.517 | 2 / 1 |
| regression, sa | 22 | 0.364 → 0.409 | 1 / 0 | 0.455 → 0.545 | 2 / 0 |
| sanskrit100, sa | 100 | 0.610 → 0.560 | 7 / 12 | 0.810 → 0.790 | 4 / 6 |

**2. The judge's marks:**

| Row | fully right, v1 → v2 | fully or partly right, won / lost |
|---|---|---|
| regression, all | 59 → 60 of 80 | 5 / 6 |
| sanskrit100 | 59 → 58 of 100 | 13 / 21 (p 0.23) |

The judge's label changed for 22 of 80 regression questions and 47 of 100 `sanskrit100` questions between the two runs, far more often than the selector's picks did. So most of the movement in point 2 is the writer's and the judge's own spread.

**3. The writer's drops** do not rise under v2, except `support` on `sanskrit100` (83 → 87, within noise). On the selector's path of the regression pair: support 38 → 32, source 49 → 42, attribution 45 → 31. On `sanskrit100`: support 83 → 87, source 112 → 100.

Cost: $17.26 for the four runs and the four judgings.

Decision:                **v1 stays.** `select.prompt_version: 1` in `config/pipeline.yaml`. `prompts/select/v2.md` stays in the repo, unused.

Why: condition 1 fails. English does not rise (13 of 29 in both runs), and on `sanskrit100` the Sanskrit record falls (7 won, 12 lost). Condition 2 fails on `sanskrit100`, where fully or partly right falls 13 won against 21 lost. No move in either direction is beyond noise. The rule asked for a gain, and none showed.

What is still open:
- **v3 without the language in the header** was the next step if v2 did not lift the Sanskrit row (C on #170). Given these numbers, B does not plan it now. Language is not shown to move the selector's picks beyond noise on these sets.
- **The scholars' set** (B2.10) can measure the selector again, by language, once it exists.
