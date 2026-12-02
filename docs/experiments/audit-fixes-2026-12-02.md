# Audit fixes of 2 December 2026: the ledger

The lead gave an audit of the current code (it read commit ebd2809) to three new tabs on the Answer laptop: `Fix brain`, `Fix A` and `Fix B`. This file is the handback: one row for each item of the audit. It holds commit IDs, counts and question IDs only. No library text, no visitor question, no key.

- The fixes start from `1687b98`, where `main` and `answer` were one commit.
- Every fix commit is on the branch `answer`, written as `L: for <owner>: ...`, with its files named. The lead said yes to that form on 2 December at 19:24 IST.
- No fix tab made a paid run, wrote a migration, added a package, changed a contract, a guard file, a file in `config` or a prompt's default.
  - **Corrected on 3 December by the lead tab, from the call log:** this line said "No fix tab made a paid call". The call log of 2 December UTC holds, beside one test question of session C, 303 calls of the role `understand` and 72 embedding calls with no tag, in three bursts between 15:00 and 17:00 UTC, about 0.09 US dollars in all. They are three runs of the tests on the real library: `uv run pytest -m data` also selects the search tests that carry both marks, `data` and `paid`. To run the library tests without a paid call: `uv run pytest -m "data and not paid"`. Since c05a5ba (3 December) plain `-m data` skips paid tests as well: a paid test runs only when the mark expression asks for paid.
- On 2 December the lead answered eight questions in the tab `Fix brain` (section 3). Three of the answers changed a default in code. Every other new behaviour sits behind a switch that is off.
- Each owner session (A, B, C, D, X) read the commits in its own files, read only, through the tab `Brain`. Every fix commit named in this file has been read by its owner, and some fixes were corrected on those reads.
- The decisions are in `docs/DECISIONS.md` as D-68 (what the audit changed) and D-69 (the lead's eight answers). The runbook follows the fixes: session D's commits `4be241e` to `e5bc122`.
- The full check on the folder (`uv run poe check`), at `e5bc122`: 2,401 passed, 114 deselected, the repo guard passed on 731 files. Web, as session X ran it at `17aeee8`: `npm test` 105 passed, the view tests 50 passed, typecheck clean. The audit's own baseline was 1,778 Python tests and 110 web tests.
- The tests that need the local library (`uv run pytest -m data`), at `7765c19`: 109 collected, 4 failed, none caused by a fix. Three tests in `tests/integration/db` are written for the scratch database (`VEDIC_PG_DB=vedic_scratch`): on the live one their invented mantra ID meets a real one, each inside a transaction that is rolled back. The fourth expects the latest ingest run to have changed nothing, and run 3, the re-ingest of D-66, changed 776 data-issue rows. No fix touched `src/vedic/db`, the ingest, a migration or those tests.

## 1. Launch gates that are still open

These need a person. A fix tab starts none of them.

| Gate | What is missing | Who |
|---|---|---|
| Full-library vectors | The full library runs on exact and keyword search only: 14,759 of 300,822 passages have a vector, and no collection stands behind `passages_full`. The lead allowed the embedding run on 2 December, 24.00 US dollars at most. The load itself is fixed so that a laptop can hold it (4.4). Not decided: where the full library is loaded, because D-28 names the server | The lead (D-28), then session D |
| A like-for-like baseline | No verified answer baseline of the full pipeline exists. Runs made before 2 December carry no manifest, so `compare` says "not a verified like-for-like pair". The lead allowed the run on 2 December, about 25 US dollars. It is made after the landing, on the defaults of section 3 | Session D |
| Meaning check | The set is built and was never run against the real check. The lead allowed the run, 0.03 US dollars | Session D |
| Scholar marks | `human-v0` and the check-v0 points are missing on this laptop. Fully right at 85 %, right declines at 90 % and theme coverage at 70 % are not measured by people | The lead and the society |
| Judge against people | The judge agrees with people on 100 answers at 85 %: not yet done | The lead and the society |
| The content guard (#168) | The interface is built. The guard in use says it is absent and blocks nothing | The lead (licence, two packages) |
| Deity and seer lists (#265) | 24 deity and 12 seer lists hold more than the fixtures expect. Whether merged spellings and the seer's first-word alias are right is a question about the data. Until it is decided the extras are counted and named, and fail nothing | The lead and the society |
| Three switches that wait for a measured run | The named-mantra pool, the bounded deep reading and the request-wide deadline are built and off. Each needs a paired run before it can become a default (section 4) | The lead (paid runs) |
| Server rehearsal | Database roles, proxy, streaming, backup and restore, alias restore, mode rollback on disposable infrastructure: not rehearsed | The lead (#46) |
| Twenty seconds | The share of hard questions that must end within 20 seconds is not agreed with the society. In the kept runs 21.5 % of deep answers end within 20 seconds | The lead and the society |

## 2. One row for each item

States: **fixed** means fixed and verified by tests that failed before. **measure** means built and waiting for a measured run. **lead** means waiting for the lead or the society.

### Section 1. A baseline that can detect the fixes

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 1.1 Run manifest | fixed | 0919040, fc402d4 (D) | A run kept its commit and one hash of `config`. Prompts, models, library, keyword builds, vector collections and wired settings were not kept | `run.json` holds a manifest of all of them. `uv run vedic eval manifest --max-usd 0` prints it for a laptop and names every evaluation set as present or MISSING | tests/unit/evals/test_manifest.py | none |
| 1.2 Runner and API parity | fixed | 0919040, 575725e, 718aeb6 (D) | A run could not be given the approved-answer store or an operating mode, so no run was like the service | One test asks five kinds of question through `POST /v1/ask` and through the runner. Both are built by `wiring.live_pipeline`. The events a visitor sees are equal one by one: a reference, a list, an approved partial answer, a theme question, an unanswerable one | tests/unit/evals/test_parity.py | none |
| 1.3 Run states and resume | fixed | 0919040, aa2deb9, 181aa01, fc402d4 (D) | On a copy of 1687b98, a nightly run stopped at its ceiling after 1 of 3 questions. The same night again printed "Items: 0 questions" and reused it as finished | A run is running, interrupted, budget_stopped, partial or completed. A summary alone never counts. `--resume` refuses a change in what a question passes through and names it: eleven folders and files of code, the settings that can change an answer, the prompts, models, library and indexes. The cap, the rate limits and logging are left out, and a run that closed on `--limit` goes on when it is given more (the lead's answer 5). The nightly goes on with an unfinished run. The results report names every run that is not whole before its table | tests/unit/evals/test_run_resume.py, test_nightly.py | A night whose resume is refused stays unfinished. No second run starts by itself; a person starts one by hand under a new name (runbook, section 4) |
| 1.4 Old comparison points | lead | none | none | The old runs load and resume as before, with a notice. Kept as they are: exact plus keyword 214 of 360 on regression360; the run p180-r80-any-think | test_run_resume.py | The paid baseline, allowed, section 4 |

### Section 2. What visitors see

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 2.1 Approved answers | fixed | ee73ea9 (C), 8c05953, 17c15ba (D), 22f978e (X), and by the sessions 6a02e4c (D), 0dedd09 (X) | An approved two-part partial answer came back with no part headings, no works, no reference numbers and no partial notice | It is served as the page first drew it. An answer that cannot be served whole is refused at approval with a reason, is left out of the store's matches, and the review screen says why | tests/unit/api/test_approved_path.py, tests/unit/ops/test_approved_whole.py, web view tests | The audit row in the database drops `approved_decision`: that needs a migration. An approved quote is not proved again after a library rebuild |
| 2.2 Restricted modes | fixed | 03781bc, 5a66837 (C), 5723034, 0c18933 (D) | 20 of 64 rows of the mode table failed. `passages_only` could serve an approved answer, and past the cap paid calls were still made | A decision table of mode, budget and kind of question asserts the result and every call made. A list by code is given in every mode but `off`, also past the cap, with no call at all (the lead's answer 2) | tests/unit/answer/test_mode_table.py, test_modes.py | The runbook's mode sentence is session D's to correct, through Brain |
| 2.3 Follow-up to a partial answer | fixed | 3b051cf (D) | The earlier turn held only the partial notice | It holds the notice, each part's heading and sentences, and the references | tests/unit/api/test_follow_up_partial.py | The understand step reads only 600 characters of an earlier answer |
| 2.4 Roman Hindi | fixed | dda2a28, f3afa95 (C), 0d87e5e (D), 7dbedf2, 17aeee8 (X) | A deep answer's headings came out in English for a Roman Hindi reader. An early error replied in English. A Devanagari approved answer could be served to a Roman Hindi question | Language and script are carried apart through headings, fixed replies, approved answers and the page. An approved answer's script is read from its own words, with quotes and cited texts left out. The visitor's question above a Roman Hindi answer is tagged `hi-Latn` | tests/unit/answer/test_language_paths.py, test_answer_script.py, web view tests | A Hindi reader should look at the romanised headings. A writer that answers in English is still not caught. The review screen cannot tag `hi-Latn` yet (session X) |

### Section 3. Citations, support and declines

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 3.1 Unchecked sentences | fixed | 62056a28, 97b0915 (C) | After a time-out, a bad reply, a refusal or a provider failure of the support check the sentence was shown as not checked (D-57) | Such a sentence is never shown (the lead's answer 1). The answer is the checked sentences with the partial notice, or the fixed decline when none is left. `show` keeps D-57's rule as a value for a measured run. Session C's read: no such sentence can reach the stream on any answer path, the deep path's gap round and the deadline cut included | tests/unit/answer/test_unchecked_policy.py | Two ways stay outside it, both intended: a measured run with the support check off shows every sentence, and an approved answer is served as a person approved it. D-57's sentence is marked replaced by D-69 |
| 3.2 Named references | fixed | 19ae108 (C) | A sentence naming a mantra the library does not hold was shown, alone or beside a real reference | It is dropped as `unknown_mantra`, unless the cited commentary itself names that reference | tests/unit/answer/test_named_references.py | A hymn that does not exist is still not caught. On the mini library a real mantra outside mini is dropped too |
| 3.3 Selector failure | fixed | c938d4c, b75b3b3 (B), 22cb287, c9e8168 (C), 01d295e (D) | A selector reply that was cut off came back as a real choice of the first passages, with no trace in the record | The failure is named in the record. The answer written from the pool's first passages is partial at most and carries the partial notice (the lead's answer 3). `write` and `decline` stay as values | tests/unit/search/test_select_failure.py, tests/unit/answer/test_selector_failure.py | A paired run can still measure `write` against `partial`, section 4 |
| 3.4 Meaning, not only quotation | measure | d4df46e, 4c4b1e9 (D) | check-v0 broke points only by swapping citations. A sentence that cites the right passage and changes its meaning was never tested | An invented bilingual set of 42 points changes one detail at a time. The report gives missed unsupported claims and wrongly dropped faithful claims apart | tests/unit/evals/test_check_meaning.py | The paid run, allowed, section 4. q1002, q1026 and q1032 stay with a person |
| 3.5 Stage diagnosis | fixed | 01d295e (D) | Routing, a failed selector, selector doubt and the checks by code were one stage or none | `vedic eval misses` names them apart and takes `--reviews`: a record a person accepted counts as the expected one | tests/unit/evals/test_misses.py | The reviews of q1005, q1021, q1024, q1032 and q1048 are for a person to write. Session D's note: an accepted record belongs with the set, not with one run |

### Section 4. Lists and retrieval

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 4.1 Lists by Veda | fixed | e1f8c86, b4ad443, 4ca52f6 (B), 77c0a81 (C) | One deity's list gave 2,751 with the Rigveda, the Samaveda or no Veda named | Rigveda 1,730, Samaveda 323. Count, first page, reply text, references and hash follow the Veda | tests/unit/search/test_list_vedas.py and the data test | none |
| 4.2 List scoring | fixed; 36 fixtures with the lead | 9c7c118, 181aa01, 36534d4, da6e87a (D) | exact-v0 scored deity 60 of 60 and seer 60 of 60 although 36 lists held mantras not expected, and said nothing about them | A list is wrong for a missing mantra, a duplicate, a wrong-Veda mantra, a wrong count or a wrong first page. An extra mantra fails a metre or word list. In a deity or seer list it is counted and named and fails nothing until #265 is decided (the lead's answer 4); its count and first page are then judged with the extras in. Full library: references 1,565 of 1,565, deity 60 of 60 with 24 lists carrying extras, seer 60 of 60 with 12, metre 60 of 60. `vedic eval exact` prints the lists with extras under each share | tests/unit/evals/test_exact_lists.py | #265 |
| 4.3 Named-mantra pool | measure | 869bfcb, bd54733 (C), d3413f3 (D) | The pool took the first 80 passages in storage order: 4 of 12 works for two mantras | A switch, `named_allocation`: `storage` is today's order and the default; `balanced` serves every mantra and work in turn | tests/unit/answer/test_named_pool.py | The paired run, section 4 |
| 4.4 Dense coverage | fixed; the vectors await the load | 3b048dc, 7765c19 (B) | No check existed. And `vedic index load` made every point in one list before the first write: about 14.7 GB for the full library, on a laptop with 15.2 GB (found by session B on 2 December) | `uv run vedic index preflight --scope mini` and `--scope full`, read only. Mini: all 14,759 covered. Full: lexical fallback, 285,914 keys missing. The load checks the archive for every vector first, then writes 256 points at a time: about 0.6 to 0.7 GB, measured on the real full library with no write. `--vectors-on-disk` and `--keep` are options with today's defaults | tests/unit/search/test_preflight.py, test_load_streams.py | The embedding run and the place of the load, section 4. Session B's edge for later: a load that stops partway leaves a half-built collection with no alias, and with `--keep 2` the next load could keep it as the build before; `--keep 1` is not affected |
| 4.5 Quarantined cells | fixed | 515b93c, b8a65ca (A) | Cards and sets of the 776 left-out mantras carried their deity, seer and metre cells and were served by search | They are written without the three cells under a key of their own. Search serves none made with them | tests/unit/knowledge/test_quarantine.py and the data test | One line under D-66, written by Brain with the lead's word |
| 4.6 Word lists (found by session A) | fixed | d8e33d9, b8a65ca, 50f2500 (A), 326b0e1 (C) | A word question about a word that is not stored got the list of a Hindi question word | No list then, and the normal path. Among question words the one next to the cue wins, then the earliest, never the longest. Session A read it on the full library: closed for every word that is not itself a question word | tests/unit/library/test_list_question_words.py | Session A's known limit: a word that is itself a question word, asked in the two phrasings that put the possessive particle between the word and the cue, gets the particle's list. Of the 25 such stored words 1 gets its own list there, against 25 of 25 in four other phrasings and 24 of 25 in a fifth. Session A leaves the code as it is and notes it in its track |

### Section 5. Safeguards and operations

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 5.1 Content guard | lead | b581ebc (D), 718aeb6 (D) | No interface existed | One interface for a question and for a generated card or set. The guard in use is absent and says so; `/readyz` shows it | tests/unit/guard/test_content_guard.py | #168 |
| 5.2 Spend under many callers | fixed | bbfb050, 021c7f5, 41910da, bc85af9, da6e87a (D), and by session D bfbbd62 | On a copy of 1687b98 two calls with room for one and a half were both sent | Every paid attempt takes a hold for its worst case in one step with the cap check. Four processes racing for the last room take exactly what fits. A stream that broke or was left early is logged at an upper bound, its prompt and what it had written, and its hold is given back; a time-out or a cancel before any text keeps its hold for the day. `vedic ops holds` lists the holds. `--release <key> --by <label>` gives one back only to a person who types yes, and each release stays in a file that is never removed and that the backup copies with the call log (the lead's answer 6) | tests/unit/llm/test_holds.py, tests/unit/ops/test_spend_cli.py, test_backup.py | A batch create that timed out keeps its hold and its retry takes a second one, on purpose: the first may exist |
| 5.3 Memory and blocking work | fixed | 8846407, 41910da (D), 8755d20 (C) | 3,000 rate-limit windows stayed from 1,000 visitors who had left. A slow audit write or library read stopped every other stream | Empty windows are dropped. The audit row, the report and six library reads run off the event loop | tests/unit/guard/test_limits.py, tests/unit/api/test_ready.py, tests/unit/answer/test_off_the_loop.py | none |
| 5.4 Privacy | fixed | ab51507 (D, with the shared src/vedic/core/text.py) | A range of five-digit Rigveda serial numbers became `[phone]` | It stays whole. 36 new cases hold that phones which only look like serials are still redacted | tests/unit/test_redact.py | Section 5 below |
| 5.5 Readiness | fixed; the rehearsal is open | 41910da, 718aeb6 (D) | `/healthz` was the only check and says ok with no pipeline and no database | `GET /readyz`: 200 when a question can be answered, 503 when not. It names the pipeline, the database, the arms, a lexical fallback and the mode. It stays inside: the proxy does not pass it | tests/unit/api/test_ready.py | The server rehearsal |

### Section 6. Speed of hard questions

| Item | State | Commits (owner) | What is true now | Still open |
|---|---|---|---|---|
| 6.1 Timing of a request | fixed | 1d30a7d (C), 44e21ac, 2a5f293 (D) | The record and the runner's trace hold the time to the first sentence and to the end, documents and characters by stage, session C's paid calls, retries, cache reads, and an embedding that was started and never used | The database row keeps only its columns: these reach the file log, not the table |
| 6.2 Redundant work | fixed | 25f107f (B), a17a714 (C), fe15f5f (D) | The exact index is built once per scope and identity: 7.17 s the first time, 0.43 s after. One embedding serves every dense arm; the approved-answer match keeps its own. A question no longer pays for the approved-answer embedding when the store holds nothing it could serve in the question's language and script, which on this laptop is every question | none |
| 6.3 Bounded deep reading | measure | f3a37f5, c8e0744, 562ea7a (C), 3d60cea, fc402d4 (D) | A switch, `DeepSettings.reading`: `rank` is today's reading and the default; `bounded` shares the read limit across the plan's parts and across works. At the same limit it saves nothing; at 30,000 tokens it still covers every mantra and saves about 0.06 US dollars a deep question. A run's estimate counts a larger `--deep-read-tokens` | A paired run, section 4. The read limit is the lead's setting |
| 6.4 Request-wide deadline | lead | f8a794c (C), 074904a, 3d60cea (D) | A switch, `deadline_s`, off by default. Past it, what still runs is cancelled; the visitor gets the checked sentences already shown as a partial answer, or the fixed busy reply; a sentence whose check was cut is never shown | The lead's value. At 20 seconds a deep question would often end with the busy reply, because the deep path shows nothing before its check |
| 6.5 The report | fixed | 4c4b1e9 (D) | The results report shows deep answers within 20 seconds beside the documented 40, and how the deep path's questions ended | The share to reach, to agree with the society |

## 3. The lead's answers of 2 December

The lead answered these in the tab `Fix brain` and confirmed them in the tab `Brain`. Each is reversible.

| | Question | The lead's answer | Built in |
|---|---|---|---|
| 1 | A sentence with no support verdict | Hold it back | 97b0915 |
| 2 | A list in `approved_only` and past the cap | Give lists | 5a66837, 0c18933 |
| 3 | A failed selector | Partial | c9e8168 |
| 4 | An extra mantra in a deity or seer list, until #265 | Count only | 36534d4, da6e87a |
| 5 | Resuming a stopped run | Narrow it | fc402d4 |
| 6 | Holds kept after a cut-off call | List and release | bc85af9, da6e87a |
| 7 | Paid runs | The meaning check, the full-library vectors and the baseline | Not started. Session D runs them after the landing |
| 8 | The workbook header line in `config/tables.yaml` | Leave it | Nothing changed |

### Still open for the lead

1. **Deity and seer lists (#265).** Session A proposes one row for each stored form.
2. **Where the full library is loaded.** D-28 names the server. Session B advises a stopgap load on this laptop under five conditions (#266).
3. **The named-mantra pool.** `storage` (today) or `balanced`, after a paired run.
4. **The deep reading and the deadline.** The read limit, the deadline's value and the share within 20 seconds.
5. **The content guard (#168).** The licence and the two packages.
6. **Database columns later.** `approved_decision` and the timing fields of 6.1 reach the file log, not the table: a migration.
7. **Roman Hindi.** A Hindi reader looks at the headings code now writes.

### The switches the fixes added

None is a key in `config`: each is a field of session C's `Services` or of `DeepSettings`, and `vedic eval run` can set each for one measured run.

| Switch | Default | Other values | For a measured run |
|---|---|---|---|
| `unchecked_sentence` | `withhold` since 97b0915 (before: `show`) | `show` | `--unchecked` |
| `selector_failure` | `partial` since c9e8168 (before: `write`) | `write`, `decline` | `--selector-failure` |
| `named_allocation` | `storage`, as before | `balanced` | `--named-allocation` |
| `DeepSettings.reading` | `rank`, as before | `bounded` | `--deep-reading`, `--deep-read-tokens` |
| `deadline_s` | none, as before | seconds | `--deadline-s` |
| the approved-answer store, the operating mode | none, `normal` | `store`; the four modes | `--approved`, `--mode`, `--past-cap` |

Two options of `vedic index load`, both with the behaviour of before as default: `--vectors-on-disk` and `--keep N`. One new command for a person: `vedic ops holds`.

## 3a. What the kept runs already say, at no cost

Fix A read 17 kept runs, read only: all whole, judged, on the mini library, from 29 November to 1 December. 1,300 questions, 1,156 answers with sentences, 6,974 shown sentences. The report with the run names and question IDs is outside Git: `../vedic-local/work/fix/offline-evidence.md`.

- **For 3.1 (unchecked sentences).** 10 of 6,974 shown sentences were not checked (0.14 %). Under `withhold`, now the default, 7 answers would turn from answered to partial, 2 partial answers would lose a sentence, and none would turn into a decline. A busier server may see more time-outs than this laptop did.
- **For 3.2 (a mantra the library does not hold).** None of the 6,974 kept sentences would be dropped. No kept sentence holds a numbered reference at all, because the writers do not write references. The rule costs nothing in these runs and guards against the made-up number.
- **For section 6 (speed).**
  - Normal path, 854 answers: 11.2 s at the median, 14.7 s at the 95th percentile, 99.6 % within 20 seconds. The first checked sentence comes at 8.4 s at the median, against the target of 6.
  - Deep path, 302 answers: 24.7 s at the median, 36.8 s at the 95th percentile. 21.5 % end within 20 seconds and 98.7 % within 40.
  - Of the deep answers above 20 seconds, writing holds 49 % of the stage time and checking 26 %. Writing is the longest stage in 230 of 237.
  - How much the deep path reads (151 to 215 passages) barely moves its time: the correlation with the total time is 0.18. So bounded reading saves input tokens and cost, not seconds. The 20 seconds depend on the write call (its output length and thinking) and on the check after it.
  - q1007 was deep in all 13 runs that hold it: 18.7 to 32.1 s, under 20 once.

## 3b. The Answer laptop's baseline on 2 December

From `uv run vedic eval manifest --scope mini --max-usd 0` and `--scope full`, at `0c18933`. A run made from now on carries the same facts in its own `run.json`.

| | Mini | Full |
|---|---|---|
| Library | 14,759 passages, fingerprint 3cdab736474766c0f165 | 378,653 passages, fingerprint 400e47a70f496f0de2ab |
| Keyword builds | kw_deva and kw_roman 20261129T204656 (10,894), kw_latn 20261129T204656 (3,865) | kw_deva 20261129T205004 and kw_roman 20261129T205018 (222,161), kw_latn 20261129T205007 (78,661) |
| Vectors | passages_mini behind build 20261129T205955976624: 14,759 points, size 1536. translations_mini behind build 20261130T081411799948: 16,801 points | none: lexical fallback |
| Search state | dense | exact and keyword only |

- Settings files: app.yaml b2cb119b4d0dc699 (since fc402d4 without the cap, the rate limits and logging), models.yaml d88a77655fd9595b, pipeline.yaml d3721b3f5283910b, tables.yaml 6dec1a600a444787. Packages: uv.lock d1345bdf2abbe354. Prompts: 26 files.
- Arms that `config/pipeline.yaml` enables: exact_mantra, kw_passage, dense_passage, kw_roman.
- Evaluation sets present: smoke 30, regression360 360, sanskrit100 100, exact-v0 1,565 + 800 + 360, the red-team pack 151, the gate's 23 kept outcomes. **Missing on this laptop: human-v0 and the check-v0 points.**

## 4. Paid runs, prepared and not started

The first three are allowed by the lead (answer 7). No fix tab runs one.

| Run | Command | Estimate | Acceptance |
|---|---|---|---|
| Vectors of the full library (allowed) | `uv run vedic embed passages --scope full --max-usd 25`, then, where the lead decides, `uv run vedic index load --collection passages --scope full --vectors-on-disk --keep 1`, then `uv run vedic index preflight --scope full` | 24.00 at most | The preflight prints DENSE and exits 0: 300,822 points, nothing missing, extra or stale. Before a timed run, a handful of full-library questions through the service, the first right after a Qdrant restart (session B) |
| Meaning check (allowed) | `uv run vedic eval check --meaning --max-usd 0.05` | 0.03 | Both rates at most 0.10, overall and in English, Hindi in Devanagari and Hindi in Roman letters |
| A like-for-like baseline (allowed) | `uv run vedic eval run --set regression360 --approved store --run-id <name> --max-usd 26` | 25.20 at 0.07 a question | State completed, a manifest with nothing dirty, no wrong reference, no inexact quote, no error. It is the base every later run is compared with |
| Named-mantra pool | Two runs of the named-mantra and compare questions, `--named-allocation storage` and `--named-allocation balanced` | 0.07 a question | Balanced is no worse on quality, with no rise in wrong or unsupported citations |
| A failed selector | The questions whose record holds `select.` in `calls_ended`, `--selector-failure write` against the default | 0.07 a question | Fully right is no lower under `partial` |
| Deep reading | The deep questions of regression360 on mini, three runs: today's, `--deep-reading bounded`, and `--deep-reading bounded --deep-read-tokens 30000` | about 0.17 a deep question, about 20 questions a run | Bounded at the same limit is no worse on quality and cites more works; at 30,000 it is no worse and costs about 0.06 less a question |
| A deadline | The 20 theme questions with `--deadline-s 30` and `--deadline-s 40`, against today's | about 0.17 a question | Count the answers that turn partial or busy, and their judged quality |
| Unchecked sentences | Free first: the 17 kept runs already show 7 of 1,156 answers turning partial and none declined. A paid run only if the lead wants it on new answers: `--unchecked show` against the default | 0.07 a question | No more than 2 % of answers turn into a decline |

Each command prints its own estimate first with `--max-usd 0`.

## 5. Library words in the history

The text guard's own index was run over all 951 commits, read only. It found two places.

- `4913598`: three questions of sanskrit100 held five library words in a row. They were reworded on 30 November in `c1c50a7`. Today's file is clean; the three lines stay in the history of `main`.
- `6412d24`: `config/tables.yaml`, line 1076 today, holds one workbook column header, a commentator's name of seven words, which also stands in the library. It is still in today's file, and it is the only line the guard names in the whole tree. It was committed before the guard existed. The lead's answer 8: it stays.

The old benchmark's files, which the guard leaves out by rule, hold mantra words on purpose: `legacy/c2` and the three question files drawn from it. Nothing was changed. A rewrite of the history or a transfer of the repository is the lead's decision, and was not asked for.
