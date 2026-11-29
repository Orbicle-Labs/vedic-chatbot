# E06 Light Hindi stemming in keyword search

Session, date, commit:   B, 30 November 2026, the B2.5 save that carries this file
Library and question set: mini library (the stemmed copy holds its 10,894 Hindi and Sanskrit passages), the 360 regression questions (90 in each group), each only as typed: no understand-step forms, no dense arm
Setup compared:          the arms as on `main` (`exact_mantra`, `kw_passage`, `kw_roman`, fused by mantra-level RRF), against the same with `kw_passage` searching a stemmed copy of the Devanagari index with stemmed question words

The rule from `BUILD_PLAN.md` section 5: keep if fused results rise by 0.02 or more.

The stemmer (`vedic.search.stem`, tokenizer `stem-v1`) uses the suffix lists of Ramanathan and Rao (2003), which Lucene's Hindi stemmer also uses: the longest listed ending goes, and at least two letters stay. ARCHITECTURE 7.7 names stemming as the reason OpenSearch's Hindi analyzer beat plain BM25 in C2.

Mantra recall at 10, same-text mantras count:

| Group | Before | After | Questions won | Questions lost |
|---|---|---|---|---|
| hi | 0.433 | 0.444 | 5 | 4 |
| en | 0.422 | 0.422 | 0 | 0 |
| hi_roman | 0.533 | 0.533 | 0 | 0 |
| sa_quote | 0.989 | 0.989 | 0 | 0 |
| **all 360** | 0.594 | **0.597** | 5 | 4 |

Only the Hindi questions in Devanagari reach the stemmed index, as typed. There, stemming finds about as many right mantras as it loses (5 won, 4 lost). The whole set gains 0.003, well under the rule's 0.02 and under the noise line of 0.03.

Cost and time: nothing paid. The stemmed copy builds in memory in under a minute on the mini library.

Decision:                Dropped. `kw_passage` searches the plain Devanagari index, and the stemmed index is not built.

Why: the gain is 0.003 against a rule of 0.02, with 5 questions won and 4 lost.

What is still open:
- In the real pipeline the understand step adds a Devanagari form to every question (`QuestionForms.devanagari`), so all 360 questions, not only the 90 typed in Devanagari, would reach the stemmed index. B2.7's full run with the forms can measure stemming again at no cost to the code: the stemmer stays, with its tests, behind `KeywordPassageArm(..., stem=True)` and the `deva_stem` index, which is built only when asked for.
- Sanskrit passages share the Devanagari index, so the stemmer touches them too. A stemmer for Hindi passages only is a second variant if the forms run shows a gain.

Raw numbers, with no text: `../vedic-local/reports/b/e06_stem_mini.json`. The test that makes them: `tests/integration/search/test_e06_stem_data.py` (`uv run pytest tests/integration/search/test_e06_stem_data.py -m data -s`).
