# E03 Study cards with mantra-level fusion (B2.2)

Session, date, commit:   B, 4 December 2026. Run by session D on the Answer laptop at 18:32 IST (D-60, #284), with B's test at 8a11418
Library and question set: mini library; 1,012 study cards (session A's A2.4, #139), embedded as 2,024 card documents; the 360 regression questions, as typed, in the halves of E8: 172 to tune, 188 to confirm. Every question's gold mantra has a card
Setup compared:          today's arms of `config/pipeline.yaml` (exact, keyword, Roman and dense passage, at E8's weights), against the same plus `dense_card` and `kw_card` at every pair of weights in a grid: `dense_card` 0.5, 1, 2 or 3, and `kw_card` 0, 0.25, 0.5 or 1. Card hits are fused at mantra level, and a card is never shown (rule 7)

The rule from `BUILD_PLAN.md` section 5: keep if mantra recall rises by 0.03 or more. The weights are chosen on the tuning half and judged on the confirming half. Where weights tie on the tuning half, the test takes the smaller sum of the two card weights. That tie-break was written into the test before the run, so the confirming half chooses nothing.

Mantra recall at 10, same-text mantras count:

| Setup | tune | **confirm** | en | hi | hi_roman | sa_quote | won | lost |
|---|---|---|---|---|---|---|---|---|
| today's four arms | 0.913 | **0.888** | 0.904 | 0.795 | 0.854 | 1.000 | | |
| **+ cards, dense 0.5, keyword 0.5 (chosen)** | 0.919 | **0.915** | 0.923 | 0.864 | 0.875 | 1.000 | 6 | 1 |
| + cards, dense 0.5, keyword 1.0 (tied on tune) | 0.919 | 0.920 | 0.942 | 0.864 | 0.875 | 1.000 | 7 | 1 |
| + cards, dense 0.5, keyword 0.25 | 0.913 | 0.904 | 0.904 | 0.864 | 0.854 | 1.000 | 4 | 1 |
| + cards, dense 1.0, keyword 0.5 | 0.913 | 0.883 | 0.904 | 0.818 | 0.812 | 1.000 | 6 | 7 |
| + cards, dense 1.0, keyword 1.0 | 0.913 | 0.888 | 0.942 | 0.773 | 0.833 | 1.000 | 8 | 8 |

The group columns and won/lost are on the confirming half. Won and lost count the confirming questions that each setup finds and today's arms do not, and the other way round.

**What it says.**
- On the tuning half the cards barely move: the best setting gains 0.006, one question of 172.
- On the confirming half the chosen setting gains **0.027**: 6 questions won and 1 lost, out of 188.
- Hindi questions gain most, 0.795 to 0.864. The pasted Sanskrit quotes stay at 1.000.
- At dense card weight 1 or more, the gain is gone: as many questions are lost as won.
- The other setting tied on the tuning half would have reached +0.032. It was not chosen, because the tie-break was fixed before the run; choosing it would let the confirming half pick its own winner.

Cost and time: $0.1406 for embedding the 2,024 card documents (estimate at most $0.43), and under a cent for the questions. The cards themselves are session A's run of #139.

Decision:                **Dropped for now.** `dense_card` and `kw_card` stay disabled in `config/pipeline.yaml`. The code stays: the card documents for search (`vedic.knowledge.for_search`), `vedic embed cards`, the load, and both arms, with the dense-arm fallback that looks at every dense arm (#145).

Why: the chosen setting gains 0.027 on the confirming half, against a rule of 0.03. That is near the line, and the won and lost count leans to the cards (6 against 1), so it is a close drop, not a clear one.

What would change it:
- **The full library.** The mini library overstates the full library by about 0.24, and Hindi falls most there (0.811 to 0.422, `baseline.md`). Hindi is where the cards help most here. But the cards for all 20,380 mantras do not fit their limit (about $245 against $170, #139), and that run is the lead's to decide. A measure on the full library needs those cards.
- **E2, the sets.** When the mini library's sets are made (#38), E2 runs. The cards can then be measured again on top of the sets with the same test, before the freeze of pipeline version 1 (B2.8). *Done on 4 December: see the section below. The drop stands, and it is clear.*

Raw numbers, with no text: `../vedic-local/reports/b/e03_cards_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_e03_cards_data.py`.

## Again, on top of the sets (4 December, second measure)

E2 kept `dense_question` at weight 2.0 (`E02-sets.md`). So the cards were measured again with today's four arms plus `dense_question` at 2.0 as the baseline. The grid, the halves and the tie-break are the same as above, and were written before the run. Session D ran it on the Answer laptop after the sync of #347, for under a cent (#284). The cards and set questions were already embedded.

| Setup | tune | **confirm** | en | hi | hi_roman | sa_quote | won | lost |
|---|---|---|---|---|---|---|---|---|
| today's four arms + `dense_question` 2.0 | 0.948 | **0.920** | 0.923 | 0.886 | 0.875 | 1.000 | | |
| **+ cards, dense 0.5, keyword 0.5 (chosen)** | 0.965 | **0.931** | 0.962 | 0.886 | 0.875 | 1.000 | 2 | 0 |
| + cards, dense 0.5, keyword 1.0 (tied on tune) | 0.965 | 0.931 | 0.962 | 0.886 | 0.875 | 1.000 | 2 | 0 |
| + cards, dense 1.0, keyword 1.0 (tied on tune) | 0.965 | 0.941 | 0.962 | 0.909 | 0.896 | 1.000 | 4 | 0 |
| + cards, dense 1.0, keyword 0.25 | 0.959 | 0.941 | 0.962 | 0.886 | 0.917 | 1.000 | 4 | 0 |
| + cards, dense 1.0, keyword 0.0 | 0.959 | 0.936 | 0.942 | 0.886 | 0.917 | 1.000 | 3 | 0 |

The baseline row matches E2's chosen setting exactly (tune 0.948, confirm 0.920), as it should.

**What it says.**
- On top of the sets, the cards gain little. The chosen setting adds **0.011** on the confirming half: 2 questions won and none lost.
- None of the settings listed reaches the rule. The report lists the five settings that are best on the tuning half, and the best confirming gain among them is +0.021. The rule judges only the setting chosen on the tuning half, so the settings that are not listed do not change the decision.
- The sets already took the Hindi gain that the cards showed alone: Hindi stays at 0.886 at the chosen setting. What is left is mostly English.

**Decision, again: dropped.** `dense_card` and `kw_card` stay disabled. This time the drop is clear, not close: +0.011 against 0.03, and +0.021 at best of the five settings listed.

**For the full library's cards (#139, the lead's spend, about $245):** on the mini library, the cards do not pay their way once the sets are on. A full-library cards run is worth it only if the full library's own measure says otherwise.

Raw numbers: `../vedic-local/reports/b/e03_cards_on_sets_mini.json` on the Answer laptop, and in full on #284.
