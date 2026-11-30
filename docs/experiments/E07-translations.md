# E07 Search-only translations (B2.6)

Session, date, commit:   B, 30 November 2026. Run by session D on the Answer laptop (D-60, #150), on `main` after #149 and #151
Library and question set: mini library; 16,801 translation copies of its passages (session A's A2.7, #138: an English copy of each Hindi passage, a Hindi copy of each English one, both for each Sanskrit one), loaded as `translations_mini`; the 360 regression questions, each as typed. 222 of them are cross-language: the question's language differs from its gold passage's
Setup compared:          the four arms of `config/pipeline.yaml` (exact, keyword, Roman, dense; #141's weights), against the same plus `dense_translation` at weights 0.5, 1 and 2. A copy's hit names its original passage, so a copy is never shown (rule 7)

The rule from `BUILD_PLAN.md` section 5: cross-language recall rises by 0.03 or more. Otherwise dropped. The sets and cards are not in yet, so this measures the copies on top of today's arms. B2.7 measures them again after sets and cards, if anything changes the picture.

Mantra recall at 10, same-text mantras count:

| Setup | all | **cross-language** | same language | en | hi | hi_roman | sa_quote |
|---|---|---|---|---|---|---|---|
| four arms | 0.900 | **0.896** | 0.906 | 0.911 | 0.811 | 0.878 | 1.000 |
| + translations at 0.5 | 0.906 | 0.901 | 0.913 | 0.922 | 0.822 | 0.889 | 0.989 |
| + translations at 1.0 | 0.897 | 0.892 | 0.906 | 0.911 | 0.811 | 0.889 | 0.978 |
| + translations at 2.0 | 0.903 | 0.896 | 0.913 | 0.922 | 0.811 | 0.900 | 0.978 |

**What it says.** The dense arm already crosses languages: cross-language questions reach 0.896, nearly as high as same-language ones (0.906). The copies add at most 0.005, at weight 0.5, and cost the pasted Sanskrit quotes 0.011 to 0.022 at every weight. Gemini Embedding 2 is multilingual, so a Hindi question already meets an English passage without a copy.

Cost and time: $0.4397 for embedding the 16,135 copies not yet in the archive, and about $0.0025 for the questions. $0.442 in all. The copies themselves cost $1.0045 to make (#138).

Decision:                **Dropped.** `dense_translation` stays disabled in `config/pipeline.yaml`. The code stays: `vedic.search.translations`, the embed and load commands, and the arm. The vectors and `translations_mini` stay on the Answer laptop, unused.

Why: cross-language recall rises by 0.005 at best, against a rule of 0.03. The Sanskrit quotes fall at every weight.

Also seen: the four arms with #141's weights reach **0.900 on all 360 questions** on the mini library. The unpaid arms alone reached 0.594 (`baseline.md`).

Raw numbers, with no text: `../vedic-local/reports/b/e07_translations_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_e07_translations_data.py`.
