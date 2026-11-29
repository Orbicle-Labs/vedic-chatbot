# Plan: Vedic chatbot to the 16 December demo

This is the build plan. It says what we build, in what order, how we know each step worked, and what it may cost. How the system works is in [ARCHITECTURE.md](ARCHITECTURE.md). The data it rests on is in [DATA.md](DATA.md). Why each choice was made is in [DECISIONS.md](DECISIONS.md).

## Goal

A chatbot for vedicscriptures.in that answers only from the society's library of mantras and commentaries. Every point it makes names its commentator, shows the exact words it rests on, and links to the mantra. When the library does not support an answer, it says so politely and lists related mantras.

**16 December 2026 is a demo to the society's committee**, on the full library. Public launch follows, after scholar review.

## Principles

- **Hosted models only.** Claude Sonnet 5.5 writes and judges. Claude Haiku 5.5 does the small steps. Gemini Embedding 2 makes vectors. No local models and no GPU.
- **Every model is switchable by config.** A role (`plan`, `write`, `embed` ...) points at a model in `config/models.yaml`. Switching to another Claude, Gemini or GPT model is a config change plus an evaluation run.
- **No unnecessary complexity.** Start with the smallest pipeline that can answer well. Add a layer only when a number at a gate asks for it (see "Add only when a number asks for it").
- **Staged context.** Each step sees only what it needs: the planner sees the question, the selector sees short cards, the writer sees the full commentary of the chosen mantras only.
- **Streaming.** The visitor sees progress at once, the mantras found within about three seconds, and the answer point by point as each point passes its check.
- **Code holds the guarantees.** References, quotes, links and the decision to decline are made by code, never by a model.
- **Stage the spend.** Every gate runs on the full library. There is a go or no-go at about $30 of model spend, before the larger costs.

## Retrieval: what we use, and what we do not

| In use | Why |
|---|---|
| Keyword and vector search, fused by rank | Pasted Sanskrit is found by keywords (recall 0.96 in the local test). Paraphrases and Roman Hindi need meaning (keywords alone: 0.2 to 0.3, and 0.05) |
| One query-rewrite call | Hindi and English forms of the question were the largest gain in the C2 benchmark. Experiment A checks it is still needed with Gemini vectors |
| One selection call | The strongest component in C2 (41 wins, 3 losses against rerankers). Experiment B can remove it |
| Search small, read whole | Search finds a record; the writer reads that mantra's commentary |
| One support check per point | The society's workflow requires a check before an answer is shown |

Not in use: a generated question bank, study cards, chunking, a knowledge graph, agent loops, an answer cache, fine-tuned models, a separate reranker service.

## Scope for 16 December

**In:**

- Exact handling by code: references in all common styles, pasted or partial mantra text, rishi, devata and chhanda lists, word occurrence (exact pada forms), sukta names once the society confirms a list.
- Questions in Hindi, Roman Hindi, English and with Sanskrit quotes. Replies in the visitor's language; quotes in the source language.
- Answers written only from retrieved commentary, as separate points. Each point shows its commentator, its exact quote and its reference. Differing views stay separate.
- A support check on every point. A polite decline with related mantras.
- A log of every question (DB5). Approved answers served first (DB6). A minimal review page.
- A chat page that streams: progress lines, the mantras found, then points as they pass their check.

**Later, with the place each plugs in:**

| Item | Plugs in as |
|---|---|
| The society's question bank (DB3) | Rows of kind `bank_question` in `kb.vectors`, each pointing to a mantra. A hit votes for its mantra. Never a source of answer text |
| Books (DB4, DB3A) | New works and records in the same tables |
| The seven other library languages | `scope.searched_languages` in `config/app.yaml`, then embed the new records |
| Gemini or GPT for generation | One adapter module in `src/vedic/llm/providers`, then a config change and an evaluation run |
| A writer that opens passages itself (tool use), sandhi-aware word search, load test, full attack pack | After the demo |

## Milestones

Each milestone ends with a gate. Work stops at each gate and the numbers are shown. Thresholds are starting targets; the lead resets them after the first baseline.

| | Dates | Model spend cap | Status |
|---|---|---|---|
| M0 Reset, gateway, two spikes | 29 to 30 Nov | $5 | Code written and unit-tested; spikes not run |
| M1 Library and exact answers | 1 to 2 Dec | none | Code written and unit-tested; not yet run on the export |
| M2 Search and a thin streamed answer | 3 to 5 Dec | $30 in total so far | Code written and unit-tested |
| M3 Selection, checking, first real numbers | 6 to 8 Dec | $70 | Code written and unit-tested; question sets needed |
| M4 Product | 9 to 11 Dec | $80 for M4 and M5 | API, event stream, chat page and review endpoints written; review page and deployment to do |
| M5 Quality | 12 to 13 Dec | (with M4) | |
| M6 Freeze and demo | 14 to 16 Dec | $15 | |

### First run on real data

The code for M0 to M4 exists and passes its unit tests on invented data; none of it has run on the export or called a model yet. The first run, in order, with the cost of each step:

| Step | Command | Cost |
|---|---|---|
| 1. Services and tables | `uv run poe up`, `uv run poe migrate`, `uv run poe doctor` | none |
| 2. Library (M1 gate) | `uv run vedic lib build`, `uv run vedic lib check`; compare with DATA.md | none |
| 3. Indexes and exact answers | `uv run vedic index build`, `uv run vedic eval exact` | none |
| 4. Keyword baseline | `uv run vedic eval search --setup keyword` (expect about 0.38 at 10) | none |
| 5. Gateway | `uv run vedic llm ping` | under $0.01 |
| 6. Spike A: the writer on real passages | `uv run vedic ask --keyword-only --trace "..."` on 20 questions | about $1.50 |
| 7. Spike B and the pilot embedding | `uv run vedic embed run --pilot 1000` | about $1 |
| 8. Pilot search numbers | `uv run vedic eval search --setup fused-plan` (on the pilot mantras) | about $0.15 |
| 9. Full embedding, on a yes | `uv run vedic embed run` | about $10 to $20 |
| 10. M2 gate | `uv run vedic eval search --setup fused-plan`, then 40 answers read by the team | about $3 |

### M0. Reset, gateway, two spikes

- The `rebuild` branch with this plan, the docs, the model gateway (interface, Anthropic generate and stream, Google embed, config, cost log, daily cap, scripted provider for tests).
- **Spike A:** Sonnet 5.5 gets 20 Hindi, 10 Sanskrit and 10 English records with numbered sentences and 20 questions, streamed. Do the cited ids exist and support the claim? Does line-by-line parsing hold?
- **Spike B:** Gemini query and document formats, the batch interface, the cost of the pilot.
- *Gate:* both spikes pass, or a fallback is chosen. Fallback for A: Claude's native citations inside the Anthropic adapter.

### M1. Library and exact answers

- Migrations. Loader, references, names, word index, mantra-text match. `vedic lib build`, `vedic lib check`, `exact-v0`.
- *Gate:* `vedic lib check` reproduces the numbers in [DATA.md](DATA.md); a second build reports nothing to do. Reference parsing 99% or more; pasted text finds its mantra first 95% or more.

### M2. Search and a thin streamed answer

- Pilot embedding, then the full run on the lead's yes. Keyword indexes. Fused search. The plan call. Experiment A.
- `vedic ask "<question>"` streams a thin answer in the terminal: top mantras by fused rank, the writer, quotes and references by code. No selector and no check yet.
- *Gate, go or no-go, 5 Dec:*
  - On `regression360`, fused search with the plan beats keyword-only (0.38 at 10) by at least 0.15, and Roman Hindi reaches 0.40.
  - The team reads 40 thin answers to `human-v0` questions: were the right mantras found, are the answers on track?
  - Go to M3, or stop and rethink.

### M3. Selection, checking, first real numbers

- Selector. Per-point support check and `check-v0`. Decision rules. Judge and its calibration. `vedic eval run`. Experiment B.
- *Gate, 8 Dec, on dev:* an adequate set of mantras for 80% of answerable questions. No point shown with an id outside what the writer was given. The support check meets its 90% marks. First five-label numbers, with time and cost per stage.

### M4. Product

- API with the event stream, `GET /v1/mantras/{id}`, `POST /v1/feedback`. Approved answers and review endpoints. Follow-up questions. Limits, operating modes, spend cap.
- Chat page: progress lines, mantra cards, points arriving, quote and reference opening on a click, "all commentaries on this mantra", related mantras. Review page. Deployment with Docker Compose and Caddy.
- *Gate:* a question typed on a phone streams a checked answer with working links. An answer approved on the review page is served as it is on the next ask.

### M5. Quality

- A failure label on every miss; fixes in ranked order; each fix adds a test case. Add-ons whose trigger fired. Experiment C.
- A 40-question attack pack. About 100 answers read by the scholars or the team.
- *Gate:* displayed points supported in a 100-point human audit 97% or more; unanswerable questions declined 90% or more; answerable questions declined wrongly 15% or fewer; first checked point within 8 seconds and the full answer within 20, at the median.

### M6. Freeze and demo

- Run the held-out questions once. Freeze, tag `v0.1.0`, results report, committee guide. Run a 30-question demo script three times.

If time runs short, cut in this order: add-ons, the review page (approve from the command line), sukta names, the `tokens` display mode.

## Add only when a number asks for it

| Add-on | Trigger |
|---|---|
| Selector retry with new queries | 10% or more of dev questions miss at search, but a second query finds the mantra |
| Mantra-card vectors (subject lines and purports per mantra) | Adequate-set rate under 80%, and the misses are topic-level |
| A writer that opens passages itself | Theme answers still judged weak after the two above. After the demo |
| Question bank | The society sends it; test on human-written questions only |
| Another provider for a role | A switch is wanted, or the Sonnet check shares the writer's blind spots on `check-v0` |

## Experiments

One file each in `docs/experiments/`, numbers only. A gap under 0.03 on 360 questions is noise, so report questions won and lost too.

| ID | Question | Decided by |
|---|---|---|
| A | Are the Hindi and English query forms still needed with Gemini vectors? | `regression360` recall by question group |
| B | Selector on, or top mantras by fused rank? | `dev-60` labels |
| C | Read budget (8,000 or 12,000 tokens) and writer effort (`low` or `medium`) | 40 dev questions: labels, time, cost |

## Who does what

| What | Who | By |
|---|---|---|
| Anthropic and Gemini keys in `vedic-secrets/.env`; Google billing on | The lead | M0 |
| Tell the society the library text is sent once to Google for embedding | The lead | Before the full embedding run |
| `human-v0`: 100 questions, then 200, written without reading passages first | The team | 5 Dec, then 9 Dec |
| Confirm 30 real points for `check-v0`; label 50 answers for the judge | The team | 8 Dec |
| From the society: 30 to 50 real questions, the URL pattern of a mantra page, the Veda of the 515 ambiguous anthology rows, display names of works, the sukta-name list | The team asks now | Links by M4 |
| A server in India (4 CPU, 16 GB) | The team | 9 Dec |
| Chat page and review page, built against the event stream in ARCHITECTURE.md | One developer | 11 Dec |

### Points to agree with the society before the demo

- Answers come as separate points, each with its commentator and quote. That is what lets an unsupported point be removed cleanly.
- "Only from the library" means no claim without a cited passage. Putting a Sanskrit or Hindi passage into the visitor's language still uses the model's language ability.
- A theme answer is a selection of mantras on the theme, and says so.
- Replies in Hindi, Roman Hindi and English are evaluated. Replies in other languages are given but not yet reviewed.

## Cost

Estimates. M3 replaces them with measured numbers from `ops.llm_calls`.

- **Build, through the demo, one-time:** about $130 to $170 on Anthropic and $5 to $12 on Google. Almost all of it is test questions; it scales with questions run, not with library size.
- **Per question when live:** about $0.07 for a normal question, about $0.13 for a broad one, under $0.01 for an approved answer, a list answer or an early decline. The Sonnet writer is about two thirds of it.
- **Monthly, 100 visitors a day asking 5 questions each (15,000 questions):** about $1,050, plus the server. Approved answers for frequent questions bring this down.
- **Daily cap:** $40 in `config/app.yaml`, about 570 questions a day. Set it from expected traffic before the public launch.

## Risks

| Risk | Response |
|---|---|
| An evaluation nobody trusts | Human-written questions from day one, a held-out part, people reading 40 answers at the go or no-go, real questions asked for now |
| Cited but misleading: the quote exists but the claim does not follow | The per-point support check, the broken pairs in `check-v0`, the 100-point human audit |
| Writer, check and judge are the same model | `check-v0` before the check is trusted; Haiku or another provider as the check if it does better |
| Citing by sentence id goes wrong on Hindi or Sanskrit | Spike A first; fallback to Claude's native citations inside the Anthropic adapter |
| Search misses stay high | The add-ons, in order, each on its trigger |
| Time to the first point | Haiku for plan and select, the read budget, points released as they pass |
| One person carries everything | The web pages, the server and the question set go to other developers. The cut order in M6 |
