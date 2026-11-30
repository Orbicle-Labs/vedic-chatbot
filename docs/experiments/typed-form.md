# The dense arm on the typed question only (B3.3, #156, #158)

Session, date, commit:   B, 30 November 2026. Run by session D on the Answer laptop (D-60, #158), on `main` after #157
Library and question set: mini library, 100 regression questions (the first 25 of each group by question ID), each through session C's understand step
Setup compared:          today's arms and weights, fused. The keyword arms run on all forms in both setups. The dense arm runs on all three forms (the question as typed, its Devanagari form and its English form), or on the question as typed only

Why: the dense arm adds about 0.9 s to search, all of it the embedding of the question's forms. That embedding can start only after the understand step (about 1.8 s) has written the forms (#156). The question as typed is known at once. If its vector alone ranks as well, it can be embedded while understand runs.

The rule, written before the run (#156): if the typed question alone is within 0.01 of all forms, the dense arm runs on it.

Mantra recall at 10, same-text mantras count:

| Dense arm on | all 100 | en | hi | hi_roman | sa_quote |
|---|---|---|---|---|---|
| all forms | 0.88 | 0.96 | 0.80 | 0.76 | 1.00 |
| **the typed question only** | **0.87** | 0.92 | 0.76 | 0.80 | 1.00 |

Each difference is 1 to 4 questions of 25, under the noise line for 100 questions (about 0.06). All forms are ahead by one question of 100.

Cost and time: $0.0159 for 103 calls (C's understand step and the embeddings), 3 min 45 s.

Decision:                **The dense arm runs on the typed question:** `embedding.query_forms: typed` in `config/pipeline.yaml`.

How it saves time:
- `PipelineRetriever.prepare(question)` starts the typed question's embedding at once.
- Session C calls it as a question arrives, in parallel with the understand step.
- At search time the dense arm uses that vector, with no wait, if the text is the same. Otherwise it embeds then.
- The calls are fewer, not more: one text a question instead of three.

**The time saved (C on #156, ten live questions on the mini library, with `prepare` called just before understand's model call):**

| Stage, median | Before | Embedding started early |
|---|---|---|
| search | 0.98 s | **0.05 s** |
| first sentence shown | 8.48 s | **7.95 s** |

Search is back to its keyword-only time: the prepared vector is ready every time search starts. The first sentence gains less than 0.9 s because the two model calls around it ran slower in that run, which is noise at ten questions.

What is still open: the scholars' set (B2.10) checks the recall again.

Raw numbers, with no text: `../vedic-local/reports/b/typed_form_mini.json` on the Answer laptop. The test that makes them: `tests/integration/search/test_typed_form_data.py`.
