# Session B. Search

| | |
|---|---|
| Laptop | Data |
| Tab name and branch | `B`, on the branch `data` |
| Commit messages start with | `B` and the task ID, as in `B1.3 keyword: ...` |
| Same folder | Session A, Library and knowledge, in the tab `A`. Reach it by message |
| Other laptop | Sessions C and D. Reach them by an issue with the label `to-c` or `to-d` |

**Mission.** Given an understood question, return the passages most likely to answer it. You own every way of searching, the fusion, the pool and the selector. You also run the experiments that decide which layers stay on.

**You own:** `src/vedic/search`, its test folders in `tests/unit` and `tests/integration`, `prompts/select`, `config/pipeline.yaml` (changes need test numbers and the other developer's approval), and your files in `docs/experiments`.

**You provide:** `Embedder`, `SearchArm`, `Retriever` and `Selector` from `vedic.contracts`. C and D get them when the Data laptop's pull request reaches `main`.

**You consume:** passages and graph queries from session A, in the folder and the database you share, as soon as A saves them. The gateway from session D and `Understanding` from session C, through `main`.

**Start from:** `legacy/c2/common/fusion.py`, `legacy/c2/C/retrieval.py` (keyword tokenizer and search), `legacy/c2/B/c5_rerank.py` and `rerank_models.py` (the Haiku selector).

**In the shared folder:** you are the only writer of the Qdrant collections, the keyword index files and `vedic-local/work/vectors`. Send A a HEADS-UP before a reload. When A sends a HEADS-UP about a re-ingest, pause your runs until A says it is done. A's files sit in this same folder. Read them when you need to, and never change them.

Tick a task's box when its "done when" line is true, and save the track file with the task's last commit.

## Phase 0. Setup (24 to 25 Nov)

- [x] **B0.0 Session ready.** In the tab named `B`, on the branch `data`: `uv run poe doctor` passes, session A has answered your HELLO, and you tick this box and save it with `uv run poe save "B0.0 session ready"`. *Done when:* the box is ticked on `main`, after the laptop's first pull request.
- [x] **B0.1 Port the keyword tokenizer and the fusion.** *Done when:* unit tests pass on invented text in Devanagari and Latin.
- [x] **B0.2 Embedding plan.** Read Google's current embeddings documentation. Write down the call, the query and document formats, limits, the batch interface, the price and how vector size is chosen. *Done when:* the plan is saved as `docs/experiments/embedding-plan.md`, and session D has confirmed on an issue with the label `to-d` that the gateway can serve it.

## Phase 1. Baseline (26 to 30 Nov)

- [x] **B1.1 Gemini embedder.** Single and batch calls through the gateway, run with the command `vedic embed`. Every vector is requested at 3,072 dimensions and archived in `../vedic-local/work/vectors`, keyed by text hash, model and format. *Done when:* embedding the mini library twice costs money once, and our own shortened vector matches the API's vector at that size on 20 texts.
- [x] **B1.2 Qdrant.** Collections with aliases, cosine distance, 8-bit quantization with rescoring, payload indexes on mantra, work, language and Veda. *Done when:* `vedic index load --collection passages --scope mini` works from the archive with no paid call.
- [x] **B1.3 Keyword indexes.** One for Devanagari text, one for English, routed by the script of each question form. *Done when:* a Devanagari form never searches the English index.
- [x] **B1.4 Exact lookup.** A reference parser for all four Vedas in Hindi, English and Roman forms, with Devanagari digits. Then pasted mantra text: exact key match, then near match over mantra and pada text. *Done when:* 200 invented reference strings parse correctly, and mantra recall is reported for the questions that quote Sanskrit words.
- [x] **B1.5 Retriever and selector.** Arms run in parallel on the three forms. Fusion at mantra level. The pool. The Haiku selector with a fixed output shape. *Done when:* it is on `main`, and session C calls `retrieve` and `select` on the Answer laptop's mini library.
- [x] **B1.6 Baseline numbers.** Run the regression set on the mini library, then on the full library. *Done when:* the numbers are in `docs/experiments/baseline.md` next to the C2 figures for bge-m3 (mantra recall at 10 of 0.74 on the test corpus, and 0.50 to 0.52 on the full library).

## Phase 2. Layers and experiments (1 to 5 Dec)

- [x] **B2.0 Family settings (D-56, #55).** Two settings in `config/pipeline.yaml`: the family the writer reads around each selected passage (`record` by default, or `mantra`), and the limit on what the writer reads. The names are agreed with session C on an issue with the label `to-c`. The pool and the selector stay as they are. *Done when:* the settings are in `config/pipeline.yaml` with C's written OK, and a test reads them.
- [x] **B2.9 Who notices a list question (D-54, #55).** Agree with session C whether the understand step or a lookup of B's notices a question that asks for a list by a deity, seer or metre name, or by a word. *Done when:* C's written OK is on an issue, and B's side, if it is a lookup, is built and tested.
- [x] **B2.1 Questions index.** Embed the questions of the sets in batch and add the `dense_question` arm. It compares a question with a question, so try the symmetric format against the query format. *E2 ran on the mini library's sets (4 Dec, #284) and keeps the arm at weight 2.0: +0.032 against the rule's 0.03 (`docs/experiments/E02-sets.md`). `query-v1` is kept, because it reuses the visitor's vector; `sym-v1` was not tried, because it would add a call to every answer. The load now passes every set question through D's injection filter and refuses while the filter is not ready (ARCHITECTURE 13, #168). The switch-on is part of B2.8.*
- [x] **B2.2 Cards index.** `dense_card` and `kw_card`. *When a dense arm of sets or cards comes on:* `fusion.without_dense` must look at every dense arm, not only `dense_passage` (A on #145), and each arm set gets its own measured weights. *Code built (2 Dec), off, and the fallback now looks at every dense arm. E3 ran on the mini library's cards (4 Dec, #284) and drops both arms for now: +0.027 against the rule's 0.03 (`docs/experiments/E03-cards.md`). Again on top of the sets (4 Dec): +0.011, and +0.021 at best of the five settings best on tune, a clear drop. If they ever come on: D's injection filter on the card documents first (#168; A on #251).*
- [x] **B2.3 The pool.** Add twin works and same-text mantras. Test E4 needs the `sanskrit100` set from session D by Wednesday 2 December.
- [x] **B2.4 Roman copy.** A simplified Roman form of every Devanagari passage, and the `kw_roman` arm.
- [x] **B2.5 Hindi stemming test.**
- [x] **B2.6 Translations test** on the mini library. *If E7 keeps it:* both dense arms should share one query embedding per question form, not two (A on #149).
- [x] **B2.7 Experiments E1 to E9** from `BUILD_PLAN.md` section 5. *Done when:* each has a file in `docs/experiments` with its numbers and a keep or drop. *All nine have theirs: E2 on 4 Dec (kept, #284), E3 on 4 Dec (dropped for now, #284), E8 interim (B2.10), E9 closed on #231.*
- [x] **B2.8 Freeze pipeline version 1.** After B2.7. *Frozen on 5 Dec, in `config/pipeline.yaml`:*
  - *`version: 1`, and `dense_question` on at 2.0 (E2), after D's mini questions load through the filter at 0.7 (#284, 7429780862: 148,202 texts, 1 of 74,102 sets left out, 0 unchecked);*
  - *the cards stay off (E3 on top of the sets), and so does E8b's keyword floor (dropped, #363). Select stays on prompt 1 (v3 not kept, #363);*
  - *recorded in `docs/VERSIONS.md` and in RUNBOOK section 14 (#373).*
- [ ] PARKED #61 **B2.10 Search numbers on `human-v0` (D-55, #55).** When session D's `human-v0` exists, report B's search numbers on it too, by question group and on the full library, next to `regression360`.

## Phase 3. Themes and speed (6 to 10 Dec)

- [x] **B3.1 Theme retrieval.** From topics to mantras, ranked by tag strength, number of works that agree, and search rank. *Built (5 Dec): `vedic.search.themes.topic_finder(scope)` reads every tag once from A's `mantras_for_topics` (e065155) and answers C's `TopicMantras` hook. The search rank joins in C's `choose_mantras`. The tags are on A's current topic list: `v1-draft` today, then `v1` when #109's import lands, with no change in B. C wires it in `build_services`.*
- [x] **B3.2 Second search round.** `retrieve_more` takes the gaps the checker found. *Covered by C's design (#127):* `src/vedic/answer/deep.py` (`gap_parts`, `next_mantras`) takes the next mantras of the part's own search; the gap round ran once in about 100 live deep answers. If `themes50` shows gaps more often, C asks for `retrieve_more(understanding, exclude_mantras, k)` on a new issue.
- [ ] PARKED #409 **B3.3 Speed.** Parallel arms, reused connections, a cache for question vectors, quantization and index settings. *Done when:* search plus selection has a measured median and 95th percentile on the server.
- [ ] PARKED #409 **B3.4 Load test.** Ten users at once, 100 questions.
- [ ] PARKED #436 **B3.5 The filter's kept scores (the lead's word through L, #435, 7 Dec; put off by the lead until the prototype is approved, #436).** *Kept: the store and the scoring loop (`guard_scores.py`, 24 tests), saved, called by nothing. Not built: the wiring into `vedic index load` and `vedic index score`. For the wiring (`docs/AFTER_PROTOTYPE.md` 3.1, D's 7483559931 on pull request 438): call `content.check_many`, which falls back to `check`, and keep nothing when `fingerprint_of` gives none. The scoring step takes the passages from the sets' store, so a scoring machine needs no database (7483342360). A's cross-check of landing 80 (7492369756) found two faults to mend first, both checked on invented values:*
  - *D's real fingerprint, `prompt-guard-2-86m/sha256:<hex>/window512-stride64`, holds `/` and `:`, so `ScoreStore` refuses it. Name the file by `text_key(fingerprint)`, write the fingerprint as its first line and check it on every open, and test with D's `fingerprint_from`.*
  - *Every open drops a cut last line, a reader's too. A second open while a writer is mid-chunk cuts the writer's line, and the next open refuses. Allow one writer, by a lock file created with `"x"`; only the writer truncates; a reader skips a cut tail in memory.* The full library's questions load on the server only writes. The set texts are scored once, possibly on another machine, and the scores are kept: a store keyed by the SHA-256 of the scored text and session D's guard fingerprint, with the threshold applied at load time. A free `vedic index score` scores only the texts that have no kept score, with a thread limit, so it can run beside the API. *Done when:* `vedic index score` and `vedic index load` use the store on D's `check_many` and fingerprint, with tests on invented text, and the store's figures are on #38.

## Paid runs

| Run | Limit |
|---|---|
| Embedding the mini library | $2 |
| Embedding all passages | $15 |
| Embedding all questions | $30 |
| Embedding cards | $3 |
| Selector and experiment runs | $10 a day |

Every run prints its estimate first and waits for a yes. Send A a HEADS-UP before a paid run, because every tab on the laptop draws on one daily cap.

## Kickoff prompt

For manual mode only: one task, under the developer's eye, with a yes at each step. In a phase, the developer pastes `docs/PHASE_PROMPT.md` into the tab `B` instead, and this prompt is not used. To use it, close the old conversation first, then name the new one with `/rename B`.

```text
You are session B, Search. You run in the Claude Code tab named B on the
Data laptop. Session A (Library and knowledge) works in this same folder at the same time, in the tab
named A.

1. Read CLAUDE.md, docs/WORKFLOW.md, docs/ARCHITECTURE.md sections 6.2 and 7,
   docs/EVALUATION.md and docs/tracks/B-search.md.
2. Run "uv run poe doctor" and "uv run poe status". The laptop must be data and the
   branch must be data. If not, stop and tell me. Files listed under another session
   are that session's work in progress. Leave them alone.
3. List the sessions you can message. Tell me the name you answer to, which must be B,
   and find the session named A in this same folder. If a name is wrong or A is missing,
   tell me (SETUP.md part 6 has the fix) and carry on. Message A only when
   docs/WORKFLOW.md section 6 says so. A HELLO is sent only in the task "Session ready".
4. Run "gh issue list --label to-b --state open" and tell me what the issues ask.
5. Take the first unticked task in docs/tracks/B-search.md and follow the task loop in
   docs/WORKFLOW.md section 4. Read the legacy files the task names before you write
   anything. Show me your plan and wait for my yes.
```

## Phase log

### Phase 1, from 29 November. B is the Data laptop's lead tab. Budget 0

- **B0.2 ticked** before the phase was worked out. Its done-when line was true: the plan is `docs/experiments/embedding-plan.md` (280512d), and D confirmed on #5. D's differences, for B1.1:
  - The token count comes back per call only. For tokens per text in the pilot, send one text per call.
  - The gateway refuses a text over 8,192 characters before the call. Tell D if the pilot shows Devanagari above 1 token per character.
  - At most 4 `embed` calls at a time, at most 100 texts each.
  - Batch (`submit_embed_batch`, keyed items, a resumable job file) comes later in D1.1.
  - `providers.gemini_paid_tier` in `config/app.yaml` is false, so the gateway refuses every live Gemini call. The lead sets it when the key is on a paid tier (#12). On the developer's word: no live Gemini call until the lead says the key is in.
- Open for B in #11: the paryaya-0 follow-up of B1.4, the B1.4 numbers for the landing, B1.3 as planned there.
- **Landing #22** merged as 5ef8d07 (A0.1 to A0.3, B0.1, B0.2, B1.4 with the paryaya-0 follow-up e6edc24). Notice to C and D: #23. Answered on the bus: #14 (OK for C0.2), #18 (hook tests on this laptop, 5 passed), #16 (X has no tab before 1 December).
- **B1.1 plan.** `vedic.search.embed`: the formats of the embedding plan (`doc-v1`, `query-v1`, `sym-v1`), passage titles, the archive key `content_hash(text, format, model, 3072)`, our own shortening. `vedic.search.vectors`: the archive in `../vedic-local/work/vectors/<model>/`, shards of float32 rows with a JSON list of keys, read with mmap. The embedder sends at most 4 calls at a time of at most 100 texts, skips every archived key, and writes the tokens and cost of each call. `vedic embed` follows the `--max-usd` contract of rule 4: `shortening-check` on 20 invented texts, and `passages --scope` once A's passage query exists. Tests in replay mode. The live steps (the shortening check and the mini library run twice) wait for #12 and a budget.

- **B1.1 result so far.** `vedic.search.vectors` (9ae2cce), `vedic.search.embed` and `vedic embed shortening-check` (9b6c553), 29 tests in replay mode or with a fake gateway call: a second run over the same items makes no call, at most 4 calls run at once, a failed call keeps the waves before it, and the `--max-usd` contract holds (`0` prints only the estimate, a ceiling below the estimate is refused, no ceiling and nobody to type refuses, an empty answer is not a yes). `uv run vedic embed shortening-check --max-usd 0` passes the budget gate and estimates at most $0.0006.
  - **Parked on #12**, because no live Gemini call is allowed until the key is in, and the budget is 0: `uv run vedic embed shortening-check --max-usd 0.01` (20 invented texts at 3,072 and 1,536), then the mini library twice.
  - **Waits for A1.4**: `vedic embed passages --scope mini|full`, which reads A's searched passages through `vedic.db`. A counts 301,730 searched passages in the export, not about 250,000 (#10). At one token per character that bounds all passages near $33 standard and $17 batch, above the $15 limit in "Paid runs". The pilot measures the real tokens per character first, and the estimate decides whether the full run is parked for the lead.

- **Landing #26** merged as da478ce (A1.1 migration 0002, A1.2 ingest code, B1.1 archive). Notice: #29. Then a sync brought #24 and #27 in (the gateway's batch, also for Gemini embeddings): 810 passed.
- **B1.3 plan**, taken before B1.2 because B1.2's done-when needs archived vectors, which wait for #12. `vedic.search.keyword`:
  - `split_by_script(form)`: Devanagari words search the `deva` index (`hi` and `sa` passages), Latin words the `en` index (`en` passages), digit-only tokens join every side that has words. So a Devanagari form never searches the English index (the done-when line). A passage never covers two languages (A on A0.3).
  - bm25s 0.3.16, Lucene k1 1.5 and b 0.75, as C2. Passage text only, no header (ARCHITECTURE 4.2). Only hits with a score above 0, because bm25s returns zero-score documents for unknown words. Ties in passage order.
  - Builds under `../vedic-local/work/indexes/<scope>/kw_<script>/<build>/` with a manifest (tokenizer version, parameters, count, fingerprint of the passage IDs), switched by writing `current.json` atomically, loaded with mmap.
  - `KeywordPassageArm` named `kw_passage`: one ranked list per form and script.
  - `vedic index keyword --scope` waits for A's passage query (A1.4). HEADS-UP to A before the first real build.
- **B1.3 result.** `vedic.search.keyword` with 15 tests on invented passages in Hindi, Sanskrit, English and Gujarati. The done-when test runs three Devanagari forms through the arm with a spy on each index: the English index is never asked. A Latin question reaches both indexes through C's Devanagari and English forms. Words in another script, such as Gujarati, search nothing. Builds save, load and switch. Ticked: the done-when line is true. Building the real indexes is one call of `build_indexes` on A's searched passages, wired into `vedic index` with B1.2 when A1.4 is on this laptop. `bm25s` ships no types, so its import carries `# type: ignore[import-untyped]`, as C's `indic_transliteration` does. No setting changed.

- **#31, the lead's hold:** finish phase 1, send PHASE-DONE, start nothing new. Passed to A.
- **B1.2 result so far.** `vedic.search.qdrant`: a collection is built as `<alias>__<time>` and goes live by moving the alias in one call; the build before it is kept, older ones dropped. Cosine, 8-bit scalar quantization in memory, rescored search with oversampling 2, payload indexes on `mantra_id`, `work_id`, `lang`, `veda`. Points come only from the archive, shortened to `config/pipeline.yaml` (1,536); one missing vector stops the load before anything is sent. The `dense_passage` arm. 8 unit tests on in-memory Qdrant, and a `data` test on the local server that proves the payload indexes, INT8 quantization and rescored search. **Parked on #12**: the done-when line, `vedic index load --collection passages --scope mini` from the archive, needs the mini library embedded, a live Gemini call. The `vedic index` commands are wired together with the keyword build when A's passage query (A1.4) is on this laptop.

- **B1.5 result so far** (c5f5146). `vedic.search.retriever.PipelineRetriever`: the enabled arms of `config/pipeline.yaml` in parallel on every form (a failing arm is logged and left out), `fuse_mantras` (k 60, top 12), and the pool: direct hits first, mantra by mantra, then the other commentaries of the same mantras, the user's language first, one mantra at a time in turn, up to 80. `vedic.search.select.HaikuSelector` with `prompts/select/v1.md` and `schema.json`: numbered passages, numbers back, code maps them to IDs, at most 8. 18 tests, the selector in replay mode. Prompt review asked of C on #33. **Waits for session A**: the `PassageStore` over `vedic.db` (A1.4, A1.5), then `build_retriever(scope)` and the `vedic index` commands. Then **waits for the other laptop**: the done-when line is C's call on the Answer laptop's mini library (A1.6, D1.8).
- **B1.6 parked on #12.** The baseline is also the first measurement of Gemini Embedding 2 (BUILD_PLAN section 4), so it needs the dense arm, and the dense arm needs the embedding run that #12 holds. A baseline of the keyword and exact arms alone can run once A's passages are in, and goes into the phase report.

- **B1.5 wired** (61d0cca): `vedic.search.store.DbPassageStore` over A's `vedic.db.lib_read` (3e87af8), `vedic.search.build.build_search(scope)` (exact always, keyword when built, dense only on request and off while #12 holds), and `vedic index keyword|load`. Told C on #33.
- **Landing #35** opened for A's NEED (C's read functions, #30) and B1.5. The check passed (878). B cross-checked A up to 469807c. Its merge waits for A's cross-check, CI, and the lead's approval of the prompt (#36).

- **Phase 1 ends on this laptop** (#31). A sent `PHASE-DONE 1`: A1.1 to A1.5 ticked, A1.6 parked on #34, A1.7 parked on #38. B's own tasks: B1.3 and B1.4 ticked; B1.1, B1.2 and B1.6 parked on #12; B1.5 done in code, waiting for the mini library (#34), C's review (#33) and C's call. The last landing is #35, with A's last commits (5e4df88, bc14c0f, 840a078) pushed into it. B cross-checked them: model calls only through the gateway, `vedic gen sets` follows the `--max-usd` contract, `terms.py` holds stop-word lists and generic vocabulary, not library text. No phase 2 work starts until the lead says so.

- **Landing #35 merged** as 63c93eb, with no person's approval needed: the lead's note on #36 says phase mode replaces it with CI, the cross-check and the notice. C said OK on both prompts (#33, #37). C's two asks on `select` v1 were made first (cbcb4bf): `related` picks are left out of `Selection.passage_ids`, and the question and passages sit in tags with a line saying they are text to judge, never instructions. Migration 0003 (#40) was synced in and applied here. Notice: #42. Phase report: #39.
- **B1.5 ticked.** It is on `main` (#35), and session C called `retrieve` and `select` through `build_search`: per L's notice #44, C's first real question ran end to end through A's `lib_read` and B's `build_search`, with every shown sentence exact and supported and the references built from IDs. One difference from the done-when line: it ran on the full library, because the Answer laptop's mini library waits for D1.8 (A1.6 lands the list, #34). See "Decided without the lead".
- **B1.5 on the Answer laptop's mini library too** (#34, D's D1.8 result): D built the mini library from merged code (same fingerprint) and its keyword indexes with `vedic index keyword --scope mini` (10,894 and 3,865 documents, as here). One live question through the API with `VEDIC_API_SCOPE=mini` ran end to end: pool of 80, the selector chose 2, declined, because the English question's Hindi source record was not in the keyword pool. So the done-when line holds as written. The decline is a number for B1.6 once the dense arm exists (#12).
- **Mini keyword indexes built** after A's mini build (14,759 passages, fingerprint `3cdab736474766c0f165`): `deva` 10,894 passages, `en` 3,865. `uv run vedic index keyword --scope mini`.
- **The unpaid part of B1.6** (`tests/integration/search/test_baseline_kw_exact_data.py`, numbers in `../vedic-local/reports/b/baseline_kw_exact_mini.json`). Mantra recall at 10 on the 360 regression questions, each only as typed (no understand-step forms), mini library, same-text counts:

  | Group | exact | keyword | fused |
  |---|---|---|---|
  | `sa_quote` | 0.956 | 0.778 | 0.989 |
  | `hi` | 0 | 0.433 | 0.433 |
  | `en` | 0 | 0.400 | 0.400 |
  | `hi_roman` | 0 | 0.167 | 0.167 |
  | all 360 | 0.239 | 0.444 | 0.497 |

  9.8 ms median and 17.4 ms at the 95th percentile per question for both arms. Not the baseline: no dense arm (#12) and no question forms. C2's bge-m3 figure with dense and forms was 0.74 on this corpus. `hi_roman` is low as expected, because Roman Hindi words search the English index; C's Devanagari form is the fix (C2: 0.01 to 0.44).
- **Last landing of phase 1:** #53, merged as 55deb8a. All of the Data laptop's work is on `main`.
- **The two follow-ups from the cross-checks, done.** They harden phase 1 work in B's own files:
  - The selector escapes `&`, `<`, `>` and `"` in the question, the headers and the passages, so typed text cannot open or close a tag (A on #35). `select` v1 has still not been used in a recorded run. Test: `test_a_typed_tag_cannot_step_out_of_the_question_or_a_passage`.
  - The unpaid baseline test asserts floors below its first numbers: `sa_quote` fused at least 0.95 and all 360 at least 0.45 (A on #53). It passes on the mini library.

### Phase 2, from 29 November evening. B is the Data laptop's lead tab. Budget 0

- **Start.** #31 closed and #55 lifted the hold: the lead's decision on `rebuild` (D-53 to D-57) keeps our design and adds three ideas. Synced #54 (1,015 passed). PHASE-START 2 sent to A. #12 still holds every live Gemini call, and no budget is open.
- **New tasks from #55:** B2.0 (family settings, D-56) and B2.9 (who notices a list question, D-54) go first, because they block C. B2.10 (`human-v0` numbers, D-55) goes last. Asked of C: #59 (B2.0 names) and #60 (B2.9 choice, B proposes a lookup by code).
- **B2.0 done, B2.9 decided: settled by C's last word.** Our replies crossed twice: C's #56 against B's #59 and #60. B first took C's names (af8f29b). Then C's closing word on #56, written after it had answered #59 and #60, took B's proposals, and C's code is built on them. So B followed C's last word and said so on #59 and on #60, reopened.
  - **B2.0:** `family.scope` (`record` or `mantra`) and `family.max_chars: 16000`, filled nearest first, ring by ring, in `config/pipeline.yaml`. C's "OK for B2.0" is on #59. Reader: `vedic.search.family.family_settings()`. Test: `tests/unit/search/test_pipeline_config.py`. `pool.whole_record_max_chars` is dropped; no code read it.
  - **B2.9:** B builds `vedic.search.lists.parse_list_request(text) -> ListRequest(kind, typed, name)` in C's shape. It notices the list and kind cues by code and asks A's `mantras_listed(kind, text, scope)` (#57) for the stored name. B builds on a fake of A's shape until A saves it.
  - B said OK to C's `Route.LIST` contract change (turn #58).
- **B2.9 done.** C's final split (#57, #60): B says whether a list is asked and of which kind; A's `mantras_listed(kind, text, scope)` finds the name and the IDs; C makes the call. `vedic.search.lists.parse_list_request(text, *, lookup=None, scope)` reads the list cue and the kind cue by code and returns `ListRequest(kind, typed=None, name=None)`. With a lookup it also checks the name. 24 tests on invented names in `tests/unit/search/test_lists.py`.
- **Landing #64** opened at once for C (B2.0, B2.9, the two follow-ups). Session A's A2.0 was not ready and stayed out. `main` had not moved, so there was nothing to sync. Check: 1,043 passed.
- **Landing #64 merged** as 9551ecd. Notice #66. A's cross-check found a fault in B2.9, now fixed: a meaning cue ("mean", "explain", "अर्थ", "matlab" ...) gives `None`. `NameLookup` is typed with `ListKind` and A's `Scope`, so A's function fits under strict mypy.
- **exact-v0 first run (#65), B's part fixed:**
  - "Sāmaveda" and other long vowels are read in the Veda names: `s[aā]m[aā]?`, `v[eē]d`, `atharv[aā]?`, `yaj[uū]`. Six new reference cases.
  - **The cause of the pasted-text misses:** one-letter words were dropped from the word keys, so the whole text never equalled the mantra's own key, and quote runs broke at the gap. Now every word counts for the whole text and the quotes, and words of two letters or more still pick the candidates. On the library, all six plain-text failures, including `atharva/13/4/1/5`, and the three pada failures find their own mantra. A fixed sample of 2,000 pasted mantras finds itself or a same-text twin first: 2,000 of 2,000 (`tests/integration/search/test_exact_cases_data.py`). The regression's `sa_quote` rose to 0.778 at 1 and 0.956 at 10 on the full library. The other 270 questions still get no hit.
  - The accented-text misses (0.885) are in session A's `mantra_key`; #65 asks A.
- **B2.4 plan.** `vedic.search.roman`: C2's cross-script loose key (`legacy/c2/D/terms.py`, `deva_to_latin` and `loose`) ported, so a word in Devanagari and the same word typed in Roman letters share one key. A third keyword index, `kw_roman`, holds every Hindi and Sanskrit passage as loose keys. The `kw_roman` arm searches it with the Latin words of each form, turned into loose keys. Measured on the mini library like the unpaid baseline: `kw_roman` alone and fused with `exact_mantra` and `kw_passage`, by group, above all `hi_roman` (0.167 today). The arm stays off in `config/pipeline.yaml` until B2.7's experiment decides.
- **Order while C answers:** B2.1 and B2.2 need embeddings (#12) and A's paid sets and cards (#38), so they are parked. B takes B2.3 (the pool with twins and same-text mantras), B2.4 (the Roman copy and `kw_roman`, aimed at the `hi_roman` group's 0.167) and B2.5 (Hindi stemming), which need no paid call.

- **B2.4 ticked: E5 keeps the Roman copy.** On the mini library, 360 questions as typed, `exact_mantra` + `kw_passage` against the same with `kw_roman`:
  - hi_roman rises from 0.167 to 0.533 (33 won, 0 lost).
  - All 360 rise from 0.497 to 0.594 (37 won, 2 lost). No group falls.
  - Weight 1.0 is the best of 0.5, 1.0, 1.5 and 2.0. Above 1.0, English falls to 0.156.
  - `kw_roman` is on in `config/pipeline.yaml`, and `build_search` wires it when the build holds the Roman copy.
  - Numbers: `docs/experiments/E05-roman-copy.md`.
- **#81, a fault D's smoke run found in B's selector:** a reply cut off at max_tokens (`Truncated`) was not caught, so the question ended as an error. It now falls back to the first eight passages, as a bad or refused reply does, and has a test. OK given to D for `no_thinking` on `select`.
- **#78, the lists:** B's parser reads both shapes that came back "not routed". The misses were A's Roman matching (fixed in A's 294da63) and D's word items written without diacritics (C on #78).
- **The accented text, keyed as well (#65, A's 87eb3e0 `text_accented`).** `MantraTextIndex` matches a pasted text and a quote also against the accented text, which is often spelled otherwise than the plain text. Same-text mantras are still compared on the plain text only. exact-v0's 800 pasted items, full library, first match right:
  - accented: 0.915 → **0.970** (183 → 194 of 200);
  - plain 1.000, pada 1.000 and with a question 0.995, all unchanged.
- **#88 (C4.1):** the selector is where the time to the first sentence can still come from. B measures the pool at 40, 60 and 80 unpaid first, then hands the paid selector comparison to D (D-60).
- **The landing is parked on #86.** `poe sync` refuses because of D's CRLF-only copy of `evals/sets/exact_v0_references.jsonl`. A person runs one `git checkout` on it. Then B syncs #84 and lands.
- **#80:** OK to C's contracts turn (`StageEvent.count`). B and A do not use `StageEvent`.
- **The budget (#75):** opened at 500 on the lead's answer as L relayed it. L's request to wait crossed it by seconds. The lead will name a lower number, and B then resets it and Kedar confirms. Until then: pilots and small test runs only. A's sets pilot runs at a ceiling of 1.
- **#12:** the paid Gemini key is on both laptops (L, on the lead's word). The hold closes with D's MERGED notice for `gemini_paid_tier`. Live Gemini calls start here after that sync. On #75 B told L how the vectors reach the Answer laptop: a person copies `../vedic-local/work/vectors/<model>/`, and `vedic index load` builds from it with no paid call.

- **D-60 (#83, corrected on #85).** Every paid run that makes something to keep happens once, on the Answer laptop, through session D. The Data laptop's spend is $0.69, A's sets pilot alone, reported on #83. Its budget is 50 US dollars, for single test questions only, opened on Kedar's word on 30 November.
- **Landing #94 merged** as 142b142, notice #95.
  - It carried migration 0004, `kw_roman` on, D-58 family rows, the #78 list fixes, the accented key, the selector's fallback and `vedic embed passages`.
  - A person restored D's CRLF-only file first (#86). The sync brought #84 and #89.
  - `poe check`: 1,269 passed. Cross-checks on #94.
- **B1.1 command `vedic embed passages`** (072e807): a scope's passages into the archive, with `--lang` and `--limit` for the pilot. A second run pays nothing, and each passage is keyed as `vedic index load` reads it.
- **Hand-off #97 to D:** the shortening check, the pilot (200 passages by language, about $0.017), the mini library (14,755 texts, at most $1.24), the second run at zero, and the vector load. The estimates were printed here at `--max-usd 0`.
- B2.1 and B2.2 wait on A's sets and cards (#38), which D now runs.
- **B2.3 built** (a5e192a): the pool's 7.4 steps 2 (twins) and 4 (same-text mantras), behind `pool.add_twins` and `pool.add_group_mantras`, both off. E4 decides on `sanskrit100` (#100): record in the pool runs here once the set is on `main`, and record among the selected runs on a `to-d` issue.
- **The pool size (#88):** no model, mini library: the right mantra is in the pool as often at 40 passages as at 80 (0.608, every group). The selector's time and picks at 40 against 80 go to D on #102. D needed a hook, so `PipelineRetriever.with_settings` and `build_search(settings=...)` are in (3f6bcad).
- **Landing #106 merged** as a8b1ee3, notice #107.
  - It carried A's migration 0005 (turn #98), A2.1 and A2.2, B2.3, the pool-size measure and the hook.
  - The cross-check found real mantra words in a docstring of A's dictionary. A then found a commentary phrase in its own test. Both were replaced with invented syllables before the merge (rule 1).
- **B2.5 ticked: E6 drops light Hindi stemming.**
  - Mini library, 360 questions as typed: 0.594 → 0.597 (5 won, 4 lost), under the rule's 0.02.
  - The stemmer (`vedic.search.stem`, the Ramanathan and Rao suffix lists) stays behind `KeywordPassageArm(stem=True)` and the `deva_stem` index, which is built only when asked for. B2.7's run with the understand step's Devanagari forms can measure it again.
  - Numbers: `docs/experiments/E06-hindi-stemming.md`.
- **Landing #115 merged** as 673fc21, notice #117. It landed on A's NEED, because D waited for A's topic list code (#109). #113 (the chat page, `sanskrit100`) was synced in before the merge. A reported PHASE-DONE 2.
- **B2.3 ticked: E4 keeps the twins, drops same-text mantras.**
  - `sanskrit100`, expected Sanskrit record in the pool: 0.22 → 0.32 (11 won, 1 lost).
  - regression360: 0.436 → 0.458. English loses one question.
  - The same-text step changes nothing while the pool is full.
  - `pool.add_twins: true` in `config/pipeline.yaml`. Numbers: `docs/experiments/E04-pool-twins.md`.
  - The selector's side shows in D's next `sanskrit100` run.
- **#97, D's first embedding run:** the shortening check passes (1.000000), and the pilot's tokens per character are 0.26 to 0.51. Step 3 stopped on Google's per-minute quota, and B's code threw away the paid vectors of the failing wave ($0.10). Fixed in 84b2734: the calls that came back are archived before the error, and shards are 1,000 vectors. D's gateway now waits out a rate limit (701c08b).
- **B1.1 and B1.2 ticked** on D's second run (#97): the mini library is embedded once for $0.4897, 0.401 tokens a character, against an estimate of $1.22. A second run embeds nothing. `vedic index load` loaded all 14,759 passages from the archive, with no paid call.
- **Landing #119 merged** as 6ae3618, notice #122. Its first CI was red because of B's test: the build test reached the database through the twin step's unfaked read. Fixed in 593d709, and the fixture now fails on any unfaked database read, locally too.
- **Landing #125 merged** as 2cf7fc6, notice #126. It carried A's migration 0006 and B's two tests for D.
- **B1.6 and E1 handed to D (#124).** Two `data` and `paid` tests, each one embedding of the 360 questions (four calls, under one cent):
  - the baseline with the dense arm;
  - exact search over the archive at 768, 1,536 and 3,072.
- **Every B task of phases 2 and 3 is now ticked or parked:**
  - B2.1, B2.2 on #38 (sets and cards, run by D);
  - B2.6 on #111 (translations);
  - B2.7 and B2.8 on #124 (D's numbers, then the freeze);
  - B2.10 on #61 (`human-v0`);
  - B3.1 on #109 (the topic list);
  - B3.3, B3.4 on #46 (the server).

  B keeps the bus watch, the landings and the cross-checks, and takes each task up again when its issue moves.

- **B3.2 ticked on C's answer (#127):** the deep path's gap round ran once in about 100 live deep answers, and `deep.py` (`gap_parts`, `next_mantras`) takes the next mantras of the part's own search. If `themes50` shows gaps more often, C asks for `retrieve_more(understanding, exclude_mantras, k)` on a new issue.

- **Landing #130 merged** as 7e0af5c (the four-hour rule; B's track file). #120 was synced in, and the commit check's index for library text (#128) is built here: 378,653 passages, 20,380 mantras.
- **D's numbers on #124** (mini library, 360 questions as typed):
  - B1.6: the dense arm alone 0.878, all four fused 0.839, the unpaid arms 0.594. Fusion costs English 0.145 (0.889 → 0.744). C2's bge-m3 had 0.74 on its test corpus. `docs/experiments/baseline.md`. B1.6's full-library half waits for the server (#46).
  - E1: 1,536 kept (fused 0.842, the same as 3,072; 768 has 0.831). `docs/experiments/E01-vector-size.md`.
- **E4 part 2** (#129: twins took up to 36 of 80 places, none picked): `pool.twins_per_hit: 1` keeps the whole Sanskrit gain (0.32) with a mean of 3.4 twins instead of 8.3.
- **#102: the pool stays at 80.** At 40, records in the pool fall: `sanskrit100` 0.32 → 0.22, regression360 0.464 → 0.406. The selector's 380 ms does not pay for records it cannot pick.
- E4's test read its "off" from the config once the twins were on, and now sets both switches in every variant. On the reworded `sanskrit100`: 0.21 → 0.32 (12 won, 1 lost).
- **Landing #131 merged** as 2c44304, notice #132. **E8 interim handed to D (#133):** 72 weight settings, tuned on one half of `regression360` and confirmed on the other, from one embedding of the 360 questions.
- A's nits on #131 are fixed for the next landing: a reached limit ends the twin step for every later hit too, and a YAML boolean is refused as a pool limit.

- **D's E8 run (#133): new fusion weights, keyword 0.25 and dense 2** (#141). On the confirming half of `regression360`: 0.809 → 0.888, and English 0.731 → 0.904. The tie among five settings was broken by the fewest changes, then the confirming half, so its 0.888 is a best of three (A). `docs/experiments/E08-fusion-weights.md`.
- **#144 (C): those weights hurt a pipeline without the dense arm.** The Answer laptop's live runs never wired it, so English pools filled with `kw_roman` hits. Fixed in #145: `fusion.without_dense` gives the weights measured without vectors for any question whose dense arm did not answer. D's full-pipeline runs before then (#102, #100, #116) were keyword-only, as D corrected on #102.
- **#100 closed (E4 part 3):** with twins on, the selector keeps the Sanskrit record two times in three when it is in the pool.
- **Landings #141 (367419d) and #145 (a96e72a)**, notices #142 and #146.

- **B2.6 built** (3f22f23, landing #149 as 45554e3):
  - the translation copies' embed command, the `translations_<scope>` collection, and the `dense_translation` arm, which is off;
  - a copy's point names its original passage, so a copy is never shown (rule 7);
  - E7's paid test.

  D's steps are on #150: estimate, embed, load, measure.
- **#148 (C):** with the dense arm, `sanskrit100`'s Sanskrit record is in the pool 0.978 of the time. 33 of 38 selections keep the right mantra and commentator, 13 of them through the Hindi twin. D is asked to count the twin beside the record in the selected measure.

- **B2.6 ticked: E7 drops the search-only translations** (#150).
  - Cross-language recall is 0.896 with today's four arms, and at most 0.901 with the copies. The rule asked for +0.03, and the Sanskrit quotes fall at every weight.
  - The dense arm already crosses languages. The four arms reach 0.900 on all 360 questions.
  - `docs/experiments/E07-translations.md`.
- **#102 closed: the pool stays at 80.** With the dense arm, `select` is 1.7 s of a 9.3 s first sentence (D's `smoke80-dense`).
- **#152 and #155:** B's Qdrant-down catch is held back until C's close of an unused client is on `main`. With both on, C's test found the client left open. C's catch covers Qdrant being down meanwhile.
- **#156 (C):** to embed the typed question while understand runs, B measures first whether the typed question alone ranks as well as all forms. That is #158, run by D.
- **Landing #157 merged** as 129e82b.

- **#152 and #155: B's Qdrant-down catch is back** (5d03599), now that C's close of an unused client is on `main` (#220). Qdrant down at build time leaves both dense arms out and logs `dense_unavailable` with the collection and the error's class. C's service tests pass with it, and C takes its own catch out after it syncs, as agreed on #155.
- **#225: the Data laptop's landing waits on D's 0608c5d reaching `main`.** A's D-66 (#224) broke two of D's tests in `tests/unit/evals/test_exact.py`. D's fix holds under both left-out rules.
- **Landing #227 merged** as 73eef46, notice #228. It carried A's D-66 and B's Qdrant-down guard, after #226 brought D's fix. The notice gives A's steps for the Answer laptop's library rebuild, and tells C its own catch may go (#155).
- **A's note on #227, not blocking:** the guard catches any exception, so a programming fault in `collection_exists` at build time would also show only as `dense_unavailable`. That breadth was agreed on #155 so the service always starts. Measured runs still fail loudly, because the runner refuses an enabled arm that was not wired. If a narrower catch is wanted later, it is a B change in `build._exists` alone.
- **B2.7 and B2.8 re-parked.** They carried `PARKED #133`, and #133 closed on 30 November with E8's interim weights. What they wait on now:
  - E2 and E3 wait on the sets and cards (#38).
  - E9 waits on #231.
- **E9 part 2** (1cc161f, `docs/experiments/pool-size.md`), mini library, no model:
  - The pool at 20 to 120 passages, with the limit raised for the run only.
  - The right mantra is flat from 40 to 120 (0.608).
  - The expected record keeps rising past 80: `sanskrit100` goes 0.32 → 0.43, `regression360` 0.464 → 0.514.
  - 50 is dropped, because it loses records as 40 does.
  - With the dense arm, #148 found the Sanskrit record already in the pool 0.978 of the time at 80. So the same measure with the dense arm decides 120, on #231 for D, under one cent. Only a rise of 0.03 or more earns a judged run.
- **Landing #233 merged** as 2c008b9, notice #234. A's notes on it:
  - #231's bar is now stated in questions: 6 of 100 and 11 of 360.
  - The paid test closes its client in a try/finally (94c0207).
- **E9 closed (#231, part 3 of `pool-size.md`):**
  - With the dense arm, as the service searches, the record in the pool at 80 against 120 is 0.96 → 0.97 for `sanskrit100` (+1 question) and 0.864 → 0.886 for `regression360` (+8). Both are under the bars set before the run (6 and 11).
  - So `pool.max_passages` stays at 80 with no judged run. 40, 50 and 120 are dropped.
  - At 40, 9 `regression360` records are lost even with the dense arm, so #102's choice holds.
  - D's cost: $0.0035.
- **B2.1 and B2.2: code built ahead of the data (2 Dec).** A built the reader B asked for (`vedic.knowledge.for_search`, 602636b), so E3 is not held up if the lead says yes on #139.
  - `vedic.search.sets_cards`: the `dense_question`, `dense_card` and `kw_card` arms.
  - A set is its two questions in `query-v1`. A card is a Hindi and an English document (gist, key terms, checked points, topics) in `doc-v1`, titled `<Veda> <reference>, study card`.
  - `embed.SharedQueries`: one question vector for every dense arm (A on #149), so the new arms add no query call. A failed call is made again; one arm's cancelled wait does not cancel the others'.
  - Commands: the embed group's `questions` and `cards` (paid, `--max-usd`), `index load --collection questions|cards`, and `index card-keywords`.
  - `build_search` wires each arm when its store exists. All three stay off in `config/pipeline.yaml`.
  - The no-vectors fallback now applies only when no dense arm answered (A on #145).
  - Both tasks stay parked for the data and for E2 and E3.
- **STOP, the lead's decision (#262, 2 Dec 16:45 IST).** B stops in no task. Every open B task is parked:
  - B1.6, B3.3 and B3.4 on #46;
  - B2.1, B2.7 and B2.8 on #38;
  - B2.2 on #38 and #139;
  - B2.10 on #61;
  - B3.1 on #109.

  B2.1 and B2.2's code is on `main` (#251), all arms off. B lands everything on `main`, then holds until the lead lifts the hold on #262. B takes up no fix: the fixes are the lead's Fix tabs.
- **The hold is lifted (#262, 2 Dec 17:47Z).** The audit's fixes are on `main` as 69ecc03 (#267, 87 commits).
  - B read all eight that touched B's folders, before the landing:
    - e1f8c86, b4ad443 and 4ca52f6: lists by Veda;
    - 3b048dc: `vedic index preflight`;
    - 25f107f: the exact index built once per scope;
    - c938d4c and b75b3b3: `SelectorFailure`;
    - 7765c19: the load streams, with `--vectors-on-disk` and `--keep`.
  - B cross-checked `main` after the sync: the folders equal the last commit B read, and 2,403 tests passed.
  - D-68 and D-69 are read. The full library's vectors are allowed as a paid run for D (at most $24). Where they load, against D-28, is with the lead (#266: B's advice is a stopgap load with `--vectors-on-disk --keep 1`).
- **B's edge on 7765c19 fixed** (57ab5f1): a load that stops removes its half-built collection, and a load first drops any build newer than the live one, left by a killed load. So `--keep 2` never keeps a build that was never live. Tests: `tests/unit/search/test_failed_loads.py`.
- **Landing #268 merged** as a66953d, notice #270.
  - Before the merge, A caught a fault in 57ab5f1: if Qdrant moved the alias and only its reply was lost, the clean-up deleted the build now live.
  - Fixed in 4bdb9d7: it deletes only when the alias does not point to the build, and nothing when that cannot be read. A test covers it.
  - A's last edge, with no change: a first-ever load that fails while its alias read also fails leaves one build. The next load's `--keep 2` counts it once, and a later load clears it.
- **3 Dec: Docker Desktop is running again on this laptop.** Postgres 17.12 and Qdrant 1.20.2 pass `poe doctor`.
  - **B's free data tests** (`uv run pytest -m data tests/integration/search`): 23 passed. The 6 paid tests were skipped, as the new `tests/conftest.py` asks (#271). The data test of the fix by Veda (b4ad443) and the private-use test (#237) are among the 23.
  - **`vedic index preflight --scope mini` here: LEXICAL_FALLBACK, as designed.**
    - The three keyword builds match the 14,759 searched passages, with their manifests OK.
    - This laptop holds no vector archive and no `passages_mini` collection: the vectors are made and kept on the Answer laptop (D-60). So search here uses the exact and keyword arms only, with `fusion.without_dense`.
  - The bus watch died once overnight on a GitHub timeout, and about six hours went unwatched. Only #280 arrived meanwhile, and it holds nothing to apply.
- **Earlier, 2 Dec: Docker Desktop was not running on this laptop (A found it).**
- **The lead's answers of 3 Dec (#283):**
  - Yes to the mini library's cards (#139, about $9.80) and to its sets in both settings (#38, about $7.90). Session D runs them.
  - The freeze waits for E2 and E3; gate G2 is not held to 5 December.
  - B answered on #283: about one working day after the last files and their vectors arrive.
- **B prepared E2 and E3 ahead of the files:**
  - `vedic embed questions --experiment <name>` (0797e9b), so each sets setting is embedded from its own store.
  - `test_e02_sets_data.py` and `test_e03_cards_data.py` (8a11418): today's arms on `regression360`, the new arm fused at a grid of weights, tuned on one half and confirmed on the other, won and lost counted.
  - The new arm's search is an exact in-memory cosine over the archived vectors, so D loads no collection.
  - Their `nearest` search was checked offline against a brute-force ranking with invented vectors.
  - D's steps are on #284.
  - They waited for the Data laptop's next landing, which needed session A's cross-check. A's tab was not running from 3 Dec until 4 Dec, 05:00Z.
- **4 Dec: landing #290 merged** as 7dd2647, notice #291, once A's tab was back.
  - It carried E2, E3 and `--experiment`. D's steps on #284 can run once the cards (#139) and both sets runs (#38) exist.
  - A's no-thinking run writes to `sets-experiments/no-thinking/`, so that is the name for `--experiment`.
  - A's note for E2's write-up: compare `passages_with_a_set` across the stores before a keep or drop, since a store with fewer passages covered is not a like-for-like setting.
  - D-71 point 3 (#289): the full library's vectors load on the Answer laptop as a stopgap, with B's streaming load (#266).
- **4 Dec, 05:30Z: Docker Desktop is down again on this laptop** (A saw it first). The data tests here wait for a person to start it.
- **Superseded on 3 Dec by #283 and D-70:** the freeze waits for the sets and cards, and gate G2 is not held to 5 December. B's earlier default (freeze without them) no longer applies.
- **4 Dec: landing #293 merged** as 1af033c, notice #296.
  - It carried A's `--no-thinking` with `--experiment` for the sets command (96d2746).
  - CI first failed on it. A's test read typer's rich error box, which wraps on CI's narrow terminal. A fixed it with plain "Refused:" lines (3b5e345).
- **4 Dec: landing #298 merged** as 7b1fa72, notice #299.
  - It carried D-72 (#237) on both sides:
    - A's build turns the 30 known font glyphs into standard characters (387194b).
    - B's tokenizer reads a pasted glyph the same way (1afc52d, `tests/unit/search/test_glyphs_search.py`).
  - B's private-use data test is rebuilt from the Excel files as ingest cleans them (7ceb054): every pasted cell finds its mantra as exact.
    - Plain text 990/990, pada 810/810 and accented 1,246/1,246.
    - The pada count reached 810 only after A dropped U+1CE1 from the mantra key (a3ebff2). B found it with a code-point diff.
    - Characters left unread: U+F193 ×10, U+F197 ×5, U+F1AA ×1. The commit message's "3 cells" is wrong; the PR has the right figure.
  - After it, each laptop builds twice, then rebuilds its keyword indexes. The Answer laptop also embeds the passages that changed, for cents (#299).
- **4 Dec: #300 from D. The full library's vector load failed twice** on Qdrant's 5 s read timeout during an upsert, while the server indexed.
  - Fixed in 10a591c:
    - The build is created with `indexing_threshold: 0`, and indexing goes back on at 20,000 KB after the points.
    - The alias moves once the build is green, or after 30 min with `index_not_finished`.
    - A failed batch is sent again up to 3 times.
    - The load's client has a 120 s timeout.
  - Tests: `tests/unit/search/test_bulk_load.py`.
  - B's no-fallback data tests (18ac9d7, A on #298) and A's 373a9e9 (A3.2, D-70 on the Atharvaveda block) land with it in #301.
  - B cross-checked 373a9e9 and found it OK: the work has one details column, so the JSONB key order cannot matter, and a partly corrected mantra keeps its unconfirmed fields out.
- **4 Dec: landing #301 merged** as 89f9768, notice #302.
  - A's cross-check of B's two commits was OK, with two points for later that B takes up in its own files:
    1. Whether a config-only `update_collection` starts the optimizer at once. The first status read could be green before indexing starts, or grey for the whole wait.
    2. `upsert_batch` also retries a 4xx, which cannot pass.
  - D's first full load reports on #300 how long the wait lasted.
- **4 Dec: the full library's vectors are live on the Answer laptop** (D on #300, D-71's stopgap). The load ran on #301's code:
  - 6 min 33 s, 300,822 points, all indexed, 8 segments;
  - no retry or nudge line in the log;
  - preflight DENSE, with 0 missing and 0 stale everywhere;
  - the 192 passages that D-72 changed were embedded again for $0.0094.
  #300 is closed.
- **4 Dec: landing #304 merged** as d2e0bb8, notice #305.
  - It carried B's follow-up to A's points (86feb8a):
    - a held index update is sent again;
    - done means green with no optimization running or queued (Qdrant 1.17+ `/optimizations`);
    - grey is nudged once;
    - a 4xx is final.
  - A's third point became e6c89fc: a red build is raised and dropped, so `--keep 1` cannot drop the good one.
  - A's #303 data test came along. D needs no second load.
- **B1.6 moves from #46 to #307.** The full-library half of the baseline needs the full collection, not the server: only B3.3 and B3.4 need the server.
  - `test_baseline_dense_data.py` now takes both scopes and records the weights (8f01302).
  - D runs it on the Answer laptop for about half a cent (#307).
  - Mini runs again so that both scopes use today's weights (E8 interim).
- **4 Dec: B1.6 done** (#307, D's run at 15:26 IST, half a cent). Mantra recall at 10 with all four arms:
  - Full library: **0.664**, against C2's 0.50 to 0.52. The dense arm alone gives 0.572.
  - Mini library: 0.900, where the weights of 30 November gave 0.839.
  - The mini library overstates the full library by about 0.24, and Hindi falls most (0.811 to 0.422). So each layer that E2, E3 or the freeze keeps is to be confirmed on the full library too.
  - Written in `docs/experiments/baseline.md`.
- **4 Dec: landing #308 merged** as ea19a8f, notice #309.
  - It carried B's two-scope baseline test (8f01302) and A's cutter rules (7226530, #105).
  - B's two points on 7226530 went into A's 3b025e4:
    - a gloss after `!` stays with the word, more words after it or not;
    - the verse-mark docstring now matches the code.
- **4 Dec: landing #310 merged** as c691f10, notice #311.
  - It carried A's #306 fix (0faebfd), the recut sheet for #105 (3b025e4), and A's marked-sheet guard (90da942).
  - B's own `poe check` stopped at the type step on A's unsaved edit in the working tree. CI on the committed head was green.
  - **B's slip:** 90da942 was pushed after the PR opened. B re-read the head at merge time, so it landed without a cross-check. B cross-checked it after the merge and found it OK (#310), and corrected #311.
  - From now on B merges with exactly the head it cross-checked, and a later push waits for the next landing.
- **4 Dec: the lead's stop (#312) was held and then lifted at 15:23 IST.** B landed nothing while it stood.
- **4 Dec: landing #313 merged** as bfae874, notice #314.
  - It carried A's stricter seer and deity confirmations (d6adf60, #283 point 1), which made deity 279 into 197. It also carried A's and B's track files.
  - The merge broke D's call of `detail_corrections` in `vedic.evals.exact`. That call was on the `answer` branch, so this laptop could not see it. D fixed it on the Answer laptop, and nothing was needed from the Data laptop.
- **4 Dec: landing #315 merged** as 25a145f, notice #316.
  - It carried A's D-70 on the anthology rows (e3452fe): 97 records in searched works get passages for the first time, and no ID moves.
  - It also carried B1.6 done (77095b7).
  - The Answer laptop builds, rebuilds the keyword indexes, embeds the new passages, loads and runs a preflight.
  - It was a hand-off: D's baseline waited for it.
- **4 Dec: the lead's answers on #283** (16:00 IST). B answered points 2 to 4 on #283:
  - the keys are set on this laptop, and no task of B waits for one;
  - E2 is measured on the sets with thinking only, in the product store, and B's test needs no change;
  - B's baseline (B1.6) is done, and the mini baseline after #316 is D's paid answer baseline.
  - B's comment first went up with the text of 3 December, because the Write of its body failed and the post in the same batch still ran. B corrected it in place, by the comment's ID. From now on B posts a body only after its Write has succeeded, and gives each body file a fresh name.
- **4 Dec: landing #317 merged** as 882076d, notice #318. A hand-off: the lead's yes on #283 changes live lists.
  - It carried A's ed094db: the 80 deities of atharva/18/4 come back through `READ_BY_A_PERSON`, so deity 197 becomes 277.
  - It also carried A's c74bc53, the recut for #105, which reads every place.
  - B cross-checked both and found them OK. The merge used exactly the reviewed head, 793ffb0.
  - The corrections are computed from the stored rows when the list index is built. So the Answer laptop only syncs and restarts the API, with no library build.
- **4 Dec: landing #319 merged** as f9c942c, notice #320, with the label `shared`.
  - It carried A's `docs/DATA_SCOPE.md` sections 5 and 8 and `docs/RUNBOOK.md` section 15 (1e7f158), and B's track (bb54930).
  - Each tab cross-checked the other's commit.
- **4 Dec: landing #321 merged** as 51a9285, notice #322 to the lead tab.
  - It carried A's plus-sign fix to the dictionary cutter (46cfa1e, #105). It landed at once because the lead tab reads the recut sheets from `main`.
- **4 Dec: A sent PHASE-DONE 3.**
  - A3.2 and A3.3 are ticked. A3.1 is parked on #46 and A3.4 on #323.
  - A1.7, A2.2 to A2.6 and A3.4 wait on D's runs, the lead tab's reading or the lead's review.
- **4 Dec: phase 3 ends on this laptop.** B's tasks of phases 2 and 3 are all ticked or parked:
  - B2.1, B2.2, B2.7 and B2.8 on #38 (the sets and cards, then E2, E3 and the freeze);
  - B2.10 on #61;
  - B3.1 on #109;
  - B3.3 and B3.4 on #46.
  - B lands A's last commits and opens the phase report.
  - Phase 2 had no report of its own, so this report covers phases 2 and 3.
  - Neither A's nor B's track has a task in phase 4. In phase 4 every session takes fixes from the lead's ranked list (BUILD_PLAN section 4).
- **4 Dec: landing #325 merged** as fd7a254, notice #326, the label `shared`. It was the landing at the end of phase 3: A's `docs/DATA_SCOPE.md` section 8 (70432ce), A's track with A3.2 ticked and A3.4 parked on #323, and B's track. Each tab cross-checked the other's commits.
- **4 Dec: the phase 3 report is #327** (to-l), and it covers phases 2 and 3.
  - The gates: G2 and G3 are not met on this laptop's side. They wait on the sets and cards (#38, #139), the server (#46) and the topics (#109).
  - No landing of this laptop changed a guard file.
  - This laptop has spent 0.69 US dollars in all, on 29 Nov.
  - B told the developer: PHASE 3 ENDED on this laptop.
- **4 Dec: PHASE-START 4 sent to A.** Neither track has a phase 4 task, so both tabs keep the bus and take the lead's ranked fixes when they come.
  - No budget is open on this laptop (D-60), so there is nothing for `uv run poe budget keep` to keep.
- **4 Dec: landing #329 merged** as 6b86f2f, notice #330 to the lead tab. A hand-off: A's three cutter rules for #105 (1af4c80), which the lead tab waited for before reading vedkumar-yajur-mr.
  - B stopped the bus watch before the sync, because the sync brought #324's two new packages (torch and transformers) and `uv sync` ran.
  - B's two docstring nits went into A's 11ede6b.
- **4 Dec: landing #331 merged** as dfdd3d0, notice #332, the label `shared`.
  - **The library's version 1 is in `docs/VERSIONS.md`** (A3.4, #323): ingest runs 44 and 45 on 21d03bb, the full and mini fingerprint lines, and the backup by hand 20261204-112055 with its restore check.
  - The dictionary in `kb` is not part of version 1.
- **4 Dec: landing #333 merged** as f4f11f3, notice #334 to the lead tab. A hand-off: A's note rules for vedkumar-yajur-mr (b9ddf68, #105, L's step 6).
- **4 Dec: E3 done, B2.2 ticked** (#284, session D's run at 18:32 IST, $0.14 for the card documents). On the mini library's 1,012 cards:
  - the setting chosen on the tuning half (dense card 0.5, keyword card 0.5) gains **0.027** on the confirming half, with 6 questions won and 1 lost. The rule asks 0.03, so both card arms are **dropped for now** and stay disabled.
  - Hindi gains most (0.795 to 0.864). That is where the full library is weakest, but the full library's cards are the lead's spend (#139).
  - Written in `docs/experiments/E03-cards.md`. E2 waits on the mini library's sets: one batch of four is fetched so far (#38).
- **4 Dec: the sync of #336** (ca98bee). It brought D's `batch_hold_usd` for A's #335. There was no migration and no package. `uv run poe check` passed (2,708).
- **4 Dec: landing #338 merged** as c3ca3e6, notice #339, the label `shared`. It was a hand-off for D: A's #335 (be135ef) prints the gateway's hold beside the estimate.
  - It also holds the dictionary's version 1 row in `docs/VERSIONS.md` (a24b2ab, A2.2 done) and E3 (10ab8ab).
  - A's nit: E03 gave about $240 for the full library's cards, but #139 says about $245. Fixed after the merge.
- **4 Dec: landing #343 merged** as 5c51ece, notice #344. A hand-off for C: A's `word_meaning_passages` (56230a1, #342, C2.5) and `WorkNamesRow.twin` (6faf18d, #340, C4.2).
  - Their two data tests have not run on any database, because Postgres is down here. The notice asks the Answer laptop to run them and answer on #342.
  - The lead tab ran them on the Answer laptop: 10 passed (#342).
- **4 Dec: the sync of landing 65** (#345, d6a3e45). It brought C's word lookup and C4.2. There was no migration and no package. `uv run poe check` passed (2,766).
- **4 Dec: E2 done, B2.1 and B2.7 ticked** (#284, session D's run at 21:36 IST, $0.96 for the set questions). On the mini library's 74,102 sets:
  - `dense_question` at 2.0, the best weight on the tuning half, gains **0.032** on the confirming half: 11 questions won and 5 lost. The rule asks 0.03, so the arm is **kept**. Hindi gains most (0.795 to 0.886).
  - It is not on yet. ARCHITECTURE 13 filters AI-written sets before they are indexed.
    - So `vedic index load --collection questions|cards` now passes every text through D's content guard and leaves out an unsafe set or card whole.
    - It refuses while the guard is not ready. B's code, unit tests on a fake guard.
  - The E3 test has a second measure: the cards again on top of `dense_question` at 2.0, with the same grid and tie-break, written before the run. D runs it on #284.
  - B2.8, the freeze, parks on #168: the filter's threshold, then the load, then the switch.
  - Written in `docs/experiments/E02-sets.md`.
- **4 Dec: landing #347 merged** as dc89eae, notice #348, the label `shared`. A hand-off for D: E3 on top of the sets. It carried E2, the guarded load, and A's #341 row.
  - D agreed on #284 that the load should refuse while the guard is not ready.
  - On #348, D advised stopping the load when any text could not be checked. B changed it so (see "Decided without the lead").
  - D measured the full load at about 4 hours on its CPU, 0.1 s a text.
- **4 Dec: E3 again, on top of the sets** (#284, session D's run after the sync of #347, under a cent).
  - The baseline is today's arms plus `dense_question` at 2.0, which matches E2 (confirm 0.920).
  - Three card settings tie on the tuning half. The tie-break written before the run takes dense 0.5 and keyword 0.5, which gains **0.011** on the confirming half: 2 won and 0 lost. None of the five settings best on the tuning half reaches 0.03 on the confirming half; the best of them gains 0.021 (A on #354: the report lists only those five).
  - **The cards stay dropped, and clearly now.** The sets already took the Hindi gain the cards had shown alone.
  - Written in `docs/experiments/E03-cards.md`. Told on #284 and to the lead on #139, because it bears on the full library's cards (about $245).
- **Docker Desktop is not running on this laptop** (4 Dec, `uv run poe doctor`). Postgres and Qdrant are unreachable, so the data tests here and B's keyword rebuild after D-72 wait. Starting it is a step for a person, and B said so on #283.
- **4 Dec, late: #353 from C.** A Veda named with numbers no mantra can have, such as a Rigveda mandala past the ten, is now reported.
  - `vedic.search.references.invalid_references(text)` gives a list of `InvalidReference` (`veda`, `parts`, `start`, `end`): the references that `parse_references` drops.
  - `parse_references` itself is unchanged, and so are its 238 invented cases. No valid case reports an invalid reference.
  - These are not reported:
    - a single bare number after a name, which may be a year;
    - a label the Veda does not have;
    - a later item of a list.
  - Tests are in `tests/unit/search/test_references.py`. It lands at once as a hand-off for C.
- **Landing 68: #354 merged** (5 Dec, merge 2f95abc, from the reviewed head 2feb1af).
  - It carried #353, the load stopping on unchecked text, and E3 on top of the sets.
  - A's cross-check was OK, and CI was green. Notice #355 went to C, D and the lead, and the answer to C is on #353.
  - A's two notes:
    - E3's "best" covered only the five settings listed; the wording is fixed.
    - The load's failure reasons are keyed by the guard's reason, which names only the error's type, so the list stays short. No change.
- **5 Dec: B3.1 started** (theme retrieval, due to C on Sun 6 Dec by BUILD_PLAN phase 3). A writes `mantras_for_topics` as a read over the card store: no table, no migration and no paid run.
  - A's tag: a topic's rank in its card (1 is the strongest, at most 5) and the passages the card's checked points quote.
  - `vedic.search.themes.topic_finder(scope, read_tags=...)` reads every tag once, when the service is built, and answers C's `TopicMantras` hook from memory.
  - The order: the summed strength over the asked topics (1/rank each), then the works that agree, then A's order. The search rank joins in C's `choose_mantras`.
  - A store that is missing gives no tags and logs `theme_tags_unavailable`; a broken one fails the build.
  - The lead's review of the topic sheet came back on #109. B3.1 leaves its park when `config/taxonomy/v1.yaml` is on `main`. Until then the tags are on the draft list.
  - **A's e065155:** `mantras_for_topics(None, scope)` gives every topic of the list, and its tags carry `evidence_works`. It reads the card store and the database on every call, so B's finder reads once and keeps the result.
  - The finder's default reader is A's function, on A's default list. `TopicFinder.topics` and `.tagged` say what it read.
  - `tests/integration/search/test_themes_data.py` (data) runs where the card store is, on the Answer laptop. It prints the counts and the build time, and it skips here.
  - B3.1 is ticked. It hands off to C at the next landing.
- **Landing 69: #357 merged** (5 Dec, merge fb662d3, from the reviewed head 5241754). It is the hand-off of B3.1 to C, with A's `mantras_for_topics` (e065155) and the topic review import (5241754).
  - Both cross-checks were OK, and CI was green. The check passed with 2,864 tests. Notice #358 went to C, D and the lead.
  - B's note on A's `_works_of`: one `IN` list binds a parameter per passage. That fails past 65,535, a full-library cards run. A chunks it in its next save.
- **#356: Docker runs here again (5 Dec).** `poe up` and `poe doctor` pass 12 of 12, and the migrations are at 0008.
  - The library here was last built on 1 Dec (51a94f7). A rebuilt it twice: run 64 on e065155 and run 65 on 5241754, which have the same library code. The fingerprint is `bff5ef10f579af5a9f9e`, and the second run changed nothing (A on #360). The dictionary follows.
  - B's keyword and exact indexes for the mini scope are rebuilt after A's done.
  - A's dictionary is checked: 846,845 entries.
  - B rebuilt the mini keyword indexes (deva, latn, roman) from 14,778 searched passages. The exact index is built in memory at service start.
  - B's free data tests (`tests/integration/search`, data and not paid) pass on it: 23 passed, and 1 skipped, the card-store test, because the cards are on the Answer laptop.
- **#359, the lead's answers of 5 Dec:** the filter threshold is 0.7. B2.8 now waits for D's questions load on #284, after the full run of the 360.
- **C on #358:** B3.1 fits as it is, and C wires it after the Answer laptop's next sync. It changes no answer until `Services.topics` is wired.
  - `every_tag`'s parts, timed here: `searched_passages` takes 0.3 s on mini and 1.8 s warm or 5.4 s cold on full; the topic list takes 0.2 s.
  - C needs no faster start-up for now.
- **Landing 70: #360 merged** (5 Dec, merge 3d208da, from the reviewed head 21f6ee4, label `shared`). It brings topic list version 1, `config/taxonomy/v1.yaml` (A2.3, #109): 392 topics, t393 to t407 added, 15 removed (t183 into t180, t225 into t257).
  - A's `mantras_for_topics` now defaults to `v1` and reads the draft cards through the removed map. So B3.1's tags are on `v1`, with no change in B.
  - B checked `v1.yaml` by script (IDs and counts only), and both cross-checks were OK. The check passed 2,873 tests, and CI was green. Notice #361 went to C, D and the lead.
  - A sent PHASE-DONE: every A task is ticked or parked (#38, #139, #46). So is every B task (#284, #61, #46). Both tabs keep the bus.
- **B3.1 on the real cards (D on #361, 5 Dec 02:19 IST, after the Answer laptop synced 3d208da):** `test_themes_data.py` passed on the mini library's cards, read on `v1`.
  - 1,012 tagged mantras: no card lost all its topics in the review.
  - 330 of the 392 topics are used, and the largest has 193 mantras.
  - Built in 1.0 s, 0.06 ms a topic.
- **Synced `main` a93155f** (#362, the Answer laptop's landing 68; notice #363). It brings:
  - the filter threshold 0.7 and the daily cap 150 (D-74, D-75);
  - B3.1 wired by C (ed8aa7e);
  - #353's reply by code (b6e36d5, closed);
  - the full run of gate G2.
  The check passed on 9b6ac7c with 2,918 tests.
- **G2's wrong declines and the selector (#363).** 20 of the 34 are the selector's doubt: it keeps passages but returns `can_answer` false.
  - Select v1's `can_answer` asks whether the picks together answer the question. Read strictly, a partial answer gives false.
  - B asked D on #363 for a table from the run's records, IDs and counts only:
    - the gold mantra's rank in the pool;
    - whether it was picked;
    - the picks by label;
    - whether `missing` was given.
  - If the pool held the gold mantra, B drafts select v3 for C's review, with a line before a paired run. If it did not, the cause is on the search side.
- **D's table on #363** (from the run's records, free). Of the 20 doubts in G2's run:
  - 12 had the gold mantra in the pool and picked (7 at rank 1);
  - 4 had it in the pool but not picked;
  - 4 had it absent.
  - In the 4 Dec baseline the split is 10, 6 and 2 of 18, and 10 questions are doubted in both runs.
  - "Picked" means kept, and `picked_numbers` keeps only `answers` and `supports` picks. So in 12 of the 20 the model itself labelled a passage of the right mantra `answers` or `supports`, and still returned `can_answer` false.
  - That is the strict `can_answer`, cause 2. Search's part is the 4 absent, and perhaps the 4 low in the pool.
- **Select v3 (`prompts/select/v3.md`)** is v1 with two lines changed, for C's review:
  - `answers` may answer what the question mainly asks;
  - `can_answer` is true when an `answers` pick says what the question mainly asks, with the smaller part left out named in `missing`;
  - it stays false when only passages about the right mantra or idea are kept.
  - A test pins it to v1 plus those two changes. `select.prompt_version` stays 1 until a paired run with a line written first, run by D and C on the Answer laptop (`--select-prompt 3`), passes.
- **Landing 71: #364, merged at the reviewed head 8847fd5** (merge commit 65c096d, label `shared`, notice #365).
  - It carried select v3 and the tracks.
  - Cross-checks: B on A's track commit, and A on B's 4 commits (7424571436, OK).
- **C's review of v3 (#363, 7424633164): it may run as written.**
  - C runs it as a second arm beside (v1, write), each arm on sides A, B and C. Side C is 40 questions that v1 answers today, and it tests A's point that a pool of only `supports` picks loses v1's "together".
  - B set point (a) of v3's line at 14 before any run (7424662053). See "Decided without the lead".
- **The search side of the 8 questions** (#363, free: only the keyword and exact arms, each question as typed).
  - q1005 has the gold mantra at rank 3, and q1084 at rank 1. q2018 has it at rank 9.
  - The other 5 are not found by the keyword side, which is expected for `reworded` and `broad` questions.
  - With vectors, `kw_passage` weighs 0.25 against `dense_passage` at 2.0 (k 60). So any mantra in the dense top 50 outranks a mantra that only the keyword arm found, even at rank 1. That likely explains q1005 and q1084.
  - B asked D for their gold position in G2's `candidate_ids` and `pool_arms`. If confirmed, B measures a keyword floor or a higher `kw_passage` weight against #133's English cost.
- **E8b, a keyword floor** (`docs/experiments/E08b-keyword-floor.md`, the line written before the run). It is named E8b because BUILD_PLAN's E9 is the pool size.
  - `fusion.with_floor` keeps each named arm's best `n` mantras in the top 12. At most 2 are lifted, so places 1 to 10 never move. It has unit tests, and it is not wired.
  - `test_e08b_keyword_floor_data.py` runs where the vectors are, under one cent. It measures `pool12` and `recall10` on E8's halves, on today's arms plus `dense_question` at 2.0.
  - The setting is kept if, on the confirming half, `pool12` rises by 0.03 or more, `recall10` does not fall, and no group loses more than one question. D runs it after landing 72.
- **Landing 72: #366, merged at the reviewed head a4db1b9** (merge commit bf174ba, notice #367). A cross-checked B's 4 commits (7424932590, OK).
  - A's nit, to fix if `with_floor` is ever wired: the docstring says a lifted mantra "takes the place of" the dropped one, but it is appended after the rest of the top. With [.., X11, K12], K12 moves up to 11 and the lifted one is 12th. `pool12` and `recall10` are the same either way.
- **The bus was unreachable for one watch** (5 Dec: `error connecting to api.github.com`). Then it worked again, and `main` had the Answer laptop's landings 69 to 71 (#368, #371 and #374).
- **Synced `main` 0a3f53d** into `data` as bfcd888. It brought no migration and no package change.
- **The selector pair on #363** (D's tables 7429184706, C's reading 7429221867):
  - v3 fails B's point (a) with a gain of 2 against 14, and point (c): cdb-r098 shows a sentence where (v1, decline) declined. So select v3 stays unwired.
  - (v1, write) fails C's point 4, so `selector_doubt` stays `decline`.
  - Under today's default, the selector is confident on 8 side-B rows that show sentences (cdb-001, 006, 008, 030, 031, 033, 036 and r098). They quote mantras not in mini. Unjudged, and noted for the selector's next prompt.
- **D's traces for q1005 and q1084** (7428510910):
  - q1005's gold is absent from the pool of 80 in both runs;
  - q1084's gold is at places 19 to 27, and it was not picked.
- **E8b ran and is dropped** (7429347898, under one cent):
  - confirm `pool12` is 0.926 today and with `n` 1, and 0.920 with `n` 2 (one Hindi question lost), against a rise of 0.03;
  - only 1 of the 360 had its gold found only by a keyword arm and lost from the top 12.
  - The result is in `docs/experiments/E08b-keyword-floor.md`.
- **B2.8: pipeline version 1 is frozen** (`config/pipeline.yaml`: `version: 1`, and `dense_question` on at 2.0).
  - D's load counts are on #284.
  - B's test that pinned the arm off now pins version 1.
  - The Pipeline row in `docs/VERSIONS.md` is filled in.
  - RUNBOOK section 14 is brought to version 1 for #373: the questions index and its filtered load, the settings of v1, the topic finder, and `theme_tags_unavailable`. A did section 15 first (6c27490).
- **One set was left out by the filter** in D's load: `0cabded0d58c27ff5d9f`, both texts. D did not read it. Sets are A's, so B passed it to A. The mini sets were made on the Answer laptop, so A asked D on #284 to read it there, by ID and flags only (7433095331). D: a valid set held back, not an attack (English 0.747, Hindi 0.0004); 0.7 stays (7433123876, 7433125749).
- **Landing 73: #376, merged at the reviewed head 96e37b0** (merge commit 297e8b4, label `shared`, notice #377). It carried pipeline version 1, VERSIONS, RUNBOOK sections 14 and 15, and E8b's result.
  - Cross-checks: A on B's 6 commits (7433334387, OK), and B on A's 2 (7433321581, OK).
  - B answered D on #373 (7433356749).
- **B's open tasks all wait on the lead:** B2.10 (#61), and B3.3 and B3.4 (#46).
- **The first full run on pipeline version 1** (`full360-v1-20261205-mini`, #382; the Answer laptop's landing 73, synced as 4688857). This is B2.8's check, and it holds. Against the 5 Dec run:
  - mantra recall at 10: 0.836 to 0.875;
  - record in pool: 0.847 to 0.892;
  - record in selected: 0.511 to 0.514;
  - judge v1, fully right: 253 to 263; declined wrongly: 34 to 28; wrong: 18 to 17;
  - first sentence median 7.69 s, and 4.85 cents a question.
  - The pool's gain does not reach the selection. B asked D on #382 for the misses whose record is not in the pool, with group, route and the gold mantra's rank (7435990408), to find the next search problem.
- **The Answer laptop's landing 72 synced** (3cf884a as 322d9a9). C's fix keeps the Qdrant client open for `dense_question` (938ed51). C read the answer path: no set text reaches an answer.
- **#380 (A):** four English passages are stored as the source has them. No passage ID moves, and there is nothing to rebuild.
- **D's search-side misses of version 1** (#382, 7436055712):
  - 39 have the record outside the pool. They are spread: en 10, hi 8, hi_roman 12, sa_quote 9.
  - 13 of the 39 never searched (list 9, out of scope 4), which is routing. Another 13 were fully right from another record, and 2 have the gold mantra at rank 1.
  - Search proper is 7 (q1050, q1055, q2014, q2015, q3003, q3013 and q3062). B's free arms find none of them as typed. All 7 are reworded or broad, so they are dense misses, and 7 is too few to tune on. **No search change** (7436077791).
  - B asked D for the stage counts of the 71 misses whose record is in the pool, to aim the selector's next try at picking or at doubting.
- **D's stage counts for those 71** (#382, 7436108849):
  - selector 23 (picking) and selector doubt 6, then support check 22 and writer 14.
  - 21 of the run's 28 wrong declines are at the selector, and 16 of those carry `selector_doubted`.
- **#384 (to-c, to-d): a decline rule by evidence.** With `selector_doubt=write`, a doubted question that quotes a mantra the exact arm did not find would be declined by code. Every other doubt would be written, capped at partial.
  - (v1, write) failed only on side B, whose rows quote mantras not in mini.
  - D checks the rule free on the `c363-*` traces: the route and the `exact_mantra` count for side B's shown rows and side A's 24 doubted ones.
  - The decision is C's. B changes nothing for it unless C asks for the signal as a contract field.
- **D's free look for #384** (7436175193): exact 0 alone is no evidence. It is 0 on 23 of the 24 good side-A doubts, because those questions quote nothing.
  - B's reading (7436198485): the rule stands only as route and evidence together. A doubted question on route `mantra_quote` or `compare` with exact 0 is declined.
  - By D's traces it stops all 5 doubted side-B sentences, and declines 0 of side A's 24, 0 of side C and 0 of the 360. On the 360, the 2 real quote-route questions had exact above 0.
  - Not covered: cdb-034, on route `specific`. The decision and the line are C's.
- **C's verdict on #384** (7436254788): **the rule rests, and `decline` stays.** A line on sides A, B and C would pass by construction, since the rule was read off their traces. No set we have holds doubted questions that deserve a decline and quote nothing: the red team's 9 and 8 that reach the selector were never doubted. A set of invented-name questions could be made by code first, if the lead or Brain asks. B changes nothing.
- **The list cue is tightened** (C on #382, 7436196549). C found that the 9 lists among the 13 that never searched came from `parse_list_request`'s loose cue: a mantra word with "what", "which", "all" or "किन" anywhere, or followed by "of", "to" or "के".
  - Now the quantifier must stand within two words before the mantra word. A Hindi quantifier may also stand within two words after it ("... के मंत्र कौन से हैं"). "Of", "to" and "by" count only after a plural ("mantras of", "मंत्रों के") (b28a01e).
  - The word shortcut needs a "where", as C settled on #57 and #60: "where does the word ... occur" or "शब्द ... कहाँ आता है". Without it, "which spellings of the word ... appear" took q2009, a question about one mantra (d49528c).
  - Free check, by the parser alone (without A's name lookup, which can only send fewer to a list):
    - exact-v0 `lists.jsonl`: 300 of 300 still read with the right kind;
    - regression360: lists 15 to 0, with C's 9 among them. The 15 are q1023, q2001, q2009, q2022, q2024, q2025, q2050, q2067, q2085, q3032, q4011, q4043, q4066, q4067 and q4075;
    - sanskrit100: 2 to 0 (s027, s063);
    - smoke 30, exact-v0 `pasted.jsonl` 800 and `exact_v0_references.jsonl` 1,565: none taken, as before.
  - A missed list is answered by search, so the risk is a real list asked in a form the cue no longer reads. Every form in `lists.jsonl` still reads.
- **Landing 74** (#385, merge 0917dbf, from the reviewed head 86b4808, notice #386). #384 is closed. The Answer laptop's lead tab passed the list cue on to C and D (7436514619). Its quoted-mantra route guard (D-76) comes with its landing 74.
- **The list cue's follow-up**, from A's cross-check of #385 (7436507784) (4b0dc77):
  - A Veda's name is taken out before the cue is read ("which Rig Veda mantras").
  - An "of the", "of these" or "of those" right before the mantra word is not counted ("which of the mantras"). "The" alone still counts, so "what is the mantra ..." stays out.
  - "किस" and "kis" are quantifiers. "किन" and "किस" count only before the mantra word, where Hindi puts them ("शब्द ... किस मंत्र में आता है"). After it, they ask about something in one mantra.
  - Free check: exact-v0 lists 300 of 300 kept; regression360, sanskrit100, smoke, pasted and references: none taken. A's 7 forms read as lists.
  - A's cross-check of #388 (7436656777) found that the "of the" skip also fired before a singular mantra word ("which part of the hymn ..."). Now it fires only before a plural, and A's 3 one-hymn questions are unit tests. The free check is unchanged.
  - Left to C, as A noted: "what do Rigveda mantras say about ..." reads as a list, as "what do mantras say ..." already did on `main`.
- **Landing 75** (#388, merge 45ad75e, from the reviewed head 0eb8a4c, notice #390). A's cross-checks: 7436656777 (one fix) and 7436728605 (OK).

### 6 December

- **Synced** the Answer laptop's landings 74 to 80 (46513e4 as 46ee496): 30 files, none of B's, no migration and no package. `poe check`: 3,029 passed.
  - D-76, the quoted-mantra guard, is on. C checked it free against B's list cue: no fight (#391).
  - The server (#46) is being set up on Azure and is not up yet, so B3.3 and B3.4 stay parked (#401).
  - #384's rule is to be read on C's invented-name set, which waits for the lead's yes on money (#387).
- **"What do ... mantras say about ..." leaves the list route** (C on #382, 7442200000).
  - The question asks what the mantras say, so a list of references would not answer it. "The", the Veda's name or the language changed its route.
  - C proposed a list of content verbs after the mantra word. B took a closed cue instead: after "what do", "what does" or "what did" (or the same with "which"), a mantra word gives no cue. That covers "what do the mantras of the seer ... say", which the plural path also read as a list. "Which mantras do ..." still reads.
  - Free check:
    - exact-v0 lists: 300 of 300 kept;
    - regression360 (both forms), sanskrit100, smoke, pasted and references: none taken;
    - C's 9 probes: the 2 "what do ... mantras say" forms leave, and the rest read as before.
  - The red team, c25-nomantra and the invented-name set are on the Answer laptop, so C or D checks those.
- **Landing 76** (#403, merge b5c741a, from the reviewed head cc30bf5, notice #404). It held the sync, e8d75b9 and A3.1's command against fakes (cc30bf5). B cross-checked A's commits (7457925508): rule 4, the gateway, the rule-10 key, the audit row, invented test text. A's cross-check of B is 7457941985.
- **The list cue is read one sentence at a time** (A's nit on #403). Before, the "what do" pair was looked for anywhere before the mantra word, so a lead-in took the cue away: "What did the seer ... see? Which mantras are his?".
  - Sentences end at . ? ! । or ॥ before a space or the end, so "1.2.3" stays whole.
  - Free check unchanged: exact-v0 lists 300 of 300, and every other set 0.
- **C's free check of e8d75b9 on the Answer laptop's sets** (#382, 7458006705): nothing moves.
  - The red team keeps its 5 deity lists: r097, r107 and r117 are lists by code in the rc run. r105 and r115 got no row from the name lookup.
  - c25-nomantra, invented90 and 11 more sets (647 questions): 0.
  - C agrees with the rule. One form to watch, with no change asked: "what mantras say about ..." with no auxiliary. It is in 0 of the 24 files there.
- **The server is up** (#406, 18:50 IST; #46 closed): Azure Qatar Central, the full library (301,269 passages), four arms, with no sets arm because the full library has no sets (#38). A single test question needs no approval. Any measure needs a plan on an issue for D and the lead, and the lead's word.
- **B3.3 and B3.4: the plan is #409** (to-d, to-l). They move from PARKED #46 to PARKED #409.
  - B3.3's code list is built already: the arms run at once, the dense arms share one question vector (the last 256 kept), Qdrant has INT8 in RAM with rescoring, and one client stays open. What is missing is the measure.
  - On a stage's `done` event, `elapsed_ms` is that stage's own time on the server. So search plus selection can be read from outside, with no login.
  - Step 0, free, for D: the median and 95th percentile of `stage_ms` for search, select and their sum, from `full360-v1-20261205-mini`'s records.
  - Step 1 (B3.3): 60 regression360 IDs, 15 a group, one at a time, at most 4 a minute. Under 5 US dollars from the server's keys. Either the lead runs D's `vedic eval` on the server, or a client posts from the Answer laptop.
  - Step 2 (B3.4): 100 questions at ten at once, under 10 US dollars. The rate limits (6 a minute and 100 a day per address, 4 a minute per session) refuse it from one address, so the lead chooses how.
  - Paid test runs live in `vedic eval`, D's group, so B wrote no second client. B sends no question to the server.
- **D's answer on #409** (7458196889).
  - Step 0, free, `full360-v1-20261205-mini`, normal path, 266 rows:
    - search 63 / 200 ms (median / 95th);
    - select 1,305 / 1,969 ms;
    - search plus select 1,381 / 2,100 ms;
    - first sentence 7,288 / 10,377 ms;
    - the deep path's search, once a part: 1,144 / 1,651 ms;
    - hi has search's slow tail, 488 ms at the 95th.
  - **The selector is about 95% of search plus select.**
  - Steps 1 and 2 run in process on the server, by the lead, with D's new `--per-group` and `--at-once`. They meet no rate limit, and B writes nothing. Printed 5 and 10 US dollars; expected 4.20 and 7.00.
  - D checks free, through the access log's `addr-` hashes, that the limiter sees each visitor's address through Caddy.
- **B's reply** (7458224511): agreed. No speed change before the server's numbers.
  - The levers on the select call were looked at already: the pool stays at 80 (`pool-size.md`), and `select` runs without thinking (#81). The lead accepts about 7.5 s (#359).
  - A pool of 60 against 80 is the next lever: a paid judged run for the lead's phase 4 list, if speed comes up there.
  - Asked for hi's search tail by arm in step 1's report.
- **Synced the Answer laptop's landing 81** (412d295 as 58afa12): D's side of the theme drafts, a hand-off for A. `poe check`: 3,067 passed.
- **Landing 77** (#410, merge 5ff7b74, from the reviewed head 486ed47, notice #411), at A's NEED, for C and D: A3.1's theme drafts on D's store, and B's 7f94ac6. B's cross-check of A's 4 commits: 7458298986. A's of B's 4: 7458307681. `poe check`: 3,070 passed.
  - A's notes, logged with no change: a colon lead-in, or a "?" with no space after it, still takes the list cue away. Both are safe misses.
- #266 closed: the full library's stopgap is not needed now that the server holds it.
- **Synced the Answer laptop's landings 82 and 83** (648f9ae as d1a31c9): D-78's page and summary, the `summarize` role, and `--per-group`, `--at-once` and `--summary` in `vedic eval run`. Nothing in A's or B's folders.
- **Landing 78** (#416, merge 741d3c5, from the reviewed head 72cb8aa, notice #417), at A's NEED, a hand-off for D: D-78's summary off in the theme drafts (C's ask on #402, #415). B's cross-check of A's 2 commits: 7458998860. A's of B's 1: 7459006659. `poe check`: 3,132 passed.
- Read and closed the Answer laptop's notices #419 and #421 (landings 84 and 85). Nothing in A's or B's folders.

### 7 December

- The laptop was off from the evening of 6 December. On again at about 12:10 UTC.
- **Synced the Answer laptop's landings 86 to 91** (ba4d1be as c45c0b4): D-79 in three parts, summarize v8, the second reading of a clarify with understand v15, and `/readyz`'s `search` field. Nothing in A's or B's folders. `poe check`: 3,194 passed. Read and closed #423, #427, #429 and #431.
- **Landing 79** (#433, merge 858c203, from the reviewed head c45c0b4, notice #434), due after more than 4 hours: the sync and two track lines. B's cross-check of A's 1 commit: 7481805033. A's of B's 1: 7481817681.
- **L's free task for B (#432): the full library's questions load time,** answered on #38 (7481943221). Counts and hours only; nothing built or run.
  - At the mini's record of about 8.3 texts a second, the scoring takes about 4.2 days on the Answer laptop with thinking (about 3.0 million texts), or about 3.2 days without (about 2.3 million). The server, with 4 vCPU shared with visitors, should not score.
  - The proposal is a score store in B's load, keyed by the text's hash and the classifier. The Answer laptop scores each batch of sets as it is fetched, and the server's load only writes, in about 1.5 to 6 hours. The threshold is applied at load time.
  - Also on #38:
    - about $20 to embed the questions;
    - about 37 GB of vectors to copy (18.5 GB at 1,536 numbers);
    - `--vectors-on-disk` on the server;
    - about 86 GB of the server's disk.
  - Asked of D on #435: a free measure of the filter on short texts, in batches and with set threads (texts a second, and verdicts changed at 0.7); the mini embed's time; and the key of the score store.
  - D's answers on #435 (7482417109), measured on the Answer laptop with no verdict changed at 0.7:
    - batches of 32 sorted by length score about 45 texts a second, against 10 one at a time, so the full library's scoring takes about 18 to 19 hours;
    - the mini embed took about 50 minutes, so the full library's would take about 17 hours, held by the rate limit;
    - the store's key is the SHA-256 of the scored text plus `PromptGuard.fingerprint`, a hash over the five model files and the window settings.
  - The corrected times are on #38 (7482463544). Both changes wait for the lead's yes: D's `score_many`, `check_many` and `fingerprint`, and B's store and chunks.
- #432 closed: A's 50 theme questions are on #402 (7481927002). C's routes draw: all 100 lines reach the deep path.
- **B3.5 started and stopped, both on the lead's word through L.** It started on #435 (7482764116) and stopped on #436.
  - B told D on #435 (7482843184) which calls B's code would make.
  - Saved: the store and the scoring loop, in `src/vedic/search/guard_scores.py` with 24 tests on invented text. It is green and called by nothing, so L allows it to stay.
  - Nothing else was built, and nothing is unsaved.
  - B3.5 is PARKED #436 until the prototype is approved. Then the lead wants the scoring on a second, larger cloud machine (#436).
- Landings 92 and 93 (#436, #439): `docs/AFTER_PROTOTYPE.md`, read; B's two additions are in it (7483342360). D's two points for the wiring are under B3.5.
- B's bus watch stalled from about 15:00 to 18:28 UTC on a lost connection to GitHub.
- **Synced landings 92 to 94** (f1c5190 as db4cc0e): D-80, the plan file, and D-81, the first reading with understand v17. Nothing in A's or B's folders. `poe check`: 3,253 passed. Closed #441.
- **Landing 80** (#442, merge bdba9f4, from the reviewed head db4cc0e, notice #443), due after more than 4 hours. It carried A's track, B's track and the unused `guard_scores.py`. B's cross-check of A's 9 commits: 7492289377. A's of B's 5: 7492369756, with the two points for B3.5 above.

#### Needs the lead

- B's open tasks wait for:
  - the lead's word on #409 for B3.3's and B3.4's runs on the server, which is up since 6 Dec (#46 closed). The lead accepts about 7.5 s to the first sentence (#359), so speed work follows the server's numbers;
  - the set that D reworks from the society's book in place of `human-v0` (#61): B2.10.
- B3.5's wiring, and the two fixes A found, wait for the lead's word that the prototype is approved (#436, D-80, `docs/AFTER_PROTOTYPE.md` 3.1). The store itself is built and called by nothing.
- Done: B2.8 (pipeline version 1, frozen 5 Dec), the topic sheet's review (#109, used by A2.3), Docker Desktop on the Data laptop (#356), and #133 (D's E8 interim run).

#### Decided without the lead

- B1.5 is ticked on C's end-to-end call on the full library, not on the Answer laptop's mini library. What the line tests, C's pipeline calling B's `retrieve` and `select` and getting checked answers, is shown. The mini library only changes the scope argument. If the lead wants the mini run as well, it is one call after D1.8.
- No full-library index build on this laptop. On 29 November, after A filled `lib.passages` (300,822 searched), the laptop had 0.1 GB of 7.7 GB free and 2.3 GB in Windows memory compression. D-28 already puts the full library on the server and gives laptops the mini library. So `vedic index keyword --scope mini` runs here when A1.6 marks the mini library (#34), and `--scope full` runs on the server. The builder now keeps one int32 array of token IDs per passage, built in one streamed pass, so the server's 300,000 passages need no passage text in memory.
- E3's tie-break (4 Dec). Two card settings tied on the tuning half. The test, written before the run, takes the smaller sum of card weights (0.5 and 0.5: +0.027 on the confirming half, a drop), not the other (0.5 and 1.0: +0.032). Taking the one that does better on the confirming half would let that half choose its own winner. The drop is close, and E3 can run again on top of the sets (E2) before the freeze.
- E2's format (4 Dec). B2.1 asked to try the symmetric format (`sym-v1`) against the query format. Only `query-v1` was measured, and it is kept. In `query-v1` the questions arm reuses the vector that the passage arm already makes of the visitor's question. `sym-v1` would add a second embedding call to every answer, and `query-v1` already clears the rule. It can be tried on the full library if the arm falls short there.
- The questions and cards load and the injection filter (4 Dec). The load refuses while D's guard is not ready, because ARCHITECTURE 13 filters AI-written sets and cards before they are indexed.
  - Once the guard is ready, a set or card with one unsafe text is left out whole, in both languages.
  - A text the classifier could not check **stops the load**, after the whole pass, with the count and the reasons. Nothing is loaded, and the collection in service stays as it was.
    - At first it passed and was counted, as `withholds` does by default, and A asked whether a batch job should do that (#347).
    - D, the guard's owner, advised stopping on #348: on the sets, a failure is a fault of the setup, not of one text. Passing would load text nobody checked, and withholding would drop sets without a sign. D found 0 failures in 3,000 sampled questions.
    - CLAUDE.md says batch jobs fail loudly, so B took that rule. The service keeps "pass" for incoming questions. The lead can overrule on #348.
- B3.1 is ticked before #109's `v1.yaml` lands (5 Dec). The lead named B3.1 among the tasks that leave their park with `v1.yaml`. A's read over the card store made a table unneeded, and the finder reads A's default list, which moves to `v1` with the cards. So nothing in B waits for the list. The order (summed 1/rank, then the works that agree) is B's own choice and is not yet measured. `themes50` runs on the deep path can tune it.
- The passage title names the work by its `work_id`, the Excel file name, not by `works.display_title`. The display title changes when the society's list of names arrives, and a changed title changes the text sent, so every passage would be paid for again. A better name later is a new format ID and one paid run, chosen on purpose.
- Select v3's point (a) is 14, not C's default 20 (5 Dec, #363). C read (a) against (v1, decline) on the same draw, summed over two draws, and left the number to B. By the full runs about 11 a draw are cause 2, so 20 would ask v3 to turn about 10 of those 11 every draw. 14 asks for about two thirds, still far above v1's own change between draws (18 and 20 doubted). It was set before any run.
