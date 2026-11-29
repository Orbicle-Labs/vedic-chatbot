# Architecture

How the chatbot works, where each part lives, and how it scales. The plan and its milestones are in [PLAN.md](PLAN.md); the reasons for each choice are in [DECISIONS.md](DECISIONS.md).

## The shape of it

```text
                    offline (rerunnable, keyed by hashes)
  Excel export ──► vedic lib build ──► Postgres lib.*  ──► vedic index build ──► keyword indexes, lookups
                                              │                                  (vedic-local/work/index)
                                              └──────► vedic embed run ──► kb.vectors (pgvector)

                    online (stateless workers)
  chat page ──POST /v1/ask──► FastAPI ──► answer pipeline ──► model gateway ──► Claude / Gemini
      ▲                          │               │
      └──── server-sent events ──┘               └── Postgres (library, vectors, logs, approved answers)
```

One Postgres 17 with pgvector holds everything shared. One Python service (FastAPI) serves the API and the chat page. Every model call goes through one gateway. Every pipeline stage is a plain function.

## Packages

| Package | Holds |
|---|---|
| `vedic.core` | Settings and typed config, IDs, text rules (NFC, cell cleaning, sentence split, tokenizer), name keys across scripts, database engines, logging |
| `vedic.contracts` | Frozen values passed between stages (`Plan`, `Record`, `Point`, `Quote`, `Reference` ...) and the stream events |
| `vedic.library` | The Excel export to `lib` tables (`build`, `loader`, `store`), counts (`report`), reading at answer time (`read`) |
| `vedic.search` | Keyword indexes (`keyword`, `indexes`), vectors (`vectors`, `embed`), rank fusion (`fusion`), the fused search (`search`) |
| `vedic.answer` | The pipeline (`pipeline`), exact resolvers (`refs`, `resolve`), model steps (`steps`), read (`read`), write parser (`write`), quotes and references (`cite`), fixed texts (`messages`), approved answers (`approved`) |
| `vedic.llm` | The model gateway, provider adapters, prompts, cost log, daily cap, reply cache |
| `vedic.ops` | Question log, rate limit and operating mode, review and feedback |
| `vedic.api` | HTTP endpoints and the event stream |
| `vedic.evals` | Question sets, exact-v0, search recall, answer runs, judge, history |
| `web/` | The chat page (plain HTML, CSS, JavaScript) |

The command line (`vedic ...`) is in `vedic.cli` and in each package's `cli` module.

## Data model

| Table | One row per | Notes |
|---|---|---|
| `lib.works` | Commentary work (one Excel file) | Language, the Vedas it appears in, whether it is searched |
| `lib.mantras` | Mantra | Text with and without accents, pada text, deity, seer, metre, same-text group |
| `lib.records` | One work's commentary on one mantra | `record_id = work|mantra|occurrence`; `text_hash` of its fields |
| `lib.fields` | Column of a record | Role (subject, purport ...), language, column name, text |
| `lib.data_issues` | Row held back | Ambiguous or unknown reference, empty, duplicate, dropped cell |
| `lib.builds` | Library build | Fingerprint of the export, config and rules; counts |
| `kb.vectors` | Embedded item and model | `halfvec(1536)` with an HNSW cosine index; keyed by item and model, carrying the text hash |
| `qa.approved_answers` | Approved answer (DB6) | The points as shown, the mantras, who approved |
| `ops.ask_log` | Question (DB5) | Opened on arrival, closed with the decision, points, models, timings, cost |
| `ops.llm_calls` | Model call | Role, model, tokens, cost, time, status. Never text |
| `ops.feedback` | Visitor rating | Linked to the question |
| `ops.flags` | Setting | The operating mode |

Sentences are not stored: `vedic.core.text.sentence_spans` splits a field at read time, and its rule version is logged with every answer.

## Offline jobs

| Command | Does | Cost |
|---|---|---|
| `vedic lib build` | Reads the export; writes `lib` in one transaction. Nothing to do when the fingerprint is unchanged | None |
| `vedic index build` | From `lib`: a keyword index over one document per mantra (text, pada, all searched commentary), one over mantra text only, deity/seer/metre names, pada words. Written to a new folder; `CURRENT` points at it | None |
| `vedic embed run [--pilot N]` | One vector per searched record without a vector for its current text. Prints size and cost, waits for a yes | About $10 to $20 for the library |

A rebuild of the library keeps every vector whose record text did not change.

## Answering a question

| Step | What | Who | Sees |
|---|---|---|---|
| 1 | Limits and operating mode; open the log row | Code | |
| 2 | **Resolve**: a mantra reference, pasted mantra text, or a list question (deity, seer, metre, word). A list is answered from the indexes with no model | Code | The question |
| 3 | **Plan**: reply language and script, standalone question, Hindi and English forms, up to 3 queries, follow-up mantras, flags `out_of_scope`, `unclear`, `broad`, `wording` | `plan` (Haiku) | The question and the last 3 turns |
| 4 | **Approved answer**: nearest approved question by vector, then a same-meaning check; a match is served as it is | `embed`, `approved_match` | Two questions |
| 5 | **Search**: each query form by keywords (mantra documents) and by vectors (records), fused by reciprocal rank, top 30 mantras | Code, `embed` | |
| 6 | **Select**: keep up to 4 mantras (6 if broad) and say whether they can answer | `select` (Haiku) | 30 short cards: reference, deity, a 300-character snippet |
| 7 | **Read**: the kept mantras' commentary as passages `[P1]` with numbered sentences `[P1.2]`, by role tier and reply language first, within 12,000 tokens | Code | |
| 8 | **Write**, streamed: `ANSWER` or `NO_SUPPORT`, then one point per line ending with sentence ids | `write` (Sonnet) | The passages only |
| 9 | **Check** each point as its line completes: code checks, then one support check | Code, `verify` | The point and its cited sentences with one neighbour each side |
| 10 | **Release** each supported point, in order, with commentator, exact quote, reference and link built by code. Close the log row | Code | |

A named mantra skips search and selection. A follow-up ("more on the second mantra") resolves in the plan step to mantras shown earlier.

### Decisions made by code

- **Decline** when the plan says out of scope, the selector says the mantras cannot answer, the writer says `NO_SUPPORT`, or no point survives the checks. A decline lists related mantras.
- **Clarify** when the plan says unclear, or a reference fits several mantras.
- **List** for deity, seer, metre and word questions.
- A **broad** answer is headed "Selected mantras on this theme".

### Guarantees held by code

- A point with no sentence id, or citing an id the writer was not given, is dropped.
- A quote is the stored text of the cited sentences, so it is exact by construction.
- References, links and commentators are rendered from ids. A point whose own text names a mantra it does not cite is dropped.
- A point the support check does not confirm is dropped and logged.
- Every question writes one `ops.ask_log` row; every model call one `ops.llm_calls` row.

## The event stream

`POST /v1/ask` with `{"question": "...", "session_id": "...", "history": [{"question": "...", "mantra_ids": [...]}]}` returns `text/event-stream`. The page keeps the history; the server keeps no session.

| Event | Data | Shown as |
|---|---|---|
| `stage` | `{"stage": "plan", "status": "start"}` | A progress line |
| `mantras` | `{"mantras": [{"mantra_id", "reference": {"display", "url"}, "text", "devata"}], "note", "total"}` | Mantra cards (about 3 s in); `note` heads a broad or list answer |
| `point_delta` | `{"index", "text"}` | The point being written (only when `stream.mode: tokens`) |
| `point` | `{"index", "point": {"claim", "quotes": [{"commentator", "lang", "text", "reference"}]}}` | One checked point; quote and reference open on a click |
| `related` | `{"references": [...]}` | Related mantras |
| `done` | `{"request_id", "decision", "message"}` | End; `message` is the decline, clarify or list text |
| `error` | `{"request_id", "message"}` | A safe message |

`decision` is one of `answered`, `listed`, `approved`, `declined`, `clarify`, `blocked`. The models are in `vedic.contracts.models`.

Other endpoints: `GET /v1/mantras/{id}` (a mantra and all its commentaries, no model), `POST /v1/feedback`, and, with the `X-Admin-Token` header, `GET /v1/review/recent`, `POST /v1/review/approve`, `POST /v1/review/mode`.

## The model gateway

`vedic.llm.Gateway` is the only way to a model. Code names a role; `config/models.yaml` names the model:

```yaml
roles:
  plan:   { model: haiku,  max_tokens: 1500, effort: low }
  select: { model: haiku,  max_tokens: 1000, effort: low }
  write:  { model: sonnet, max_tokens: 6000, effort: medium }
  verify: { model: sonnet, max_tokens: 1500, effort: low }
  judge:  { model: sonnet, max_tokens: 3000, effort: high }
  embed:  { model: gemini-embed }
```

- `generate(role, system=, user=, schema=)` returns one reply (decoded JSON with a schema); `stream(role, ...)` yields text; `embed(texts, purpose=)` returns vectors.
- Adapters: `providers/anthropic.py` (generate, stream, structured output, effort, server-side fallback) and `providers/google.py` (embeddings). A Gemini or OpenAI text adapter is one more module with the same two methods.
- Before each call the gateway checks today's spend in `ops.llm_calls` against `spend.daily_cap_usd`, across all workers. After each call it records tokens, cost and time.
- With a `ResponseCache` (evaluation runs), a reply already paid for is reused and logged as `cached`.
- Unit tests use `ScriptedProvider`; nothing in CI calls a model.

## Scaling and deployment

- **Stateless workers.** Shared state (library, vectors, logs, spend, rate limits, approved answers, mode) is in Postgres. Keyword indexes are read-only files loaded per worker (memory-mapped). Scale by `uvicorn --workers N` and more machines behind the proxy.
- **Async throughout the request path.** Model calls, database reads and the stream are async; keyword search runs in a thread; point checks run concurrently while the writer streams.
- **Database.** One HNSW index over 157,000 vectors of 1,536 dimensions (half precision) answers in milliseconds. Connection pools are per worker (`VEDIC_PG_POOL_SIZE`).
- **Zero-downtime index updates.** A new index build writes a new folder and then switches `CURRENT`; workers pick it up on restart.
- **Cost control.** The daily cap stops paid calls; `approved_only` mode serves approved answers and exact replies only; `off` closes the service.
- **Deployment for the demo:** one server (4 CPU, 16 GB) with Docker Compose (Postgres, the API) behind Caddy for TLS. Logs as JSON (`VEDIC_LOG_JSON=true`).

## Privacy and safety

- No IP address is stored: rate limits use a hash that changes daily.
- Question text is kept for `logging.keep_question_text_days`.
- Keys live in `vedic-secrets/.env`, never in the repo or the logs.
- The chat page holds no key and no rule; everything it shows comes from the API.
- The library text is sent to Google once, for embedding, and to Anthropic per question (the kept passages); the society is told this before launch.
