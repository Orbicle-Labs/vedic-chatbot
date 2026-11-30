# E08 Fusion weights (interim, on `regression360`)

Session, date, commit:   B, 30 November 2026. Run by session D on the Answer laptop (D-60, #133), on `main` after #131
Library and question set: mini library (`passages_mini`, vectors at 1,536), the 360 regression questions, split in two by a hash of each question's ID: 172 to tune, 188 to confirm; each question only as typed
Setup compared:          a grid of 72 weight settings for the four arms (exact 1 or 2; keyword 0.25, 0.5 or 1; Roman 0.25, 0.5 or 1; dense 1, 1.5, 2 or 3), fused by mantra-level RRF (k 60) from hits collected once per question

The rule from `BUILD_PLAN.md` section 5: tuned on half the scholars' set, confirmed on the other half. That set does not exist yet (#61), so this tunes on one half of `regression360` and confirms on the other, as an interim decision. The scholars' set checks it again (B2.10).

Why now: the baseline (#124) showed that fusion with the old weights cost English 0.145 against the dense arm alone.

Mantra recall at 10, same-text mantras count:

| Weights (exact, keyword, Roman, dense) | Tune | **Confirm** | en | hi | hi_roman | sa_quote |
|---|---|---|---|---|---|---|
| old: 2, 1, 1, 1 | 0.872 | 0.809 | 0.731 | 0.773 | 0.750 | 1.000 |
| dense alone: 0, 0, 0, 1 | 0.884 | 0.872 | 0.865 | 0.795 | 0.854 | 0.977 |
| 2, 0.25, 0.5, 2 | 0.913 | 0.888 | 0.904 | 0.795 | 0.854 | 1.000 |
| **2, 0.25, 1, 2** (kept) | 0.913 | **0.888** | 0.904 | 0.795 | 0.854 | 1.000 |
| 2, 0.5, 0.5, 2 | 0.913 | 0.888 | 0.885 | 0.818 | 0.854 | 1.000 |
| 2, 0.5, 1, 2 | 0.913 | 0.883 | 0.865 | 0.818 | 0.854 | 1.000 |
| 2, 1, 0.5, 2 | 0.913 | 0.862 | 0.827 | 0.818 | 0.812 | 1.000 |

The group columns are for the confirming half.

**Choosing among ties.** The five best settings tie on the tuning half (0.913), and every one puts dense at 2. The tie is broken by a rule fixed before looking at the confirming half: the setting that changes the fewest weights from the old ones, and then the confirming half. Three of the tied settings change two weights: (2, 0.25, 1, 2), (2, 0.5, 1, 2) and (2, 1, 0.5, 2). Of those, keyword 0.25 with Roman unchanged confirms best: 0.888, against 0.883 and 0.862. Because the confirming half broke that last tie, its 0.888 is the best of three and may be a little high. The scholars' set (B2.10) gives the unbiased number (session A on #141).

Cost and time: about $0.0025 for one embedding of the 360 questions (D ran the test twice, $0.005 in all). The grid itself costs nothing.

Decision:                **exact 2.0, keyword 0.25, Roman 1.0, dense 2.0** in `config/pipeline.yaml`.

Why: on the half it was not tuned on, mantra recall rises from 0.809 to 0.888, above the dense arm alone (0.872). English recovers from 0.731 to 0.904. Hindi gains 0.022, Roman Hindi 0.104, and the Sanskrit quotes stay at 1.0. Nothing falls.

**Without vectors (C on #144).** These weights assume the dense arm. Where it is not wired (a laptop without the collection), or fails for a question, `kw_roman` at 1.0 would outrank `kw_passage` at 0.25 and fill an English question's pool with Roman-key matches. So `fusion.without_dense` in `config/pipeline.yaml` gives the weights measured without vectors (exact 2, keyword 1, Roman 1, E5). The retriever uses them for any question whose dense arm did not answer.

What is still open:
- **The scholars' set** (`human-v0`, #61) confirms or changes these weights (B2.10).
- **The understand step's forms** add search keys (#100 showed that). A full-pipeline run with these weights is the check.
- **Hindi stays the weakest group** (0.795). On `sanskrit100` the Hindi questions also lost the most (#100). Better Hindi retrieval is the next search problem, not a weight.
- These weights are interim, and B2.8 freezes pipeline version 1 after them.

Raw numbers, with no text: `../vedic-local/reports/b/e08_fusion_weights_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_e08_fusion_weights_data.py`.
