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

~~Still to run: the same on the full library, on the server (B1.6's second half, parked on #46).~~ Done on 4 December, below. Still to run: the same with the understand step's forms (B2.7).

Raw numbers, with no text: `../vedic-local/reports/b/baseline_dense_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_baseline_dense_data.py`.

## 4 December: the full library, and the mini library again with today's weights (B1.6 done)

Session, date, commit: B, 4 December 2026. Run by session D on the Answer laptop on `answer` ba4e932 (`main` c691f10), #307.

**The library:**
- After D-72, with fingerprint b47b4f4877cde1f174c4.
- The full library's collection is loaded on the Answer laptop as D-71's stopgap, and the preflight reads DENSE (#300).
- The keyword indexes are those of 4 December.

**The setup:**
- The same 360 regression questions, each only as typed. Mantra recall at 10, with same-text mantras counting.
- Vectors at 1,536 with 8-bit quantization and rescoring.
- Fusion by mantra-level RRF with k 60, and today's weights from `config/pipeline.yaml` (E8 interim, #133): exact 2.0, kw_passage 0.25, dense 2.0, kw_roman 1.0.
- The k per arm: exact 10, kw_passage 50, dense 50, kw_roman 30.

**Cost:** $0.005, half a cent, in two tagged calls (`test-baseline-dense-mini` and `test-baseline-dense-full`).

Mantra recall at 10:

| Group | Mini: unpaid | Mini: dense alone | Mini: all four | Full: unpaid | Full: dense alone | Full: all four |
|---|---|---|---|---|---|---|
| en | 0.156 | 0.889 | **0.911** | 0.022 | **0.633** | **0.633** |
| hi | 0.433 | 0.778 | **0.811** | 0.289 | 0.400 | **0.422** |
| hi_roman | 0.611 | 0.867 | **0.878** | 0.289 | 0.589 | **0.633** |
| sa_quote | 0.989 | 0.956 | **1.000** | 0.967 | 0.667 | **0.967** |
| **all 360** | 0.547 | 0.872 | **0.900** | 0.392 | 0.572 | **0.664** |

**Next to C2's figures for bge-m3:** 0.50 to 0.52 on the full library. Today's search reaches **0.664** with all four arms on the full library, and Gemini Embedding 2 alone reaches 0.572. Against C2's full-library figure, that is +0.14 to +0.16 for the fused search and +0.05 to +0.07 for the vectors alone. C2's library and ours are both the society's full library, but they were cleaned by different code, so the comparison is close, not exact.

**What it says:**
- **The full library is the hard case, and the mini library overstates it by about 0.24.** All four arms fall from 0.900 to 0.664 when the haystack grows twenty-fold (14,759 to 300,822 passages), and the dense arm alone falls from 0.872 to 0.572.
  - Hindi falls most, from 0.811 to 0.422.
  - English falls from 0.911 to 0.633, and Roman Hindi from 0.878 to 0.633.
  - **For E2, E3 and the freeze (B2.8):** a layer tuned on the mini library should also be confirmed on the full library before it is kept. B will ask for that run with each one.
- **Pasted Sanskrit holds on the full library only because of the exact arm.** The dense arm alone finds 0.667 of the quotes, and fusion with the exact arm gives 0.967.
- **The keyword arms add almost nothing for English on the full library** (0.022 alone; dense alone and all four are equal at 0.633). They still add for Hindi (+0.022) and Roman Hindi (+0.044).
- **Today's weights beat the old ones on the mini library:** all four 0.900, against 0.839 with the weights of 30 November. English recovers from 0.744 to 0.911, and the fused search is now above the dense arm alone (0.872) in every group. That is E8's interim result (#133), here on the whole set.
- **The mini library's dense arm alone moved from 0.878 to 0.872** (two questions, both in Hindi) since 30 November. One arm's numbers do not depend on the weights. What changed in between is the library: D-72 replaced the private-use characters, and the 192 changed passages were embedded again.

Raw numbers, with no text: `../vedic-local/reports/b/baseline_dense_mini.json` and `baseline_dense_full.json` on the Answer laptop, as posted on #307.
