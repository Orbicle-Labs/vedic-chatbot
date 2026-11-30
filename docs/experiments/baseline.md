# Baseline (B1.6): the first search numbers with Gemini Embedding 2

Session, date, commit:   B, 30 November 2026. Run by session D on the Answer laptop, where the vectors are (D-60, #124), on `main` after #125
Library and question set: mini library (14,759 passages, `passages_mini`, vectors at 1,536 with 8-bit quantization and rescoring), the 360 regression questions (90 in each group), each only as typed: no understand-step forms
Setup compared:          the unpaid arms (`exact_mantra`, `kw_passage`, `kw_roman`) fused, the dense arm alone, and all four fused by mantra-level RRF (k 60, weights from `config/pipeline.yaml`: exact 2.0, the others 1.0)

Mantra recall at 10, same-text mantras count:

| Group | Unpaid arms | Dense alone | All four |
|---|---|---|---|
| en | 0.422 | **0.889** | 0.744 |
| hi | 0.433 | 0.800 | **0.811** |
| hi_roman | 0.533 | **0.867** | 0.800 |
| sa_quote | 0.989 | 0.956 | **1.000** |
| **all 360** | 0.594 | **0.878** | 0.839 |

**Next to C2's figures for bge-m3:** 0.74 on the test corpus, and 0.50 to 0.52 on the full library. Gemini Embedding 2 alone reaches 0.878 on the mini library. The mini library is a smaller haystack than C2's corpus, so the full library's run (on the server, D-28) is the fair comparison.

**What it says.**
- **The dense arm carries the search.** Alone it beats the unpaid arms in every group except the pasted Sanskrit quotes, where the exact arm is near perfect.
- **Fusion with today's weights costs English 0.145** (0.889 → 0.744, about 13 questions of 90), and Roman Hindi 0.067. The keyword arms rank wrong mantras high for English questions, and with three unpaid arms at weight 1.0 or more they outvote the dense arm. Hindi and the quotes gain a little from fusion.
- This is experiment E8's question (fusion weights). Until the scholars' set exists, B tunes on one half of `regression360` and confirms on the other (`docs/experiments/E08-fusion-weights.md` when it runs).

Cost: $0.0025, four embedding calls for the 360 questions.

Still to run: the same on the full library, on the server (B1.6's second half, parked on #46), and with the understand step's forms (B2.7).

Raw numbers, with no text: `../vedic-local/reports/b/baseline_dense_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_baseline_dense_data.py`.
