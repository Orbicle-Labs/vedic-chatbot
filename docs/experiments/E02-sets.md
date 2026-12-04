# E02 Question-and-answer sets, the `dense_question` arm (B2.1)

Session, date, commit:   B, 4 December 2026. Run by session D on the Answer laptop at 21:36 IST (D-60, #284), with B's test `tests/integration/search/test_e02_sets_data.py` of 8a11418
Library and question set: mini library; session A's sets of all 14,778 passages, made with thinking (#38, #292): 74,102 sets in the product store as A's reader gives them, 148,204 questions (Hindi and English) on 14,602 passages; the 360 regression questions, as typed, in the halves of E8: 172 to tune, 188 to confirm
Setup compared:          today's arms of `config/pipeline.yaml` (exact, keyword, Roman and dense passage, at E8's weights), against the same plus `dense_question` at weight 0.5, 1, 2 or 3, k 50. A set question is embedded in `query-v1`, the format of a visitor's question, and is found by cosine over the archived vectors. A hit names the set's mantra and passage. A set is never shown or cited (rule 7)

The rule from `BUILD_PLAN.md` section 5: keep if mantra recall rises by 0.03 or more. The weight is chosen on the tuning half and judged on the confirming half. Where weights tie on the tuning half, the test takes the smaller weight. That tie-break was written into the test before the run.

Mantra recall at 10, same-text mantras count:

| Setup | tune | **confirm** | en | hi | hi_roman | sa_quote | won | lost |
|---|---|---|---|---|---|---|---|---|
| today's four arms | 0.913 | **0.888** | 0.904 | 0.795 | 0.854 | 1.000 | | |
| + `dense_question` 0.5 | 0.936 | 0.904 | 0.904 | 0.841 | 0.875 | 1.000 | 5 | 2 |
| + `dense_question` 1.0 | 0.942 | 0.920 | 0.923 | 0.886 | 0.875 | 1.000 | 10 | 4 |
| **+ `dense_question` 2.0 (chosen)** | **0.948** | **0.920** | 0.923 | 0.886 | 0.875 | 1.000 | 11 | 5 |
| + `dense_question` 3.0 | 0.930 | 0.910 | 0.904 | 0.864 | 0.875 | 1.000 | 11 | 7 |

The group columns and won/lost are on the confirming half. Won and lost count the confirming questions that each setup finds and today's arms do not, and the other way round.

**What it says.**
- Both halves rise.
  - On the tuning half, 2.0 is the best weight with no tie: +0.035.
  - On the confirming half, it gains **0.032**: 11 questions won and 5 lost, so 6 more of 188 are found.
- Hindi questions gain most, 0.795 to 0.886. The Roman-typed Hindi questions gain 0.021 and English questions 0.019. The pasted Sanskrit quotes stay at 1.000.
- Weights 1.0 and 2.0 give the same confirming score. At 3.0 the losses grow and the gain shrinks.
- The study cards (E3) helped the same group, Hindi, and fell just short (+0.027). The sets clear the line by one question.

Cost and time:
- Embedding the set questions: $0.96, for 147,591 questions in 1,476 calls. The rest were embedded in the pilot.
- The 360 regression questions: under a cent.
- The test ran in 38 seconds.
- The sets themselves are session A's run of #38, $4.96.
- The no-thinking store is the pilot of 30 November (300 passages). It has 51 questions without a vector, so it was not measured. The lead decided on sets with thinking only.

Decision:                **Kept.** `dense_question` at weight 2.0, k 50, in `query-v1`. It is not switched on yet. Three steps come first:
1. **The injection filter.** ARCHITECTURE 13 runs the filter on AI-written sets before they are indexed.
   - Since this change, `vedic index load --collection questions` (and `cards`) passes every text through session D's content guard. It leaves out a whole set when one of its texts is unsafe.
   - **The load refuses while the filter is not ready.** Today it is not: no threshold is measured into `config/app.yaml` yet. The threshold is the lead's decision on #168.
2. **The load**, where the service runs:
   - `uv run vedic index load --collection questions --scope mini`
   - It never pays. It prints how many sets the filter left out.
3. **The switch**, in `config/pipeline.yaml`: `dense_question: { enabled: true, weight: 2.0 }`, with these numbers, as part of pipeline version 1 (B2.8).

Why: the chosen weight gains 0.032 on the confirming half, against a rule of 0.03, and the tuning half agrees. The margin is one question, so the full library must confirm it.

The format: `query-v1` was kept, and `sym-v1` was not tried.
- In `query-v1` the arm reuses the vector that the passage arm already makes of the visitor's question, so it adds no call to an answer.
- `sym-v1` would need a second embedding of every visitor's question, and `query-v1` already clears the rule.

What would change it:
- **The full library.** The mini library overstates the full library by about 0.24, and Hindi falls most there (0.811 to 0.422, `baseline.md`). Hindi is where the sets help most.
  - Sets exist only for the mini library's 14,778 passages. On the full library the arm finds those mantras only, until the full library's sets are made, which is the lead's spend (#38).
  - A measure on the full library needs those sets.
- **The cards on top of the sets.** `tests/integration/search/test_e03_cards_data.py` now has a second test. It runs E3 again with today's arms plus `dense_question` at 2.0, with the same grid, halves and tie-break, written before the run. Its report is `e03_cards_on_sets_mini.json`. If the cards gain 0.03 or more on top of the sets, E03 is read again.

Raw numbers, with no text: `../vedic-local/reports/b/e02_sets_mini.json` on the Answer laptop, and in full on #284.
