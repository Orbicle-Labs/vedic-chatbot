# Audit fixes of 2 December 2026: the ledger

The lead gave an audit of the current code (it read commit ebd2809) to three new tabs on the Answer laptop: `Fix brain`, `Fix A` and `Fix B`. This file is the handback: one row for each item of the audit. It holds commit IDs, counts and question IDs only. No library text, no visitor question, no key.

- The fixes start from `1687b98`, where `main` and `answer` were one commit.
- Every fix commit is on the branch `answer`, written as `L: for <owner>: ...`, with its files named. The lead said yes to that form on 2 December at 19:24 IST.
- No fix tab made a paid call, wrote a migration, added a package, changed a contract, a guard file, a setting in `config` or a prompt's default.
- Each owner session (A, B, C, D, X) read the commits in its own files, read only, through the tab `Brain`.
- The full check on the folder: 2,316 passed, 114 deselected, the repo guard passed on 722 files (at `8755d20`). Web, as Fix B ran it: `npm test` 100 passed, the view tests 46 passed, typecheck clean. The audit's own baseline was 1,778 Python tests and 110 web tests.

## 1. Launch gates that are still open

These need a person. Nothing below is decided or started.

| Gate | What is missing | Who |
|---|---|---|
| Full-library vectors | The full library runs on exact and keyword search only: 14,759 of 300,822 passages have a vector, and no collection stands behind `passages_full`. Embedding the rest is estimated at 24.00 US dollars at most | The lead (above 20 dollars) |
| Scholar marks | `human-v0` and the check-v0 points are missing on this laptop. Fully right at 85 %, right declines at 90 % and theme coverage at 70 % are not measured by people | The lead and the society |
| Judge against people | The judge agrees with people on 100 answers at 85 %: not yet done | The lead and the society |
| A like-for-like baseline | No verified answer baseline of the full pipeline exists. Runs made before 2 December carry no manifest, so `compare` says "not a verified like-for-like pair" | The lead (a paid run) |
| Unchecked sentences | A sentence whose support check gave no verdict is still shown (D-57). The stricter policy is built and off | The lead |
| The content guard (#168) | The interface is built. The guard in use says it is absent and blocks nothing | The lead (licence, two packages) |
| Deity and seer lists (#265) | 24 deity and 12 seer lists hold more than the fixtures expect. Whether merged spellings and the seer's first-word alias are right is a question about the data | The lead and the society |
| Server rehearsal | Database roles, proxy, streaming, backup and restore, alias restore, mode rollback on disposable infrastructure: not rehearsed | The lead (#46) |
| History of the repository | Two places in the history hold library words (section 5). A rewrite or a transfer is a separate decision | The lead |
| Twenty seconds | The share of hard questions that must end within 20 seconds is not agreed with the society | The lead and the society |

## 2. One row for each item

States: **fixed** means fixed and verified by tests that failed before. **was fixed** means already right, now proved. **measure** means built and waiting for a measured run. **lead** means waiting for the lead or the society.

### Section 1. A baseline that can detect the fixes

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 1.1 Run manifest | fixed | 0919040 (D) | A run kept its commit and one hash of `config`. Prompts, models, library, keyword builds, vector collections and wired settings were not kept | `run.json` holds a manifest of all of them. `uv run vedic eval manifest --max-usd 0` prints it for a laptop and names every evaluation set as present or MISSING | tests/unit/evals/test_manifest.py | Session D asks to narrow two parts (point 3 in section 3) |
| 1.2 Runner and API parity | fixed | 0919040, 575725e, 718aeb6 (D) | A run could not be given the approved-answer store or an operating mode, so no run was like the service | One test asks five kinds of question through `POST /v1/ask` and through the runner. Both are built by `wiring.live_pipeline`. The events a visitor sees are equal one by one: a reference, a list, an approved partial answer, a theme question, an unanswerable one | tests/unit/evals/test_parity.py | none |
| 1.3 Run states and resume | fixed | 0919040, aa2deb9, 181aa01 (D) | On a copy of 1687b98, a nightly run stopped at its ceiling after 1 of 3 questions. The same night again printed "Items: 0 questions" and reused it as finished | A run is running, interrupted, budget_stopped, partial or completed. A summary alone never counts. `--resume` refuses a changed prompt, setting, library or index and names it. The nightly goes on with an unfinished run. The results report names every run that is not whole before its table | tests/unit/evals/test_run_resume.py, test_nightly.py | Point 3 in section 3 |
| 1.4 Old comparison points | lead | none | none | The old runs load and resume as before, with a notice. Kept as they are: exact plus keyword 214 of 360 on regression360; the run p180-r80-any-think | test_run_resume.py | The paid baseline, section 4 |

### Section 2. What visitors see

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 2.1 Approved answers | fixed | ee73ea9 (C), 8c05953, 17c15ba (D), 22f978e (X), and by the sessions 6a02e4c (D), 0dedd09 (X) | An approved two-part partial answer came back with no part headings, no works, no reference numbers and no partial notice | It is served as the page first drew it. An answer that cannot be served whole is refused at approval with a reason, is left out of the store's matches, and the review screen says why | tests/unit/api/test_approved_path.py, tests/unit/ops/test_approved_whole.py, web view tests | The audit row in the database drops `approved_decision`: that needs a migration. An approved quote is not proved again after a library rebuild |
| 2.2 Restricted modes | fixed | 03781bc (C), 5723034 (D) | 20 of 64 rows of the mode table failed. `approved_only` gave a list, `passages_only` could serve an approved answer, and past the cap paid calls were still made | A decision table of mode, budget and kind of question asserts the result and every call made | tests/unit/answer/test_mode_table.py | The lead's choice: a list by code in `approved_only` (today: not given, as the runbook says) |
| 2.3 Follow-up to a partial answer | fixed | 3b051cf (D) | The earlier turn held only the partial notice | It holds the notice, each part's heading and sentences, and the references | tests/unit/api/test_follow_up_partial.py | The understand step reads only 600 characters of an earlier answer |
| 2.4 Roman Hindi | fixed | dda2a28 (C), 0d87e5e (D), 7dbedf2 (X) | A deep answer's headings came out in English for a Roman Hindi reader. An early error replied in English. A Devanagari approved answer could be served to a Roman Hindi question | Language and script are carried apart through headings, fixed replies, approved answers and the page | tests/unit/answer/test_language_paths.py | A Hindi reader should look at the romanised headings. A writer that answers in English is still not caught |

### Section 3. Citations, support and declines

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 3.1 Unchecked sentences | lead | 62056a28 (C) | Five cases confirm today's rule: after a time-out, a bad reply, a refusal or a provider failure the sentence is shown as not checked | A switch, `unchecked_sentence`: `show` is today's rule and the default; `withhold` never lets such a sentence into the stream | tests/unit/answer/test_unchecked_policy.py | The lead's decision. Fix B proposes `withhold` |
| 3.2 Named references | fixed | 19ae108 (C) | A sentence naming a mantra the library does not hold was shown, alone or beside a real reference | It is dropped as `unknown_mantra`, unless the cited commentary itself names that reference | tests/unit/answer/test_named_references.py | A hymn that does not exist is still not caught |
| 3.3 Selector failure | measure | c938d4c (B), 22cb287 (C), 01d295e (D) | A selector reply that was cut off came back as a real choice of the first passages, with no trace in the record | The failure is named in the record. A switch, `selector_failure`: `write` is today's behaviour and the default; `partial` and `decline` are built | tests/unit/search/test_select_failure.py, tests/unit/answer/test_selector_failure.py | The lead's choice of outcome |
| 3.4 Meaning, not only quotation | measure | d4df46e, 4c4b1e9 (D) | check-v0 broke points only by swapping citations. A sentence that cites the right passage and changes its meaning was never tested | An invented bilingual set of 42 points changes one detail at a time. The report gives missed unsupported claims and wrongly dropped faithful claims apart | tests/unit/evals/test_check_meaning.py | The paid run, section 4. q1002, q1026 and q1032 stay with a person |
| 3.5 Stage diagnosis | fixed | 01d295e (D) | Routing, a failed selector, selector doubt and the checks by code were one stage or none | `vedic eval misses` names them apart and takes `--reviews`: a record a person accepted counts as the expected one | tests/unit/evals/test_misses.py | The reviews of q1005, q1021, q1024, q1032 and q1048 are for a person to write |

### Section 4. Lists and retrieval

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 4.1 Lists by Veda | fixed | e1f8c86, b4ad443, 4ca52f6 (B), 77c0a81 (C) | One deity's list gave 2,751 with the Rigveda, the Samaveda or no Veda named | Rigveda 1,730, Samaveda 323. Count, first page, reply text, references and hash follow the Veda | tests/unit/search/test_list_vedas.py and the data test | none |
| 4.2 List scoring | fixed; 36 fixtures with the lead | 9c7c118, 181aa01 (D) | exact-v0 scored deity 60 of 60 and seer 60 of 60 although 36 lists held mantras not expected | A list is wrong for an extra, a duplicate, a wrong-Veda mantra, a wrong count or a wrong first page. Full library: references 1,565 of 1,565, deity 36 of 60, seer 48 of 60, metre 60 of 60 | tests/unit/evals/test_exact_lists.py | #265 |
| 4.3 Named-mantra pool | measure | 869bfcb, bd54733 (C), d3413f3 (D) | The pool took the first 80 passages in storage order: 4 of 12 works for two mantras | A switch, `named_allocation`: `storage` is today's order and the default; `balanced` serves every mantra and work in turn | tests/unit/answer/test_named_pool.py | The paired run, section 4 |
| 4.4 Dense coverage | fixed; the vectors await the lead | 3b048dc (B) | No check existed | `uv run vedic index preflight --scope mini` and `--scope full`, read only. Mini: all 14,759 covered. Full: lexical fallback, 285,914 keys missing | tests/unit/search/test_preflight.py | The embedding run, section 4 |
| 4.5 Quarantined cells | fixed | 515b93c, b8a65ca (A) | Cards and sets of the 776 left-out mantras carried their deity, seer and metre cells and were served by search | They are written without the three cells under a key of their own. Search serves none made with them | tests/unit/knowledge/test_quarantine.py and the data test | One line under D-66, written by Brain with the lead's word |
| 4.6 Word lists (found by session A) | fixed | d8e33d9, b8a65ca (A), 326b0e1 (C) | A word question about a word that is not stored got the list of a Hindi question word | No list then, and the normal path | tests/unit/library/test_list_question_words.py | none |

### Section 5. Safeguards and operations

| Item | State | Commits (owner) | The failing case before | What is true now | Evidence | Still open |
|---|---|---|---|---|---|---|
| 5.1 Content guard | lead | b581ebc (D), 718aeb6 (D) | No interface existed | One interface for a question and for a generated card or set. The guard in use is absent and says so; `/readyz` shows it | tests/unit/guard/test_content_guard.py | #168 |
| 5.2 Spend under many callers | fixed | bbfb050, 021c7f5, 41910da (D) | On a copy of 1687b98 two calls with room for one and a half were both sent | Every paid attempt takes a hold for its worst case in one step with the cap check. Four processes racing for the last room take exactly what fits | tests/unit/llm/test_holds.py | Session D's read of the money path is asked for before any paid run |
| 5.3 Memory and blocking work | fixed | 8846407, 41910da (D), 8755d20 (C) | 3,000 rate-limit windows stayed from 1,000 visitors who had left. A slow audit write or library read stopped every other stream | Empty windows are dropped. The audit row, the report and six library reads run off the event loop | tests/unit/guard/test_limits.py, tests/unit/api/test_ready.py, tests/unit/answer/test_off_the_loop.py | none |
| 5.4 Privacy | fixed; the history with the lead | ab51507 (D, with the shared src/vedic/core/text.py) | A range of five-digit Rigveda serial numbers became `[phone]` | It stays whole. 36 new cases hold that phones which only look like serials are still redacted | tests/unit/test_redact.py | Section 5 below |
| 5.5 Readiness | fixed; the rehearsal is open | 41910da, 718aeb6 (D) | `/healthz` was the only check and says ok with no pipeline and no database | `GET /readyz`: 200 when a question can be answered, 503 when not. It names the pipeline, the database, the arms, a lexical fallback and the mode | tests/unit/api/test_ready.py | The server rehearsal |

### Section 6. Speed of hard questions

| Item | State | Commits (owner) | What is true now | Still open |
|---|---|---|---|---|
| 6.1 Timing of a request | in work (Fix B) | pending | The record will hold the time to the first sentence and to the end, documents and characters by stage, paid calls, retries and cache reads | pending |
| 6.2 Redundant work | fixed | 25f107f (B) | The exact index is built once per scope and identity: 7.17 s the first time, 0.43 s after. One embedding serves every dense arm; the approved-answer match keeps its own | Skipping the approved-answer embedding when the store is empty: not done |
| 6.3 Bounded deep reading | in work (Fix A) | pending | A switch, default unchanged | A paired run |
| 6.4 Request-wide deadline | in work (Fix B) | pending | A switch, off by default | The lead's value |
| 6.5 The report | fixed | 4c4b1e9 (D) | The results report shows deep answers within 20 seconds beside the documented 40, and how the deep path's questions ended | The share to reach, to agree with the society |

## 3. Decisions for the lead

Each is reversible. Today's behaviour stays until the lead says otherwise.

1. **A list in `approved_only`.** Today it is not given, as the runbook says. Session C built it the other way on purpose. One word decides.
2. **A sentence with no support verdict.** `show` (today) or `withhold` (proposed for the release).
3. **Resuming a stopped run: money against strictness** (session D's read). Hash only the packages a question passes through; leave the cap and rate limits out of the settings hash; let a `--limit` run grow into its full run. Fix brain advises yes to all three.
4. **Deity and seer lists (#265).** Session A proposes one row for each stored form. Until then, should an extra mantra fail a list in exact-v0, or only be counted?
5. **A failed selector.** `write` (today), `partial` (proposed) or `decline`.
6. **The named-mantra pool.** `storage` (today) or `balanced`, after a paired run.
7. **The content guard (#168).** The licence and the two packages.
8. **Two database columns later.** `approved_decision` in the audit row needs a migration.
9. **Roman Hindi.** A Hindi reader looks at the headings code now writes.
10. **The history** (section 5 below).

## 3a. What the kept runs already say, at no cost

Fix A read 17 kept runs, read only: all whole, judged, on the mini library, from 29 November to 1 December. 1,300 questions, 1,156 answers with sentences, 6,974 shown sentences. The report with the run names and question IDs is outside Git: `../vedic-local/work/fix/offline-evidence.md`.

- **For decision 2 (unchecked sentences).** 10 of 6,974 shown sentences were not checked (0.14 %). Under `withhold`, 7 answers would turn from answered to partial, 2 partial answers would lose a sentence, and none would turn into a decline. A busier server may see more time-outs than this laptop did.
- **For 3.2 (a mantra the library does not hold).** None of the 6,974 kept sentences would be dropped. No kept sentence holds a numbered reference at all, because the writers do not write references. The rule costs nothing in these runs and guards against the made-up number.
- **For section 6 (speed).**
  - Normal path, 854 answers: 11.2 s at the median, 14.7 s at the 95th percentile, 99.6 % within 20 seconds. The first checked sentence comes at 8.4 s at the median, against the target of 6.
  - Deep path, 302 answers: 24.7 s at the median, 36.8 s at the 95th percentile. 21.5 % end within 20 seconds and 98.7 % within 40.
  - Of the deep answers above 20 seconds, writing holds 49 % of the stage time and checking 26 %. Writing is the longest stage in 230 of 237.
  - How much the deep path reads (151 to 215 passages) barely moves its time: the correlation with the total time is 0.18. So bounded reading saves input tokens and cost, not seconds. The 20 seconds depend on the write call (its output length and thinking) and on the check after it.
  - q1007 was deep in all 13 runs that hold it: 18.7 to 32.1 s, under 20 once.

## 4. Paid runs, prepared and not started

| Run | Command | Estimate | Acceptance |
|---|---|---|---|
| Vectors of the full library | `uv run vedic embed passages --scope full --max-usd 25`, then `uv run vedic index load --collection passages --scope full`, then `uv run vedic index preflight --scope full` | 24.00 at most | The preflight prints DENSE and exits 0: 300,822 points, nothing missing, extra or stale |
| Meaning check | `uv run vedic eval check --meaning --max-usd 0.05` | 0.03 | Both rates at most 0.10, overall and in English, Hindi in Devanagari and Hindi in Roman letters |
| A like-for-like baseline | `uv run vedic eval run --set regression360 --approved store --run-id <name> --max-usd 26` | 25.20 at 0.07 a question | State completed, a manifest with nothing dirty, no wrong reference, no inexact quote, no error. It is the base every later run is compared with |
| Named-mantra pool | Two runs of the named-mantra and compare questions, `--named-allocation storage` and `--named-allocation balanced` | 0.07 a question | Balanced is no worse on quality, with no rise in wrong or unsupported citations |
| A failed selector | The questions whose record holds `select.` in `calls_ended`, `--selector-failure write` against `partial` | 0.07 a question | Fully right is no lower under `partial` |

Each command prints its own estimate first with `--max-usd 0`.

## 5. Library words in the history

The text guard's own index was run over all 951 commits, read only. It found two places.

- `4913598`: three questions of sanskrit100 held five library words in a row. They were reworded on 30 November in `c1c50a7`. Today's file is clean; the three lines stay in the history of `main`.
- `6412d24`: `config/tables.yaml`, line 1076 today, holds one workbook column header, a commentator's name of seven words, which also stands in the library. It is still in today's file, and it is the only line the guard names in the whole tree. It was committed before the guard existed.

The old benchmark's files, which the guard leaves out by rule, hold mantra words on purpose: `legacy/c2` and the three question files drawn from it. Nothing was changed. A rewrite of the history or a transfer of the repository is the lead's decision.
