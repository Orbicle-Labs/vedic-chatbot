# E01 Vector size: 768, 1,536 or 3,072

Session, date, commit:   B, 30 November 2026. Run by session D on the Answer laptop (D-60, #124), on `main` after #125
Library and question set: mini library (14,759 passages), the 360 regression questions, each only as typed
Setup compared:          the same full-size vectors from the archive, cut to each size and set to unit length (`shorten`, checked against the API on #97), searched exactly (brute-force cosine, no quantization); the dense arm alone, and all four arms fused

The rule from `BUILD_PLAN.md` section 5: the smallest size within 0.01 of the best.

Mantra recall at 10, same-text mantras count:

| Size | Dense alone | All four fused | en | hi | hi_roman | sa_quote |
|---|---|---|---|---|---|---|
| 768 | 0.872 | 0.831 | 0.733 | 0.789 | 0.800 | 1.000 |
| **1,536** | 0.875 | **0.842** | 0.756 | 0.811 | 0.800 | 1.000 |
| 3,072 | 0.881 | 0.842 | 0.756 | 0.800 | 0.811 | 1.000 |

The group columns are for all four fused.

Cost and time: $0.0025, four embedding calls at 3,072 for the 360 questions.

Decision:                **1,536**, as `embedding.dim` in `config/pipeline.yaml` already has it. Nothing changes.

Why: fused, 1,536 equals the best (0.842). 768 is 0.011 below, just outside the rule. Alone, the three sizes are within 0.009. Every step is under the noise line for 360 questions, so the smaller index wins. 1,536 is half the storage of 3,072 for the same fused result.

What is still open: the full library is about 20 times larger, and the haystack may separate the sizes more. The archive keeps every vector at 3,072, so the server's run can try the sizes again without paying for embeddings.

Raw numbers, with no text: `../vedic-local/reports/b/e01_vector_size_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_e01_vector_size_data.py`.
