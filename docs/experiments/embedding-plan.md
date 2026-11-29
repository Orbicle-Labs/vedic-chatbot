# Embedding plan (B0.2)

Session B, 29 November 2026. Gemini Embedding 2, as decided in D-04.

**Sources, all checked on 29 November 2026.** Google's pages have moved from `ai.google.dev` to `aistudio.google.com/docs`: `embeddings`, `models/gemini-embedding-2` ("Latest update: April 2026"), `api-reference/embeddings`, `batch-api`, `pricing`, `rate-limits` and `tokens`. The SDK is `google-genai` 3.6.1, as locked in `uv.lock`. Session D's notes are in issue #3.

No fact here has been confirmed by a live call yet. The first live calls are the pilot in B1.1 (section 7).

## 1. The model

- `gemini-embedding-2`, marked "Stable". Its ID appears only in `config/models.yaml`, under `google.embedding.id`.
- Its vectors are incompatible with those of `gemini-embedding-001`. Vectors from two models never share a collection, and the archive key carries the model (section 8).
- Google says it covers "over 100 languages". Hindi and Sanskrit are not named. The baseline (B1.6) is the first measurement on our data.

## 2. The call

- Every call goes through the gateway: `await vedic.llm.embed(texts, dim=3072)`, with 1 to 100 texts per call (D0.1, issue #3).
- **No `task_type`.** Google: "With `gemini-embedding-2`, the `task_type` parameter is not supported." The task goes into the text instead (section 3). The gateway sends each text as given, and B's Embedder adds the format.
- **One vector per text.** A plain list of strings returns one combined vector: "Gemini Embedding 2 produces a single aggregated embedding for multiple inputs." The gateway wraps each text in its own `Content`. On the Gemini Developer API the SDK then sends `batchEmbedContents`, with one request per text.
- **What comes back.** The vectors come back in order. `usage_metadata.prompt_token_count` gives the tokens, which go into the archive and the cost log. The SDK response also has a `truncated` flag, and the Embedder treats a truncated text as an error.

## 3. Text formats

Each format has an ID. The ID goes into the archive key, so a changed format is re-embedded and never mixed with the old one.

| Format ID | Template | Used for |
|---|---|---|
| `doc-v1` | `title: {title} \| text: {text}` | Passages (`dense_passage`), cards (`dense_card`, B2.2), translations (`dense_translation`, B2.6) |
| `query-v1` | `task: search result \| query: {text}` | Every question form: as typed, Devanagari, English |
| `sym-v1` | `task: sentence similarity \| query: {text}` | Candidate for the questions arm (B2.1), on both sides |

- **Title.** It holds the C2 header fields: Veda, mantra reference, work name. The format is `{Veda} {reference}, {work name}`, with a comma where C2 had a bar, because a bar would clash with the `| text:` that follows. With no title, Google says to write `title: none`. Every passage has a reference, so this should not happen.
- **Text.** The stored NFC text, not the search key.
- **The questions arm (B2.1).** It compares a question with a question. B2.1 runs two setups and keeps the winner on the regression numbers:
  - *Symmetric:* the user's forms and the stored questions both in `sym-v1`. Google gives this as its similarity task, but also warns: "Do not use this for search or retrieval. It is intended for semantic textual similarity." So it must be measured.
  - *Asymmetric:* the user's forms in `query-v1`, and the stored questions in `doc-v1` with their passage's title.
- Google lists other query tasks: `question answering`, `fact checking`, `code retrieval`, `classification` and `clustering`. None is planned. `task: question answering` is a candidate for a later experiment if `query-v1` is weak on questions.
- The template strings live in one module in `src/vedic/search`, next to their IDs.

## 4. Vector size

- Every vector is requested at 3,072, the default size, which Google always returns normalised. It is archived at that size.
- Qdrant loads the first `embedding.dim` values (1,536 in `config/pipeline.yaml`), divided by their length so they are unit vectors again.
- **Why the shortening is sound.** Google says the model is trained with Matryoshka representation learning, that `outputDimensionality` truncates "from the end", and that Gemini Embedding 2 "auto-normalizes truncated dimensions (e.g., 768, 1536)". So our shortened vector should equal the API's vector at the same size.
- **The check, part of B1.1's done-when line.** Embed 20 texts at 3,072 and at 1,536. Every pair of our shortened vector and the API's vector must have a cosine of at least 0.9999.
- **Google's quality figures** (MTEB) by size: 2,048 gives 68.16, 1,536 gives 68.17, 768 gives 67.99, 512 gives 67.55, 256 gives 66.19 and 128 gives 63.31. E01 measures the sizes on our data.
- **Disk.** A vector of 3,072 float32 values takes 12,288 bytes.

| Set | Vectors | Archive size |
|---|---|---|
| Mini library passages | about 10,000 | about 125 MB |
| All passages | about 250,000 | about 3.1 GB |
| Cards | 20,380 | about 250 MB |
| Questions of the sets | count from A | about 12.3 GB per million |

If the questions run into millions, B2.1 decides whether to store them as float16.

## 5. Limits

- **Input.** At most 8,192 tokens. Google: "The system silently truncates inputs that exceed this limit." The page does not say whether the limit applies per text or per request.
  - The SDK sends one request per text, so we expect the limit to apply per text.
  - **Pilot check:** a text embedded alone and the same text embedded among 99 others give the same vector (cosine at least 0.9999).
- **Our texts** are far shorter: passages run about 500 characters. The Embedder refuses any formatted text over 8,000 characters, which would mean the chunking went wrong, and it fails on the `truncated` flag.
- **Texts per request.** Google gives no maximum. The gateway allows 100.
- **Rate limits** apply "per project, not per API key". Google publishes no RPM or TPM figures for embedding models. The live limits are shown in AI Studio, on the rate-limit page.
- **Tiers:**
  - Free.
  - Tier 1: a linked billing account.
  - Tier 2: $100 paid, plus 3 days.
  - Tier 3: $1,000 paid, plus 30 days.
- **Batch enqueued tokens.** The row is named "Gemini Embedding", and the page does not say whether it covers `gemini-embedding-2`. Tier 1 allows 500,000, Tier 2 5,000,000 and Tier 3 10,000,000.
  - At Tier 1, all passages (about 75 million tokens) would need about 150 jobs of at most 500,000 tokens each, queued in turn. At Tier 2 they would need about 15.
  - **The tier must be known before the full library is embedded.**

## 6. The batch interface

- The SDK call is `client.batches.create_embeddings(model=..., src={"inlined_requests": [...]} or {"file_name": ...}, config={"display_name": ...})`, which is REST `asyncBatchEmbedContent`. B uses it only through the gateway (D1.1).
- **Input.** Inline requests must stay under 20 MB. A JSONL file can be up to 2 GB, uploaded through the File API, with 20 GB of file storage. At most 100 batch jobs run at once.
- **Matching results.** Each item carries a user key: "The user-defined key is used in the response to indicate which output is the result of which request."
  - Inline results come back in `dest.inlined_embed_content_responses`.
  - The page does not show the JSONL line shape for embeddings.
- **Job states:** pending, running, succeeded, failed, cancelled, expired. The target turnaround is 24 hours, "in majority of cases, it is much quicker". A job expires after 48 hours pending or running.
- **Price:** 50% of the standard price. Batch is not offered on the free tier.
- **A contradiction to settle.** The page's top callout says "This feature is currently only available with the generateContent API", yet its own section documents batch embedding, and the SDK has the call. One small embedding batch job settles it before any bulk job.
- **Resuming.** Our item key is the archive key (section 8). A result is stored under its key, so a job that fails or expires can be sent again with only the items still missing.

## 7. Price and estimates

- **Price:** $0.20 per million tokens standard, $0.10 in batch, the same as `config/models.yaml`.
- **Free tier:** standard calls are "Free of charge", but "Used to improve our products: Yes". The paid tier says "No". **No library text may be embedded on the free tier.**
- **Tokens per passage.** Google's rule of thumb is about 4 characters per token, for English. Nothing is said about Devanagari, which probably takes more tokens per character. Until the pilot measures it, the estimates use 300 tokens per passage, which is cautious. C2 counted 203,686 passages at 300 tokens each with bge-m3's tokenizer.

| Run | Items | Tokens (estimate) | Standard | Batch | Limit in the track file |
|---|---|---|---|---|---|
| Pilot | 200 passages | about 60,000 | about $0.01 | | |
| Mini library passages | about 10,000 | about 3 million | about $0.60 | about $0.30 | $2 |
| All passages | about 250,000 | about 75 million | about $15.00 | about $7.50 | $15 |
| Cards | 20,380 | about 8 million, at 400 each | about $1.60 | about $0.80 | $3 |
| Questions of the sets | count from A | 30 each | $6 per million questions | $3 per million | $30 |

- **The mini library** goes through plain calls, which are fast and well under the limit.
- **All passages** at the standard price would hit the $15 limit, so they go through batch.
- **The pilot** comes first: 200 mini-library passages through plain calls. It measures tokens per character by language from `prompt_token_count`, and checks the formats, the shortening (section 4) and the per-text limit (section 5). Every estimate above is recomputed from its numbers and shown before the human's yes.

## 8. The archive

- It lives in `../vedic-local/work/vectors`, and session B is its only writer.
- **The key** is the SHA-256 of `model ID | format ID | 3072 | exact text sent`, where the text is the NFC text after formatting. A second run finds the key and pays nothing (rule 10).
- Each vector is stored with its key, model, format ID, size, token count and date, as 3,072 float32 values.
- B1.1 decides the file layout, the shards and the index.

## 9. Before any real call

- The key must be on a paid tier with billing linked, and the human confirms this. At the time of writing, session D reports `API_KEY_INVALID` from the Answer laptop (issue #3).
- `vedic embed` prints the item count, the token estimate and the cost estimate, and waits for a yes before any run over $1.
- B sends session A a HEADS-UP before a paid run, because every tab on the laptop draws on one daily cap.

## 10. Questions for session D

They are asked on the `to-d` issue that follows this plan, and B0.2 is ticked when D confirms.

1. `embed(texts, dim=3072)` returns full vectors, one per text, plus `prompt_token_count`, and it raises when Google reports a text as truncated.
2. The gateway sends one request per text inside `batchEmbedContents`, so the 8,192-token limit is per text.
3. Batch (D1.1): items carry B's own keys, and results come back by key. The job ID can be stored, so a job resumes after a crash. Tokens and cost are logged. One small embedding batch job settles the "only generateContent" callout. When does D1.1 land?
4. How many `embed` calls B may run at once on the plain path.
5. The key's tier once billing is fixed, and whether the gateway can refuse library text on the free tier.
6. Whether the gateway offers a free token count. If not, estimates come from the pilot's measured tokens per character.
