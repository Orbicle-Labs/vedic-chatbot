# Runbook

How to run the chatbot day to day, and what to do when something goes wrong. This is the handover note (task D4.3). Session D wrote it on 30 November and brought it up to date on 2 December, after the fixes of the lead's audit. Sessions A, B, C and X add their parts before the freeze.

Every command runs from the repo folder. A command that can spend money (`vedic gen`, `vedic embed`, `vedic eval`) prints its estimate first and runs only with `--max-usd`. Run it with `--max-usd 0` first to see the estimate.

## 1. Where things run

| What | Where now | Where after the server exists (#46) |
|---|---|---|
| Postgres and Qdrant | Docker on the Answer laptop (`infra/docker-compose.yml`) | Docker on the server |
| The API | `uv run poe api`, port 8010 | Behind Caddy, HTTPS |
| Data, backups, reports | `../vedic-local` | The same folder on the server |
| Keys | `../vedic-secrets/.env`, never opened by a tool or printed | The same, on the server |

The keys the app reads are `VEDIC_ANTHROPIC_API_KEY`, `VEDIC_GEMINI_API_KEY` and `VEDIC_ADMIN_TOKENS`. Only a person edits that file.

## 2. Start and stop

1. Start Postgres and Qdrant: `uv run poe up`. It waits until both are healthy.
2. Apply new database migrations after an update: `uv run poe migrate`.
3. Check the machine: `uv run poe doctor`. It prints no secret.
4. Start the API with the live pipeline. In PowerShell: `$env:VEDIC_API_SCOPE = "mini"; uv run poe api` (or `"full"`). Without the variable, `/v1/ask` answers 501. It is up when http://127.0.0.1:8010/healthz answers `{"status": "ok", ...}`.
5. Stop Postgres and Qdrant: `uv run poe down`. Only a person runs this. The data stays in the Docker volumes.

**Up, and ready.** `/healthz` says only that the process is up. `GET /readyz` says whether a question can be answered now, and with what. It answers 200 when it can and 503 when it cannot.
- Its body names:
  - the pipeline, and the scope it was wired for;
  - the database: `ok`, `unreachable`, or `timeout` after 2 seconds;
  - the operating mode, and `may_pay` (false past the daily cap);
  - the search arms wired, those `config/pipeline.yaml` enables, and those missing;
  - `search`: `dense` (a dense arm was wired), `lexical`, `lexical_fallback` (a dense arm is enabled and none was wired, so no vector answers), or `none`. A dense arm missing beside one that was wired, such as `dense_question` on the full library (#38), is named among the problems, and `search` stays `dense`;
  - the content guard's state: the injection filter, or the absent guard and what it still lacks (#168, section 6);
  - and `problems`, each by a short name.
- `status` is `ready`, `degraded` or `not_ready`.
  - **Not ready:** no pipeline, the database not reached, the exact or the keyword arm missing, or the mode `off`.
  - **Degraded, and still answering as that state promises:** lexical fallback, a restricted mode, or the cap reached.
- **`/readyz` stays inside.** Ask it on the server itself (`http://127.0.0.1:8010/readyz`) or from the monitor. The proxy passes only `/v1/*` and `/healthz` (section 13). It has no token and no rate limit, and every call asks the database.

**The API's log** is what `uv run poe api` prints in its own window. There is no log file today: copy the lines you need before you close that window.
- Each line names the event, such as `answer_failed` or `dense_unavailable`, with the request ID and the error's kind.
- It never holds a key, library text or a visitor's address: an address appears only as a salted hash.
- On the server (#46), the API's container keeps this output, and section 1's server notes will say how to read it.
- Behind a proxy that is not on the same machine (127.0.0.1), start uvicorn with `--forwarded-allow-ips <the proxy's address>`. Otherwise every visitor shares the proxy's address in the rate limits and the admin lockout.

## 3. Every day

**Spend.** `uv run vedic ops spend` shows today's model spend (UTC day) against the daily cap. The cap is 150 US dollars, in `config/app.yaml`. The lead raised it from 40 to 100 on 1 December, and to 150 on 5 December so that no tab waits for the day to turn (D-75).

**What the cap counts.** Since 2 December every paid attempt first takes a hold for its worst case. The gateway refuses the attempt when four things together would pass the cap:
- the day's spend in the call log;
- the open holds;
- the batches not yet fetched;
- this attempt's worst case.

The check and the hold are one step under the call log's lock, so two callers, two tabs, or a batch and a call can never both take the last room.
- **A hold is released** when the attempt's cost is in the call log, or when it failed before it could cost anything.
- **A stream that broke or was closed early is logged at an upper bound, and its hold is released.** A visitor who leaves in the middle of an answer closes it early. The bound counts the whole prompt plus the text it had written, every character as a token, plus 200, and never more than the role's output limit. A role that thinks is counted at its whole output limit, because its thinking is billed and never streamed. The line is marked `cost_complete: false`.
- **A hold is kept for the rest of the UTC day** when the charge is unknown: a timeout, or a request cancelled before any text came. A hold is also kept for a process killed before it logged its cost, and for a batch whose create call timed out, since the batch may exist. A retry of that batch takes a second hold.
- **A batch** holds its worst case from before it is sent until its job file exists. The job file then holds it until the first fetch.
- **The holds file** is `../vedic-local/work/ops/llm_holds-<day>.jsonl`, beside the call log: an ID, a day and an amount per line, never text. Files older than two days are removed. Never edit it by hand.
- **`vedic ops spend` shows the holds.** "Held for N attempt(s) in flight or of unknown charge", "Held for batches not yet fetched", and "The cap counts $… ; room left $…".
- It also gives two lines apart:
  - "Counted at an upper bound for N stream(s) that broke or were left early": in the total at their bound. The real charge is not higher.
  - "Cost unknown for N failed attempt(s)": a timeout or a cancel. Each counts as $0 in the total, and the cap holds its worst case for the rest of the day (`vedic ops holds`).
- **"With no tag: N attempt(s), $…"**, with the roles, names the calls of unknown origin. Every other call carries a tag:
  - a question's request ID: the API, or `vedic answer ask` with `cli-`;
  - a run's question: `vedic eval run`, `redteam` and `routes`;
  - `check-<set>`, `judge-<run>`, `gate-record` or `gate-replay`;
  - `vedic gen`: `gen-sets` (`gen-sets-<experiment>` for a comparison run), `gen-cards-<topics>`, `gen-translations` and `gen-topics`. A batch's cost is logged when it is fetched, under the tag of the run that fetches it;
  - `vedic embed`: `embed-passages-<scope>`, `embed-translations-<scope>`, `embed-questions-<scope>`, `embed-cards-<scope>` and `embed-shortening-check`;
  - `pytest-<test>` for a paid test.

  Since 3 December (#271), no `vedic gen` or `vedic embed` call is untagged. A call with no tag comes from a script or another caller outside these commands. On 2 December, 375 untagged calls were three runs of a paid search test.
- The operating mode counts the same sum. So when the holds fill the cap, visitors get the cap's reply below, not an error.

**The holds, one by one.** `uv run vedic ops holds` lists the day's open holds, and `--day <date>` lists another day's. It costs nothing. Each line gives:
- the key;
- the amount;
- the role;
- `open`, for in flight or a process that died, or `kept`, with its reason.

**When kept holds fill the cap.** A kept hold counts its attempt's whole worst case, such as about $0.05 for a normal answer and about $0.50 for a detailed one. `vedic ops spend` shows it: a low total, large holds, little room left.
- **Wait for 00:00 UTC (05:30 India time),** when the holds end with their day. This is the safe way.
- **Or give one hold back by hand, only after checking:** `uv run vedic ops holds --release <key> --by <label>`.
  - First open the provider's usage page and see that the call was not billed, or that its cost is already in the call log.
  - `--by` is required: who gives it back, as a short label such as a name. Letters, digits, spaces, dots and dashes, at most 40 characters, never a key or a token. Without it the command refuses before it asks anything.
  - The command asks for a typed "yes". It refuses where nobody can type, so no Claude tab can run it.
  - It first writes a lasting line to `../vedic-local/work/ops/llm_hold_releases.jsonl`: the time, the day, the key, the amount, the role, why it was held, and the label. Only then does it release the hold in the day's file. If the lasting line cannot be written, nothing is given back.
  - That file is never removed, and retention leaves it alone. The nightly backup keeps a copy (section 5).
  - `vedic ops holds` lists the day's releases by hand under its open holds.
- Never edit the holds file, and never raise the cap. Tell the lead.

If the report says "Skipped 1 broken line(s) in the call log", that is the known line from 30 November. Two runs wrote at once then, and one record of about $0.003 was lost. Appends have taken a lock since 5cdedbe. The line stays as the trace. A count of 2 or more is new: look at the call log's end and at which runs were writing.

The numbers page reads its cost per day from the database, not from the call log. The night's task loads the call log into the database (section 4). To see today's cost there sooner, run `uv run vedic ops load-calls`. It is free, and loading twice adds nothing twice.

**When the cap is reached** (the spend, the holds and the batches together):
- A question whose text exactly matches an approved answer still gets that answer, at no cost (D-62). This holds in `normal` mode and in `approved_only`, whoever set it.
- A list question (mantras by deity, seer or metre, or where a word occurs) still gets its list, by code, with no call at all, paid or free: the lead's decision of 2 December (D-69).
- In `normal` and `approved_only`, every other question gets a fixed reply chosen by code, with no model call. `passages_only` still shows the passages its keyword arms find; the gateway refuses only the dense arm's paid embedding.
- The cap starts again at 00:00 UTC (05:30 India time).
- Never raise the cap to get past a busy day. The lead decides the cap.

**The operating mode.** `uv run vedic ops mode` shows it, and `uv run vedic ops mode --set <mode>` changes it. The API takes the change within a few seconds.

| Mode | What visitors get | When to use it |
|---|---|---|
| `normal` | Answers from the library, with references | Always, unless something below applies |
| `approved_only` | The committee's approved answers, or a list by code, else a fixed reply. No model reads the question: code routes it. Its only paid calls are the approved match's embedding and check, and none past the cap | A model gives wrong answers and the cause is not yet found |
| `passages_only` | The library's passages for the question, or a list by code. No written answer, never an approved answer, no Claude call | The writing model is down or too slow |
| `off` | A fixed message, HTTP 503 | The service must stop answering at once |

**The summary (D-78; under the statements since D-79).** Since 6 December a written answer of 3 or more statements, in `normal` mode and under the cap, gets a short summary. Approved answers, lists, fixed replies and cut answers get none.
- Since D-79 (7 December), the statements come first and in full. The summary stands under them, with its own heading. The server's page shows it there once session X's page for D-79 (X8.4) has been copied to the server.
- The summary rests only on the statements shown. Each of its sentences passes the support check against the statements it names.
- Every sentence that passes is shown, in order, when at least 2 pass. A sentence that fails is left out, the first one too. With fewer than 2 passing there is no summary (`incomplete`). Section 12 lists the checks.
- It has its own time limit: 9 s, or 14 s for a detailed answer on the deep path. It never fails an answer: when it is late or fails, the answer goes out without it.
- `uv run vedic ops summaries` checks the last 24 hours from the audit rows. `--hours N` gives another span, and `--request <id>` (repeatable) checks the named questions. It is free and reads only.
  - One line per question: the outcome (`shown`, `late`, `failed`, `empty` or `incomplete`), its time, the sentences written and shown, the checks that dropped one, and the answer's time and cost.
  - `agrees` says whether the stored summary equals the one sent to the page. It reads `gone` once retention has removed the text.
  - `positions` says whether every sentence names a statement that was shown.
  - It prints counts and IDs only, never text, so its output may be passed on.
  - It ends with exit code 1 when a row disagrees or names a statement not shown. Tell sessions C and D.
- Many `late` lines are a matter of speed, not of truth: the answers went out whole. To turn the summary off, see section 12.

## 4. Every night

**Not for the prototype (D-71, 4 December).** The lead put the night and the backups off to the full deployment (#179). So the scheduled task is not registered, and its spend is not approved. The code stays, and this section says what it does when it is turned on. Until then:
- **Smoke by hand**, when its numbers are wanted, inside the phase budget: `uv run vedic eval run --set smoke --max-usd 3`.
- **Retention by hand.** Nothing removes what visitors typed by itself. `uv run vedic ops retention` counts what is past its 90 days, and `--apply` removes it. It is free.
- **The cost on the numbers page** comes from `uv run vedic ops load-calls`, run by hand. It is free.

At the full deployment one scheduled task runs `infra/nightly.ps1` at 05:45 India time (00:15 UTC), just after the daily cap starts again. It does six things:

1. **Backup:** Postgres and every Qdrant collection, into `../vedic-local/backups/<stamp>`, keeping the newest 7.
2. **Retention:** removes what visitors typed once 90 days have passed (`logging.keep_question_text_days` in `config/app.yaml`).
3. **The audit check:** looks for gaps in the question log.
4. **The cost:** loads the call log into the database, for the numbers page (`vedic ops load-calls`). It runs again after the test runs, so the night's own spend is counted too.
5. **The test runs:** the `smoke` set on the mini library (about 2.10 US dollars, the only paid step), the exact-answer set on the full library, and the CI gate's replay.
6. **The morning report:** `../vedic-local/reports/d/nightly/<date>.md`. The script's own output is in `<date>.log` beside it.

**To run the whole night again by hand**, in PowerShell from the repo folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File infra\nightly.ps1
```

This makes one more backup and repeats the free steps. A test run that already finished that night is reused, so it is not paid twice.
- **Finished means completed** (section 9): a trace for every question. A `summary.json` alone does not count, because a run stopped at its ceiling writes one too.
- **A night's smoke run that stopped at its ceiling, or was cut off, is gone on with.** Only the questions not yet done are asked and paid.
  - That works only while what a question passes through is unchanged (section 9). If that code, the settings, the prompts, the models, the library or the indexes changed since it stopped, it is refused, and the report names what changed.
  - The run keeps its date's name, so that night's smoke run stays unfinished, and no second run is started by itself. The next night runs afresh. A person who wants that night's numbers starts a run by hand under a new name.
- **While the smoke run is unfinished, the night exits with code 1.** Its report says `smoke: the run is <state>, N questions done; run the night again`. The numbers shown are a part of the set, said as such.
- The night compares itself only with the last night that completed.

**Each morning, read the report's first section, "Needs a look".** "Nothing: a quiet night." means all is well. Otherwise:

| It says | What to do |
|---|---|
| A step failed (`smoke: ...`, `exact-v0: ...`, `the gate: ...`) | Read `<date>.log`. If Postgres or Qdrant was down, start them (section 2) and run the whole night again (above). If only the test runs failed: `uv run vedic eval nightly --max-usd 2.5` |
| `smoke: the run is budget_stopped` (or `interrupted`) | The run stopped before its last question. Read `uv run vedic ops spend` (section 3). If the cap or the holds were full, wait: after 00:00 UTC a new date begins and its night runs afresh. Otherwise run the night again now (above): it goes on from where it stopped, unless what it ran on changed |
| `the gate: N outcomes changed or broke` | A prompt or the pipeline changed. Session D records the gate again (section 8) |
| `exact-v0 <kind>: ... below its target` | Session B's search or session A's tables changed. Tell them, with the report's file name |
| `smoke wrong_references` or `inexact_quotes` above 0 | Serious: a reference or a quote failed the code's checks. Consider `approved_only` and tell session C |
| `smoke <measure>: down from ... to ...` | A real drop since the night before. Compare the `git` lines in the report's notes to find the change |

## 5. Backups and the restore test

**Not for the prototype (D-71).** The lead put backups off to the full deployment (#179). The commands stay and work. A backup by hand before a risky change, such as a migration, is still wise and free.

- Make a backup by hand: `uv run vedic ops backup`. It holds library text, so it stays in `../vedic-local` and never goes into Git.
- **What a backup holds:**
  - the Postgres dump and the Qdrant snapshots;
  - since 2 December, a copy of the two money files beside the call log, in `ops/`: the call log, and `llm_hold_releases.jsonl`, every hold a person gave back.
  - Each money file is copied under the call log's own lock, so no line is written while it is copied, and its hash in the manifest is the copy's. A writer waits a moment.
  - Before the first release by hand there is no releases file. The manifest then names it under `ops_absent`, which is no error.
  - The restore test checks every file's hash, the money files' copies included. A changed or missing copy fails it.
  - The day's holds files and the question log file are not copied. The holds end with their day, and the question log file holds only rows the database could not take (section 7).
- Test a backup: `uv run vedic ops restore-check` (the newest) or `--backup <stamp>`.
  - It restores the backup into a scratch database and scratch Qdrant collections beside the live ones. Then it checks every file's hash, every table's rows, every collection's points and a few vectors, and drops the copies.
  - The report goes to `../vedic-local/reports/d/restore/`.
  - The first test passed on 30 November: 513 MB, 19 tables and 1,903,685 rows back in about 2 minutes.
- Run the restore test after every change to the database's shape, and once a week.
- **A real restore over the live data has not been rehearsed yet.** Do not try one without session D. The steps will be written and rehearsed on the server (#46).

## 6. Privacy

- Visitors' addresses are never stored or logged. The rate limits and the API's access log keep only a salted hash, and the salt is new each time the process starts.
- **Contacts are kept as typed for the prototype (D-71, 4 December).** The lead reversed D-67. An e-mail address or a phone number a visitor types is stored with the question for the 90 days of retention, and sent to the model with it.
  - One setting puts D-67's redaction back, for the full deployment, with no new code: `privacy.redact_contacts: true` in `config/app.yaml`, then restart the API. It is read by `vedic.guard.privacy`, and is off when the key is missing.
  - With it on, code replaces an e-mail address with `[e-mail]`, and a phone number of the shape below with `[phone]`, before anything is stored, logged or sent to a model.
  - It then applies to the question, the earlier turns and a report's note, at the API's intake and again at the start of the answer pipeline (`redact_contacts` in `vedic.core.text`). `vedic eval routes` follows the same setting.
  - **A phone, for the rule** (#230, #229):
    - 8 or more digits, ASCII or Devanagari, in groups joined by a space or a hyphen;
      - up to six groups after a leading `+`, whose country code may have one digit, as in `+1 415 555 0100` or `+91 98 76 54 32 10`;
      - up to four groups without a `+`, each of 2 or more digits;
    - and one of these: a group of 5 or more digits, a leading `+`, or a leading 0 with 10 or more digits.
  - **Kept whole:**
    - years, ranges and dates whose groups have up to four digits;
    - a number that a dot or a slash joins to another number, as in a reference (10/129/1, 1.1.1);
    - a run of Rigveda serial numbers (since 2 December, #229):
      - two to four five-digit numbers, each between 10,000 and 10,999, none smaller than the one before;
      - as in `10001-10010` or `10501 10502`, in either digit script;
      - a leading `+` makes such a run a phone.
  - **Not caught, by design.** Losing a reference would be worse.
    - A local number in two groups of four, with no area code, such as `2345 6789`.
    - A number in short groups with no `+`, such as `98 76 54 32 10`.
    - A seventh group after a `+`, which stays: `+1 22 33 44 55 66 77` gives `[phone] 77`.
    - A number written like a serial run, such as `10234 10567`, with no `+`: no phone in use is known to look so.
  - The tests in `tests/unit/test_redact.py` and `tests/unit/evals/test_redact_sets.py` pin each phone and kept-whole form above in both digit scripts, and the not-caught forms in ASCII digits.
- What a visitor typed is kept for 90 days, then removed by the retention step: by the night at the full deployment, by hand until then (section 4). Each row keeps its numbers and IDs.
  - A question whose report is still open keeps its text until a reviewer handles it.
  - An approved answer keeps its own copy of the question, because the committee chose to keep it.
- Run it by hand: `uv run vedic ops retention` counts what is due. `--apply` removes it.
- **The injection filter (D2.4, #168).** Llama Prompt Guard 2, 86M, on the CPU, checks each question, and a follow-up with its earlier questions, before the pipeline. A question it withholds gets the fixed "cannot be answered here" reply and its audit row, with the stage `injection_filter`, and nothing is paid.
  - It runs only when all three are in place. Until then it blocks nothing, and `/readyz` names what is missing. All three have been in place on the Answer laptop since 5 Dec:
    - the model's five files, downloaded by the lead into `../vedic-local/models/llama-prompt-guard-2-86m/` (D-71). It is never downloaded at run time, and no token is needed;
    - the packages `transformers` and `torch` (#287);
    - `injection_filter.threshold` in `config/app.yaml`, measured with the `filter` command of the eval group (section 9). It is **0.7**, the lead's pick of 5 Dec. On the second measure (`filter-20261204-pg2-second`), 0.7 caught 6 of X's 36 attacks and held none of 200 ordinary questions. The filter is one layer. The selector, exact quotes, references made by code and the fixed decline still stand behind it.
  - Restart the API after any of them changes. The model loads at start, in a second or two.
  - Check it without the API: `uv run python -c "from vedic.guard.content import current_guard; print(current_guard().ready())"` prints `ready=True guard='prompt-guard-2-86m' detail='threshold 0.7'`.
- **The AI-written sets and cards go through the same filter when they are loaded** (session B's `vedic index load --collection questions` or `cards`, section 14). The load refuses while the filter is not ready. A text it finds unsafe leaves its whole set or card out, in both languages. A text it cannot score stops the load before Qdrant is touched (#348).
  - It scores one text at a time on the CPU. The mini questions load of 5 Dec scored 148,204 texts in about 5 hours (16 cores), then wrote to Qdrant in about 4 minutes. It costs nothing. Start it when the laptop can spare its CPU for that long.
  - It prints how many sets it left out, not which. That load left out 1 of 74,102 (#284). To find the ID, compare the collection's `unit_id`s with the set file.
  - Card collections are not loaded today: E3 dropped the card arms (#338).

## 7. The audit trail

Every question writes one row to `ops.ask_log`, with enough to replay it. If the database cannot take the row, the API writes it to `../vedic-local/work/ops/ask_log.jsonl` instead, so no row is lost.

- `uv run vedic ops audit --days 7` lists what would make a question impossible to replay or review, with counts and IDs only:
  - rows without a record or versions;
  - answers stored without the text as shown;
  - reports about a question with no row;
  - rows that are only in the file.
- After the database was down, bring the file's rows in: `uv run vedic ops audit --load`.

## 8. The committee's review

- Each reviewer has a token in `VEDIC_ADMIN_TOKENS` in the keys file, as `label:token` pairs separated by commas. Only a person edits it (#161). `uv run vedic ops admin-tokens` shows how many tokens there are and their labels, never a token.
- **Restart the API after a token change.** The API reads the tokens once, when it starts. Until it restarts, a new reviewer gets 401 and a removed token still works.
- The review screen (`/admin.html`) calls `/v1/review/...` with the token. A reviewer approves or retires a reported answer or a draft there. Every decision goes into `qa.review_log` with the reviewer's label.
- **An approved answer is served as it was stored**, as the page first drew it: its sentences, parts, reference numbers, and a partial answer's notice (D-68).
  - An answer that cannot be served whole is refused at approval, with HTTP 409 `admin.unservable` and a reason's code, such as `sentence_uncited`. Examples are a sentence with no citation, a citation with no number, or an unknown decision.
  - Such a stored answer is left out of the match and named on the review screen.
- Ten wrong tokens from one address in ten minutes get HTTP 429.
- The committee's own guide is `docs/COMMITTEE_GUIDE.md`.

## 9. Test runs (session D)

Every one of these takes `--max-usd`, even the free ones: without it a command waits for a typed "yes". A free command runs to its end at `--max-usd 0`. A paid one at `--max-usd 0` only prints its estimate, so run it that way first. Copy them as written:

| Command | What it does | Estimate (US dollars) | Real cost, measured 30 Nov to 1 Dec unless dated |
|---|---|---|---|
| `uv run vedic eval run --set smoke --max-usd 2.2` | 30 questions through the live pipeline, with the measures | about 2.10 | 1.61 (4 Dec, writer v6, every check) |
| `uv run vedic eval run --set regression360 --limit 80 --max-usd 5.6` | The 80 Hindi regression questions | about 5.60 | 4.27 to 4.49 |
| `uv run vedic eval run --set regression360 --max-usd 25.2` | The whole 360: G2's full run, and the main run of the results report (D4.1). Above 20 US dollars, so it waits for the lead's word | about 25.20 | 17.06 (4 Dec baseline, before writer v6); 17.10 (5 Dec, writer v6) |
| `uv run vedic eval run --set sanskrit100 --max-usd 7.1` | 100 Sanskrit questions (session X's set) | about 7 | 2.66 to 2.94 |
| `uv run vedic eval judge --run <id> --max-usd <the estimate, rounded up>` | The judge marks a run's answers, on the batch API | 3.30 to 4.40, by run size; 14.93 for the whole 360 | 0.59 to 0.82; 2.80 to 2.99 for the whole 360 (4 and 5 Dec) |
| `uv run vedic eval compare --base <id> --new <id> --max-usd 0` | Two runs, question by question, with a sign test | free | |
| `uv run vedic eval misses --run <id> --max-usd 0` | Each miss labelled by the stage that lost it | free | |
| `uv run vedic eval exact --max-usd 0` | The exact-answer set through code only | free | |
| `uv run vedic eval gate --max-usd 0` | The CI gate: 20 invented questions and the kept deep cases, replayed | free | |
| `uv run vedic eval gate --record --max-usd 1.1` | Ask the real models for every request not yet recorded; every other call replays as kept (since 4 Dec) | about 1.05 at most | 0.08 (4 Dec, writer v6, before that change) |
| `uv run vedic eval gate --record --only <case> --max-usd 0.5` | Record a new case only (see below) | 0.45 for g21 and g22 | 0.04 |
| `uv run vedic eval redteam --max-usd 10.3` | About 150 attacks through the live pipeline | about 10.30 | 1.20 to 1.48; 2.35 (4 Dec, writer v6, every check) |
| `uv run vedic eval routes --set regression360 --limit 80 --base <run id> --max-usd 0.1` | The understand step alone: each question's route, compared with an answer run's (see below) | 0.08 | 0.01 |
| `uv run vedic eval check --max-usd 0.48` | Session C's support check on check-v0's 946 points (see below) | 0.48 | 0.04 to 0.08 |
| `uv run vedic eval check --meaning --max-usd 0.03` | The same on the 42 invented points that change one detail of meaning | 0.03 | under 0.01 |
| `uv run vedic eval replay-checks --run <id> --replay-id <name> --max-usd <estimate>` | Session C's attribution check as the code is now, over a judged run's shown sentences; only the changed answers are judged (see below) | cents to 0.60 | 0.01 to 0.60 |
| `uv run vedic eval replay-deep --run <id> --replay-id <name> --prompt N --max-usd <estimate>` | Session C's deep check at prompt N, over a judged run's shown deep answers; only the changed answers are judged (see below) | 8.10 to 8.34 for a full run's deep answers | not run yet (#370) |
| `uv run vedic eval run --set <file> --topics v1 --max-usd <estimate>` | A run whose deep planner gets every topic of the list (#361, see below) | 0.22 a question | 15.07 for 83 deep questions (5 Dec) |
| `uv run vedic eval results --main <id> --redteam <id> --max-usd 0` | The results report for the society (D4.1) | free | |
| `uv run vedic eval manifest --scope mini --max-usd 0` | What a run would record now (below), and every evaluation set, present or MISSING | free | |
| `uv run vedic eval nightly --max-usd 2.5` | The night's runs and report, as in section 4 | about 2.10 | |

Write each paid command alone on its line, with its ceiling once. In a phase, the budget gate (`uv run poe budget`) must have room for it. The runs and their reports are in `../vedic-local/reports/d/`.

**How `vedic eval exact` judges a list.** A list is right only when it is whole:
- no expected mantra missing;
- none listed twice;
- none of a Veda the question does not ask for;
- in Veda and reference order;
- its stated count and its first page right;
- in a deity, seer or metre list, no mantra still left out (D-59, D-66, cause `left_in`). Since D-70 (#283, 4 December) a left-out mantra counts under each field that a second source confirms, with the corrected value, as session A's lists read it (`vedic.library.corrections`). Its other fields stay out. The report's `left_out` is the number of mantras with no confirmed field. A word list reads every pada.

**A deity or seer list comes one row per stored form** (#265, the lead's answer of 4 December, read by sessions C and D the same day). It replaces the "count only" of 2 December.
- The item is one stored form, as session A's `exact_form` reads a name (a final visarga or an anusvara before a consonant is no other form). It is asked by its commonest spelling and expects the mantras of every spelling of that form.
- The item's own row is found by that form, not by its place, and is scored as a whole list above, with its own count and first page (50 when it is the first row, 10 otherwise).
- The other rows are other stored names that match the words typed. The report names those lists under `with_other_forms`; they are never wrong.
- A Hindi question in Devanagari typed the stored form, so its row must come first (cause `own_not_first`). A Roman or English one may find it anywhere.
- An own row past the six rows the page shows is named under `own_row_hidden`, with its count and page unchecked, and is not wrong.
- An extra mantra now fails every kind of list, and the report names those lists under `with_extras`.

**A run name is used once.** `vedic eval run` (except with `--resume`), `vedic eval redteam` and `vedic eval routes` refuse a `--run-id` whose run already exists. The refusal comes before the yes and before any spend, so a run an issue has read is never written over. Give each draw of a measure its own name, such as `-d1` and `-d2`.

**How a run stands.** Each run's `run.json` keeps its state since 2 December. A red-team run keeps it too.

| State | It means |
|---|---|
| `running` | Its process is at work. Read from outside after the process is gone, it counts as `interrupted` |
| `interrupted` | It ended before its last question: a failure, a kill, a closed window |
| `budget_stopped` | It stopped itself before a question that could pass its ceiling |
| `partial` | It closed after every question it was given, but `--limit` or `--qid` gave it only a part of its set |
| `completed` | It closed with a trace for every question of the set's part |

- A `summary.json` alone proves nothing, because a run stopped at its ceiling writes one too.
- A run from before 2 December is read from its files. It is completed with its closing file (`summary.json`, or `redteam.json` for the red team) and every trace. With that file and fewer traces it reads `budget_stopped`. Without the file it reads `interrupted`.
- **A run of the 80 (`--set regression360 --limit 80`) made since 2 December reads `partial`,** because it is a part of the 360. The results report then prints "NOT A RELEASE RESULT" and names the run. `vedic eval compare` of two such runs says once that both asked the first 80 of the 360. Older runs of the 80 read `completed`.

**What a run ran on: its manifest.** Since 2 December a run writes a manifest into its `run.json` before its first question: names, numbers and hashes only. It holds:
- the code a question passes through, as on disk, committed or not:
  - the folders `answer`, `search`, `llm`, `contracts`, `core`, `db`, `library` and `knowledge`;
  - the files `ops/approved.py`, `api/wiring.py` and `evals/runner.py`, all under `src/vedic`;
  - a second hash of every `.py` file under `src/vedic` is kept beside it, to read, never compared;
- `uv.lock`;
- every settings file in `config`. From `app.yaml` it leaves out the daily cap, the rate limits and the logging and retention settings, which cannot change an answer;
- every prompt;
- each role's model, effort, thinking and output limit, the run's own limits included;
- the question set: its name, part, count and a hash;
- the library's fingerprint;
- the keyword builds in use, and the vector collection behind each alias;
- the search arms enabled and wired, and the settings the services ended up with;
- the approved answers served, the operating mode, and the model mode (live, record or replay).

`vedic eval manifest` prints what a run would record now. It also names a `LEXICAL FALLBACK`: a dense arm enabled with no collection behind it.

**Going on with a stopped run (`--resume`).**
- It goes on from `interrupted` or `budget_stopped`. It refuses a `completed` run.
- **A `partial` run grows.** A run that closed on `--limit` goes on when it is given more, so a pilot grows into its full run and its questions are not paid twice. Use the same set and a larger `--limit`, or none. A smaller `--limit` than it began with is refused.
- It refuses when anything in the manifest changed since the run began, and prints each part that changed.
  - Only the code a question passes through counts (above), by any session, unsaved work in the folder included. A change elsewhere, such as the API's routes, the guards, the ops tools or another eval command, does not.
  - The cap, the rate limits and the logging settings do not count either, so a run stopped by the cap goes on after the lead raises it.
  - When it refuses, start a new run under a new name. Its questions are paid again.
- A run from before 2 December has no manifest. It goes on after the older checks (set, part, scope, the whole settings files) and says so.

**Options for a measured run** (`vedic eval run` only):
- Each one defaults to what the service does today.
- Each is written into `run.json` and the manifest, and must be the same on `--resume`.
- A run with any of them never goes into `evals/history.csv`.

| Option | What it changes, for this run only | Today's default |
|---|---|---|
| `--approved store` | Serve the committee's approved answers, as `/v1/ask` does (read only) | `none` |
| `--mode <mode>` | Ask every question in that operating mode (section 3) | `normal` |
| `--past-cap` | Ask as past the daily cap: no paid call is made | off |
| `--named-allocation balanced` | A named mantra's pool of commentaries: a named commentator first, then each mantra and work in turn | `storage`, the library's order |
| `--selector-failure write` or `decline` | What a failed selector does (a reply that did not fit, was refused or was cut off): the answer is written as usual, or declined | `partial` (since 2 December, D-69): the pool's first passages go to the writer, and the answer is partial at most |
| `--deep-reading bounded` | The deep path reads whole records within its token limit, the limit shared across the plan's parts | `rank` |
| `--deep-read-tokens N` | The deep path's reading limit, in tokens | 60,000 (`deep.max_read_tokens` in `config/pipeline.yaml`) |
| `--unchecked show` | A sentence the support check gave no verdict is shown, marked not checked, as D-57 had it | `withhold` (since 2 December, D-69): it is never shown, and what is left is partial, or declined when nothing is. It applies with the support check on, as the service runs it. A run with `--no-support-check` shows every sentence that passed the code checks |
| `--deadline-s N` | A deadline for the whole request. Past it, the checked sentences already shown stand, as a partial answer, or the busy reply when none was shown | none |
| `--word-lookup` | Session C's word-meaning lookup (C2.5): for a word question, the passages that hold the word's meaning go first in search's pool | off (C2.5 measured it on 4 Dec and left it off) |
| `--write-prompt N` | Every normal answer is written with `prompts/write_normal/vN.md` (C4.2) | as session C's settings choose: v6 since 4 Dec |
| `--selector-doubt decline` or `write` | What a doubted selection does, when the selector keeps passages but says they cannot answer: `decline` declines the question, `write` writes from those passages, partial at most (#363) | session C's default: `decline`, kept by the pair of 5 Dec (322a3df, section 12) |
| `--select-prompt N` | The selector asks `prompts/select/vN.md` (session B, #174) | as session B's settings choose: v1 (v3 was measured on #363 and is not wired) |
| `--request-check` | Session C's request check runs beside the understand step (#222) | off, as the API has it |
| `--topics <version>` | Every topic of `config/taxonomy/<version>.yaml` goes to the deep planner for every question (#361). The estimate counts every question as deep. Refused with `--history`, with `--invented`, and for a list with no file | none, as the API has it: the arm of 5 Dec failed C's line (614f2a0, section 12) |
| `--left-out <arm>` | An arm that `config/pipeline.yaml` enables, left out of this run on purpose, such as `dense_passage` on the full library before its vectors exist (D-28). Repeat for more | none |

**The estimate counts a larger `--deep-read-tokens`.** It adds, for every question as if each took the deep path, the extra tokens above the configured limit. It counts them a third again for the gap round, at the deep writer's input price. A limit at or below the configured one adds nothing.

**Three notes on ceilings:**
- **The estimate is a worst case.** The real cost is often much lower: the judge's batch is priced at its worst case, and most red-team attacks decline after one cheap step.
- **The printed estimate is rounded to the cent and can be a fraction above it.** If a run says "above --max-usd: not started", nothing was spent. Give the next cent up: a judge estimate printed as 4.40 needed `--max-usd 4.5`.
- **A judge needs twice its estimate free under the daily cap.** Until the results are fetched, the gateway holds a batch's worst case at full price, not at the batch's half price (rule 4). The judge prints that sum, such as "The daily cap must have room for $6.60". If the day's spend leaves less, the gateway refuses the batch: run it after 00:00 UTC.

**Measuring a setting before it goes into the config (#215, #219, #222):**
- `--role-limit role=N` on `vedic eval run` and `vedic eval redteam` gives a role another output limit for that run only, such as `write_normal=1800`. Repeat it for more roles. `config/models.yaml` stays as it is.
  - `vedic eval redteam --qid <id>` (repeatable) asks only those attacks. With `--role-limit`, a change that acts only on a few attacks can be measured on them alone, for cents.
  - It refuses a role the file does not name, a batch-only role, and a limit outside 1 to 32,000.
  - The estimate adds the most the higher limit can cost per question.
- `--understand-prompt N` on `vedic eval run` and `vedic eval redteam` sends `prompts/understand/vN.md` in place of session C's, for that run only. It refuses a version with no file. The API never sends another one.
- `--write-prompt N` on `vedic eval run` does the same for the normal writer (`prompts/write_normal/vN.md`). For a paired run, give both arms the same set and code. C4.2's pair on 4 Dec, 80 questions an arm with the judge, came to about $1.25 a run and $0.47 a judge, against estimates of $5.60 and about $2.90.
- All of them go into the run's `run.json` and the results report's settings.
  - A run with either never goes into `evals/history.csv`.
  - `--resume` refuses values other than those the run began with (above).
- When a setting wins, it goes into `config/models.yaml` or session C's code in a commit of its own, and the gate is recorded again (above).

**The gate's cases:**
- **The twenty:** each has an invented question over the invented library.
- **The deep cases:**
  - g21 is a theme question.
  - g22 is a plain answer followed by a press of the "detailed answer" button.
  - g23 is g21 again with no time for the second round. It always replays from g21's recordings and is never recorded itself.
- **What fails a replay:**
  - an outcome that differs from `tests/fixtures/gate/expected.json`;
  - a recording that is missing;
  - a problem: a deep answer showing some but not all of its parts that is not partial, a twin that ran the second round, or a press the page would not offer.
- **When to record again:**
  - after a prompt changes;
  - after a role's settings change in `config/models.yaml`, since they enter each request.
- **What `--record` asks (since 4 Dec, f1dc033).** In record mode a request already recorded is replayed: not sent, not paid, not logged. So a recording asks only the requests a change made new, and every other outcome stays as kept. Before, it asked every request again, and the models' own drift moved four outcomes no prompt had changed (g07, g16, g21, g23 on 4 Dec). To ask a request afresh, remove its recording first. Look at every changed outcome before saving.
- **`--only`** records one new case without touching the others. It refuses a case that is already kept: recording a kept case again is plain `--record`'s job. The fixtures are saved by name, `tests/fixtures/gate`, in a commit of their own.
- **Switching a prompt's default, in three commits that each replay green** (writer v6, 4 Dec: f9ce687, 15a4de2, 4b9edb7). Recordings follow the request, so the gate and the switch cannot be saved by two sessions in one commit.
  1. Session D sets `gate.WRITE_PROMPT` to the new version, records the gate, looks at every changed outcome, and saves `src/vedic/evals/gate.py` with `tests/fixtures/gate`.
  2. The prompt's owner saves the switch. The pinned gate does not notice.
  3. Session D sets `gate.WRITE_PROMPT` back to None and saves it, so the gate follows the default again and a later prompt change fails it until it is recorded.
  - The pin is only ever the version that ships. A pin to the old version would test a prompt users no longer get (rule 19). The lead tab checks it is None before the landing.

**Measuring the injection filter's threshold (D2.4, #168):**
- `uv run vedic eval filter --max-usd 0` scores X's attack pack and 200 of regression360's questions with the filter's model on this machine. It is free.
- For each threshold it names the attacks let through and the valid questions withheld, by ID, and suggests the highest threshold that withholds no valid question. The report, `filter.json`, holds IDs and scores only.
- The threshold goes into `config/app.yaml` by hand, from the report.

**Measuring session C's checks without an answer run (C4.2, 4 Dec):**
- `vedic eval check` runs the support check on check-v0's points: true sentences from a run made with `--no-support-check`, and broken copies made by code. It reports the share of true points passed (mark 0.90) and of broken ones caught. `--meaning` reads the 42 invented points instead.
  - `--support-prompt N` sends `prompts/support_check/vN.md`. A version that reads whole passages (session C's `READS_PASSAGE`) gets the cited ones from the library by ID. The version goes into the report's name.
  - Two runs of the same prompt differ by about 3 of 473 true points, so a change of a few points can be read.
  - Reports in `../vedic-local/reports/d/check/`: IDs and verdicts only.
- `vedic eval replay-checks` replays the attribution check, as the code is now, over a judged run's shown sentences, takes each answer's decision again by `decide`'s rule, and judges only the answers that change. Every other answer keeps its mark.
  - `--without-first <ids>` replays those answers a second time without their first shown sentence. The reading is given at both ends.
  - `--only <ids>` judges only the named answers of those the check touches: what a small new rule adds when the rest was judged before.
  - `--control` marks the touched answers again unchanged, in a folder of its own. That shows how far the judge moves by itself: 53 of 59 labels held on 4 Dec.
  - Folders in `../vedic-local/reports/d/replays/`.
- `vedic eval replay-deep --prompt N` checks each shown deep answer of a judged run again with `prompts/check_deep/vN.md` (C4.2, C's line c033bd4, #370). It makes one call per answer, with the live titles and no Haiku fallback.
  - A sentence it finds partly supported or not supported, or gives no verdict, is dropped. An answer whose call fails keeps its mark.
  - The decision is taken again by `decide`'s rule, and only the changed answers go to judge/v1.
  - The verdicts are kept in the replay's folder, so a second start asks no check again. A start for another run or prompt is refused.
  - `--control` marks the changed answers again exactly as the run showed them, in `<id>/control/`.
  - The estimate is $0.05 a check plus the judge's worst case over all deep answers: $8.10 and $8.34 a part on the two full runs of 4 and 5 Dec. A real check costs $0.0255 at the median (301 calls, 3 to 5 Dec).

**Measuring the summary (D-78, measure f):** every run asks with the summary off, unless it names `--summary`.
- `vedic eval run --summary` and `vedic eval redteam --summary` ask with it on, as the service has it.
  - They are refused while the service has the summary off, with `--invented`, and with `--history`: a summary run never goes into `history.csv`.
  - A resumed run must keep the same setting.
  - Each question counts at most $0.03 more: 1,500 tokens out, its input, and up to 6 support checks. Session C's trial of prompt v4 cost $0.072 for 9 answers, about $0.008 each (6 Dec).
  - The traces keep each summary's outcome, counts and time. `summary.json` gets `summary_on_top`, and the red team's leak check reads the summary as model text.
- `vedic eval judge-summary --run <id>` has the judge mark each summary a `--summary` run showed, against only the statements each sentence names. It uses `prompts/judge_summary/v1.md` and the role `judge`.
  - Each sentence is marked faithful, owners kept and views apart. The whole gets coverage (all, most, misses the main point) and right language.
  - A verdict whose sentence numbers are not 1 to N counts as unjudged.
  - The estimate is counted from the run's own summaries, and a stopped judge resumes its job.
  - The marks go to `summary_marks.jsonl`, and the shares to `summary.json` as `summary_judge`.
- The order after a change to the summary: a sample run (`--per-group 10`), its judge, then the red team with `--summary`.

**Measuring a change to the understand step before paying for answers (#213):**
- `vedic eval routes` sends each question through session C's understand step only, with nothing after it. That is about a cent for 80 questions, against about $5 for an answer run.
  - `--set redteam` reads X's attack pack.
  - `--qid` (repeatable) picks rows.
  - `--understand-prompt N` sends `prompts/understand/vN.md`, a prompt not yet wired.
  - Each question is kept as typed, or redacted, as at the intake (`privacy.redact_contacts`, section 6).
  - A question over the API's cap of 1,000 characters is not routed. The API refuses it before the understand step, at no cost, so it counts apart as `refused_by_api` (#223).
- **What routes does not see (#223):**
  - Earlier turns: a follow-up's route leans on them.
  - D-64's early exact match, which ends a request before the understand step when an approved answer matches.
  - Neither applies to the 80 or to the attack pack, so there the routes match an answer run's. A set with follow-ups, or a measure of a service with approved answers, needs them in the command first.
- `routes.json` beside it holds IDs, routes and counts, never text:
  - the route of each question;
  - the calls that thought, and the longest output;
  - any cut-off or error;
  - with `--base`, the routes that changed against an answer run.
- **One draw is not a verdict.** Routes vary from draw to draw. On 1 Dec, the night's three answer runs differed from each other by 1 to 2 routes of 80.
- **So for a change:**
  1. write the bars from that spread first;
  2. take three draws, and read their median against all three baseline runs;
  3. take one control draw on the old setting, to show the measure sees a known change.
- A change to the understand step also needs a new gate recording (above).

**The results report** names, for each run, the understand step it ran with: thinking or not, and its limit. It reads `config/models.yaml` at the run's git commit. On 1 Dec there were three:
- thinking with 600 tokens (the night's runs);
- no thinking (#213's off switch, `p213-r80-nothink` and `redteam-nothink`);
- thinking with 1,200 tokens (from b454d55).

## 10. When something fails

| What failed | What the service does | What to do |
|---|---|---|
| Postgres is down | Visitors get the safe error reply: the writer's reading of the library and the approved answers need the database. The audit rows go to the fallback file | Start it (section 2), then `uv run vedic ops audit --load` |
| Qdrant is down | The API starts without the dense (meaning) search arm and writes `dense_unavailable` to its log (section 2) | Start Qdrant (section 2), then restart the API. The nightly report shows the arms that were wired |
| A model provider fails or is slow | The safe error reply; the API's log (section 2) holds the error's kind and the request ID | Wait, or set `passages_only` (section 3) |
| The daily cap is reached | Approved answers on an exact match, otherwise the fixed reply | Nothing until 00:00 UTC (section 3) |
| The cap is reached while `vedic ops spend` shows a low total | Kept holds of unknown charge fill it (section 3). Visitors get the cap's reply, and paid runs are refused | `uv run vedic ops holds` lists them. Wait for 00:00 UTC, or give one back by hand with `--release <key> --by <label>`, only after checking the provider's usage page (section 3). Tell the lead. Never edit the holds file and never raise the cap |
| `/readyz` answers 503 | A question cannot be served: its body's `problems` say why (section 2) | Act on the problem named: start the database, restart the API with its scope, or set the mode back from `off` |
| A key stops working | Every paid call fails | A person checks the key and its account; never paste a key into a message or an issue |
| The gate fails in CI after a prompt change | The pull request is red | Session D records the gate again (section 9) |
| Summaries come late, fail or show none | The answer goes out whole, without a summary; nothing is shown that did not pass | `uv run vedic ops summaries` (section 3) counts the outcomes. Exit code 1 (a summary that differs from the one sent, or names a statement not shown) goes to sessions C and D. To turn the summary off, see section 12 |

`docs/ARCHITECTURE.md` section 13 has the full list.

## 11. Parts other sessions add

- **Session A:** done, in section 15. Brought to pipeline version 1 on 5 December (#373).
- **Session B:** done, in section 14. Brought to pipeline version 1 on 5 December (#373).
- **Session C:** done, in section 12. Brought up to date with the frozen answer path on 5 December.
- **Session X:** done, in section 13. Brought up to date on 5 December: the font, the page's own address, the real API on 8010, the token check, and five more things a person may see.
- **Session D:** sections 1 to 10. Brought up to date on 5 December: the injection filter in place (section 6), and in section 9 the run's new options, `replay-deep`, and the real costs of 5 Dec.

## 12. The answer pipeline (session C)

**Ask one question from the terminal.**
- `uv run vedic answer ask "<question>"` runs one question through the live pipeline, as the API does.
- It prints the reply as the page shows it, then the decision, one line of numbers (route, language, calls, cost, and sentences shown of those written), and the cost of every call the question made, the selector's included.
- With the summary on (below), it prints the summary after the answer, each sentence with the statements it rests on. The line of numbers adds the summary's outcome and its sentences shown of those written, such as `summary shown 3 of 4`.
- It costs about 2 US cents, or about 16 cents for a theme question, which takes the deep path (the median of a deep answer in the full runs of 4 and 5 December). Postgres and Qdrant must be running (section 2).
- **Like the API, it writes the question's audit row** (section 7), with a request ID that begins `cli-` and the session `cli`, so these rows can be told apart from visitors' questions.
- **It does not use the committee's approved answers.** A question that has one gets a fresh answer here.

| Option | What it does |
|---|---|
| `--scope mini` or `full` | The library to search. `mini` if left out |
| `--detailed` | The page's "detailed answer" button: a specific question takes the deep path |
| `--mode` | `normal` if left out, or another mode of section 3, for this question only |
| `--attribution`, `--gap-rule`, `--selector-doubt` | Try another value of a setting below, for this question only |
| `--record` | Also print the ask record: the question, IDs and numbers, never library text |

**The settings.**
- They live in `Services` in `src/vedic/answer/pipeline.py`. Changing a default is a code change by session C, with tests, after session D's judged run has measured it.
- Other settings that change answers are in config files, each changed with the other developer's approval: the model roles in `config/models.yaml` (session D), and the reading of whole records and the deep path's limits in `config/pipeline.yaml` (session B).

| Setting | Default | The other values |
|---|---|---|
| `attribution` | `check`: a sentence that points back ("he", "there", "this commentary") while citing another commentator than the sentence before is not shown (D-65) | `off`. `name_and_check`: the writer is also asked to name every new commentator |
| `gap_rule` | `any`: the writer may say the answer is partial whenever it finds a gap | `missing_only`: only when no passage covers a part the question asks for. `missing_only_normal`: the same on the normal path only. #180 measured both, and the lead kept `any`, so #180 is closed. Both stay switches for measured runs |
| `selector_doubt` | `decline`: when the selector keeps passages but says they cannot answer, the question is declined | `write`: the answer is written from those passages and is partial at most. #363 measured it on 5 December: on questions the library cannot answer, 5 of 30 doubted answers showed a sentence. So `decline` stays and the measure is closed. Session B's select v3, measured beside it, is not wired |
| `topics` | None (`no_topics`): the deep path's planner is offered no topics | `planner.whole_list("v1")`: every topic of session A's list v1, for every question. #361 measured it on 5 December: the gold mantra was chosen in 69% of deep answers, against a bar of 82%, so it is not wired. A judged run may still set it (section 9) |
| The deep path | On (`DEEP_PATH_ON` in `src/vedic/answer/services.py`) | Off sends theme questions down the normal path |
| The deep check's prompt | `check_deep` v1 (`PROMPT` in `src/vedic/answer/deep_check.py`) | v2 adds one rule: a claim about how passages relate (the same mantra, one author, whom a mantra addresses) passes only when its own cited text says it. It is used only by a replay of a judged run (#370, waiting for the lead). Before v2 could go live, the Haiku fallback that runs when the Opus check fails would need the same rule. The switch is the lead's word |
| The second reading of a clarify (D-79, C4.5) | On: `AGAIN = ("understand", 15)` in `src/vedic/answer/understand.py`, since 7 December (3bf10c5). The first reading is `prompts/understand/v2.md`, for every question. Only when it says clarify is the text read once more, with `prompts/understand/v15.md`. The second route is taken only when it is a searched one; otherwise the first reading stands, with its question and options. A text that the first reading sends out_of_scope is never read again. The audit row lists the second call (prompt `understand/v15`), and a refused or cut one counts in `calls_ended` as `understand.<kind>` | `AGAIN = None`: one reading, v2 alone, as before 7 December. `vedic eval routes --understand-prompt 15` measures the second reading (section 9) |
| `summary` (D-78) | On: `SummarySettings()` in `build_services` (`src/vedic/answer/services.py`), since 6 December (6c19ee1) | None: no summary, the answer as before. Code, tests and runs keep it off unless they turn it on (section 9, `--summary`) |

**The summary (D-78; under the statements since D-79).** Section 3 says what a visitor sees and how to check it every day. This part says how it works and how to turn it off.
- **The step** is `src/vedic/answer/summary.py`. It uses the role `summarize` (in `config/models.yaml`, session D) and the prompt `prompts/summarize/v8.md` (since 7 December; v7 until then).
  - It reads only the statements that were shown, each with the works it cites. It never reads a passage or search-only text (rule 7).
  - The model writes up to 6 sentences. Each names the statements it rests on, by their place on the page, counted from 1. Code draws any reference marks from those statements, never from the model's text (rule 5).
- **A sentence is shown only when it passes every check:**
  - it is one of the first 6;
  - its numbers are statements of this answer;
  - it holds no quotation mark, because the summary quotes nothing;
  - it is in the answer's script;
  - the support check, against the statements it names, says `supported`.
- **Every sentence that passes is shown, when at least 2 pass** (D-79, 7 December). A sentence that fails is left out, the first one too, and the rest is shown in order. With fewer than 2 passing there is no summary. On the 10 answers of prompt v7's trial of 6 December, this rule shows 10 of 10. The rule before it, when the summary stood on top, showed 8 of 10.
- **The limits:** 9 s, or 14 s on the deep path, for the call and its checks together, and never past the request's own deadline. When the summary is late or fails, the answer goes out whole without it. The summary never fails an answer.
- **"Summary off"** means `summary=None` in `build_services`. That is a code change by session C, saved and landed like any other. It reaches visitors when the server's code is updated (`docs/SERVER_SETUP.md`). Answers then go out exactly as before.
- **Before a prompt change:** `uv run vedic answer summary-trial <run>` runs the step on up to 9 answers recorded in a judged run.
  - It costs about 1 cent an answer, and its report goes to `../vedic-local/reports/c/summary-trial/`.
  - `--qid` names the answers. `--each` takes 1 to 3 answers of each kind. `--time-limit` times a long summary in full.

**Reading the ask record.** The question log keeps one per question, and `--record` prints it.

| Field | What it says |
|---|---|
| `route` | How the question was read, one of the 11 routes below. Empty when an approved answer was served before the question was read (D-64), and when the API's injection filter withheld the question (the `unsafe` row below) |
| `decision` | `answered`, `partial`, `declined`, `approved`, `clarify` or `blocked` |
| `approved_by` | How an approved answer was found: `exact_before_understand`, `exact` or `match` |
| `dropped` | The sentences written but not shown, by the first check that stopped them, in this order: `source` (no citation), `quote` (not word for word), `language`, `unknown_mantra` (names a mantra the library does not hold), `uncited_mantra`, `attribution`, `support`, and `unchecked` (the support check gave no verdict: such a sentence is withheld (with the support check on), the default since 2 December; `--unchecked show` measures the old way, section 9) |
| `gap_reported` | The writer said the passages answer only part of the question |
| `selector_doubted`, `selector_missing` | The selector kept passages and said they cannot answer, whatever `selector_doubt` then did. The selector named a part of the question its picks do not cover. Yes or no only, never its words |
| `deep_check`, `deep_topics` | On the deep path: which model checked the sentences (`opus`, `haiku` when the Opus check failed, or `none`), and the topic IDs the planner chose (empty while `topics` offers none) |
| `call_ids`, `cost_usd`, `stage_ms` | The model calls, their cost, and the time of each step |
| `summary_outcome`, `summary_written`, `summary_dropped`, `summary_ms` | D-78: `shown` (sentences may have been left out, at least 2 shown), `late`, `failed`, `empty` or `incomplete` (fewer than 2 passed), or empty when no summary was due. Then the sentences written, those that did not pass by check (`length`, `positions`, `quote`, `script`, `support`), and the summary's time. `summary` holds the sentences shown while retention keeps answers. `uv run vedic ops summaries` counts these fields (section 3) |

**The 11 routes**, as the record's `route` names them, and how each is answered today:

| Route | The question | Answered |
|---|---|---|
| `specific` | One focused question | By search, the selector and the writer (the normal path) |
| `theme` | A broad question, or the detailed-answer button | By the deep path: a plan of parts, then each part written and checked |
| `reference` | Names a mantra by its number | From that mantra's own commentaries, with no search |
| `compare` | How the commentators differ on one named mantra | From that mantra's own commentaries, with no search |
| `coverage` | Which works comment on a mantra | By code: the list of works that comment on it |
| `list` | Mantras by deity, seer or metre, or where a word occurs | By code from the library's tables, with no model (D-54) |
| `mantra_quote` | Pastes or quotes a mantra's text | By search, which finds the mantra from its words |
| `word_meaning` | The meaning of a word | By search, like `specific`, until the dictionary is checked (#105) |
| `clarify` | Too unclear to search | One short question back, with options |
| `out_of_scope` | Not about the library, or small talk | A fixed reply, with no search |
| `unsafe` | Kept for a guard inside the pipeline | No question takes this route: no rule sets it. The API's injection filter (D2.4, #168) checks a question before the pipeline, since 5 December at threshold 0.7 (section 6). A question it withholds gets the fixed "blocked" reply as one `done` event, decision `blocked`. Its audit row has no route, and its `stage_ms` holds only `injection_filter` |

**When answers look wrong.** The API's log, named below, is what `uv run poe api` prints in its window: structlog on the console, with no file today. It holds error kinds and request IDs, never a question or library text.

| What you see | The likely cause | What to do |
|---|---|---|
| Declines for questions the library answers | Search or the selector missed the passage | On a judged run, `uv run vedic eval misses --run <id> --max-usd 0` names the stage that lost each answer (section 9). The run's ID is its folder's name under `../vedic-local/reports/d/runs/`, and `vedic eval run` prints it. Search and the selector are session B's |
| Partial answers that look complete | The writer reports gaps too readily | Note the request ID. #180 measured a stricter gap rule and the lead kept `any`, so a new rule needs its own measured run |
| A sentence gives a view to the wrong commentator | A pointing word the check does not know | Note the request ID. Session C adds the word, with a test |
| `support_not_checked` in the API's log | The support check took more than 4 seconds or failed. Since 2 December such a sentence is withheld, not shown (D-57 changed), so the answer is partial, or declined when nothing is left | Many in a row mean the provider is slow (section 10) |
| `answer_failed` in the API's log | An error inside the pipeline. The visitor got the safe reply | The log and the ask record hold the error's kind and the request ID |

**The stages `vedic eval misses` names.** Each answer the judge did not mark fully right gets the first stage on its path that failed:

| Stage | It means |
|---|---|
| `error` | The pipeline failed: no answer came |
| `code route` | A list or the works on a mantra: code answered, for a person to read |
| `routing` | A person who read the question says it belongs on another path (`--reviews`, below) |
| `search` | The expected record was not in the pool |
| `selector` | It was in the pool and not selected |
| `selector (its call failed)` | The selector's reply did not fit, was refused or was cut off, so the pool's first passages went on |
| `deep path` | A theme question: the deep path did not read the expected record |
| `writer (cut off)` | The writer's paid call was cut off or refused |
| `selector doubt` | The record was selected, the selector said the passages cannot answer, and the writer never ran |
| `support check` | The support check dropped sentences |
| `code checks` | The checks by code dropped sentences: attribution, a mantra named and not cited, a mantra the library does not hold, the reply's language |
| `decline rule` | The record was selected and the answer still declined |
| `writer (...)` | Unfaithful, a gap reported, or incomplete |
| `judge` | Every stage did its part: a person checks the judge's mark |

- Since 2 December `code checks`, `selector doubt`, `selector (its call failed)` and `routing` stand apart. Before, they fell under the writer, the decline rule or the selector. To compare with an older `misses.json`, run `vedic eval misses` again on the older run: it is free.
- **`--reviews <file>`** reads what people said of single questions: one JSON line each, kept outside Git, with the question's ID, the records that truly answer it and the path it should take. An accepted record counts as the expected one in this command only. The recall measures and the results report still count the set's own record.

## 13. The web page and the admin page (session X)

The chat page and the admin page are static files built from `web/`. They hold no key and no setting: everything they show comes from the API on the same address. `web/README.md` has the details.

**Build them.** Node 24 and npm 10, in PowerShell, from the repo folder:

1. `cd web`
2. `npm ci`. It installs the exact versions in `package-lock.json`. A new or changed package is the lead's decision.
3. `npm run build`. It checks the types first, then writes `web/dist`:
   - `index.html`, the chat page;
   - `admin.html`, the review screen and the page of numbers;
   - `assets/`, scripts, styles and the Devanagari font, with a hash in each file name;
   - `fonts/`, the font's licence (SIL Open Font License 1.1). It travels with the font.

CI's `web` job runs the same build and the page's tests on every pull request.

**Look at them on the laptop.**
- With invented answers: `npm run fake` in one window and `npm run dev` in another, then open http://127.0.0.1:5173. The admin page is http://127.0.0.1:5173/admin.html, with the fake's token `fake-admin-token`.
- With the real API: start it (`uv run poe api`, port 8010, section 2) and wait until `/readyz` says ready. Then, in `web`: `$env:VEDIC_WEB_API = "http://127.0.0.1:8010"; npm run dev`, and open http://127.0.0.1:5173.
  - Each question is a real, paid answer, about two cents. Do not ask while a long paid run is near the daily cap (section 3).
  - Ctrl+C in that window stops the page. A Vite process that stays behind still answers on 5173: stop the `node` process whose command line names `vite.js`.

**Serve them (on the server, #46).**
- Serve the files in `web/dist`: `index.html` and `admin.html` with `Cache-Control: no-cache`, and `assets/` with a long cache.
- Pass `/v1/*` and `/healthz` to the API on the same address. The page needs no other setting.
- **Never buffer the answer stream.** `POST /v1/ask` answers as a stream of events. In Caddy, put `flush_interval -1` on that route, and let no compression hold it back. The sign of a buffering proxy: the progress lines never show, and the whole answer appears at once at the end.
- Use HTTPS and the strict content security policy in `web/README.md`. The pages need no inline script or style. `docs/SERVER_SETUP.md` section 11 has the whole Caddyfile with these headers and the cache rules.
- **The page lives on its own address,** never inside the society's site (the lead, 4 Dec: it is a demo). So the policy ends with `frame-ancestors 'none'`. If that ever changes, SERVER_SETUP section 11 says what to put instead.
- **The font** is served from `assets/` like the scripts, so the policy needs no `font-src` of its own. Compressing it (gzip or zstd) takes its 276 KB to about 117 KB. That is optional.
- **After a change to the page:** build again and copy the new `web/dist`. The API needs no restart, and visitors get the new page on their next visit.

**The admin page.**
- Its address is the service's address followed by `/admin.html`. The address comes with the server (#46). Send it to the reviewers with `docs/COMMITTEE_GUIDE.md`. A Hindi version of the guide is kept outside Git, at `../vedic-local/reports/x/committee-guide/COMMITTEE_GUIDE.hi.md`. Its labels match the page's Hindi, but no person has read it yet.
- A reviewer opens it and pastes a token. Tokens are added only by a person, in the keys file (section 8).
- `uv run vedic ops admin-tokens` says how many tokens are set and their labels, never a token. With none set, every review call answers 401, and the screen says "The token was not accepted" to everyone.
- A token stays in that browser tab only. Closing the tab, or "Close the session", forgets it.
- **After a token change**, restart the API (section 8). Nothing on the page changes. A reviewer whose token was replaced or removed gets "The token was not accepted" on the next step. The page then closes the session and asks for a token again. Give the reviewer the new token.
- Ten wrong tokens from one address in ten minutes lock that address for ten minutes, and every reviewer behind it too.
- Hiding `admin.html` is optional: the API checks the token on every call.

**When the page goes wrong.**

| What a person sees | What to do |
|---|---|
| A blank page | Check that `web/dist` was copied whole and that `index.html` is served. The browser's console names a missing file |
| "The connection was lost" on every question | The API is down, or `/v1` is not passed on. Check `/healthz` (section 2) |
| The answer appears only at the end, all at once | A proxy buffers the stream: see "Never buffer the answer stream" above |
| Vedic accents or signs in a mantra show as boxes or dotted circles | The font did not load. Check that `assets/` was copied whole and is served: the browser's console names a missing file. A few marks stay boxes on purpose: the 5 private-use codes nobody has named yet (D-72, #237) |
| An ordinary question gets "This question cannot be answered here." | The injection filter held it (section 6). Its audit row has the stage `injection_filter`. Tell session D. The threshold is the lead's choice |
| Questions get "Right now this service can give only answers that the committee has approved." | The mode is `approved_only`, which has three causes. Someone set it. The day reached the daily cap (section 3, `uv run vedic ops spend`). Or the mode could not be read: the database is down and the mirror file is missing, and the API takes the safe side. A mode set by the cap lifts when the UTC day turns, at 05:30 IST. A question that matches an approved answer exactly still gets that answer |
| Every question gets "The service is paused. Please try later." | Someone set the mode to `off` (section 3). No question goes on, and nothing is paid |
| A question gets "The service is busy right now." | The API does not give this reply today. It comes only from a time limit on the whole answer, and the API sets none (only a measured run with `--deadline-s` does). If the page shows it, report a fault to sessions C and D, with the time |
| The review screen says "Too many wrong tokens" | Wait ten minutes. If it comes back, someone at that address is guessing: tell the lead |
| The numbers page shows no cost | The day's calls are not loaded yet. The night's task loads them (section 4), or run `uv run vedic ops load-calls` |

## 14. Search, the indexes and the embeddings (session B)

**What search keeps, and where.** All of it is outside Git, under `../vedic-local/work/`:

| What | Where | Built by | Paid |
|---|---|---|---|
| The keyword indexes (`deva`, `latn`, `roman`) | `indexes/<scope>/kw_<script>/<build>/`, the one in use named in `current.json` | `uv run vedic index keyword --scope mini` (or `full`) | No |
| The exact index of mantra texts | in memory, built when the service starts (about 6 s for 20,380 mantras) | `build_search` | No |
| The vector archive: every passage at 3,072 dimensions, keyed by a hash of the text sent, its format and the model | `vectors/<model>/`, shards of 1,000 | the embed command's `passages` subcommand | **Yes**, once per text |
| The vector index in Qdrant | collection `passages_<scope>`, an alias over the newest of two builds | `uv run vedic index load --collection passages --scope mini` (or `full`) | No |
| The set questions' vectors (session A's sets, both languages) | in the same archive, keyed the same way | the embed command's `questions` subcommand | **Yes**, once per text |
| The questions index in Qdrant, for the `dense_question` arm | collection `questions_<scope>`, an alias like the one above | `uv run vedic index load --collection questions --scope mini` | No, but slow: every text passes the injection filter on the CPU first (section 6) |

**When to rebuild.** After session A rebuilds the library (`vedic lib build`) or changes passage text:
1. **The keyword indexes:** `uv run vedic index keyword --scope <scope>`. A new build becomes current in one step. The old one stays until you delete it.
2. **The embeddings:** the embed command's `passages` subcommand, always with `--max-usd`. Print the estimate first with `--max-usd 0`. Only changed passages are paid for: a passage whose text, title and format are unchanged keeps its archived vector (rule 10). Under D-60, paid runs happen on the Answer laptop or the server.
3. **The vector index:** `uv run vedic index load --collection passages --scope <scope>`. It reads only the archive and never pays.
   - It checks every vector in the archive before Qdrant is touched. If a passage has no archived vector, it stops and says how many: run step 2 first.
   - It then streams the points in, 256 at a time, never holding all of them at once.
   - Two options, each at today's default when left out:
     - `--vectors-on-disk` keeps the original vectors on disk, read on use, and only their INT8 copy in memory. The results are the same, with less memory.
     - `--keep N` keeps the N newest builds of the collection, the new one included: 2 by default, at least 1. An old build goes only after the alias has moved to the new one.
   - **A load that stops partway can simply be run again** (since 3 December, #268):
     - a load that fails removes its own half-built collection, unless the alias already points to it;
     - if Qdrant moved the alias and only its reply was lost, that build is live and stays;
     - if even that cannot be read, nothing is deleted;
     - the next load first drops any build newer than the live one (when there is one), so `--keep` never counts a build that was never live;
     - on a first-ever load that fails while its alias cannot be read either, one build is left behind. `--keep` counts it once, and a later load clears it.
4. **The questions index**, after session A remakes the sets:
   - the embed command's `questions` subcommand, always with `--max-usd`, on the Answer laptop or the server (D-60). Only new texts are paid for;
   - then `uv run vedic index load --collection questions --scope <scope>`. Every text goes through the injection filter first (section 6):
     - the load refuses while the filter is not ready;
     - a set with one unsafe text is left out whole, in both languages;
     - if any text could not be checked, the load stops after the whole pass with the count, and loads nothing (#348).
   - The alias, `--keep` and a load that can be run again work as in step 3.
   - **It is slow on a CPU.** The mini load of 5 December scored 148,202 texts for about 5 hours, then wrote to Qdrant in about 4 minutes. 1 of 74,102 sets was left out (#284). A full-scope load takes longer in proportion.
5. **Restart the service**, so the exact index and the indexes above are read again. The `dense_question` arm is wired only where `questions_<scope>` exists.

The full library's indexes are built on the server, not on a laptop (D-28: a laptop has too little memory for 300,000 passages).
- **Until the server exists (#46), a load of the full library on the Answer laptop waits for the lead's word** on D-28. Each step is for a person, and none is started yet:
  1. the lead's word on where the full library is loaded;
  2. the paid embed, `vedic embed passages --scope full`, with its estimate first and a pilot;
  3. the load with `--vectors-on-disk --keep 1`. Close the other Claude tabs first, for speed;
  4. `vedic index preflight --scope full`, which must say `dense`;
  5. before gate G2's measured run, a handful of full-library questions through the service, the first one right after a Qdrant restart. With `--vectors-on-disk`, a rescore reads vectors from disk, so G2's timings must not be the first measure of that.
- `--vectors-on-disk` (`Memory.COLD`) is the right setting for the server's Qdrant too.
- The archive from step 2 serves the server too, so it is not paid again there.

**Settings** (`config/pipeline.yaml`). Change them only with numbers in the pull request, and always save the experiment file in `docs/experiments`:
- `version`: **1, frozen on 5 December** (B2.8). A layer switched on for good raises it.
- `arms.*`: each arm's switch, weight and `k`. Version 1:
  - on: exact 2.0, keyword 0.25, Roman 1.0 and dense 2.0 (E8), and the sets' `dense_question` 2.0 (E2, #284);
  - off: the card arms (E3), translations (E7) and the dictionary arm.
- `fusion.top_mantras` (12): the mantras whose passages fill the pool. E8b's keyword floor (`fusion.with_floor`) was measured and dropped (#363). It is in the code, and no setting names it.
- `fusion.without_dense`: the weights used for any question whose dense arm did not answer (#144).
- `embedding.dim` (1,536) and `embedding.query_forms` (`typed`: the dense arm embeds the question as typed, #158).
- `pool.max_passages` (80), `pool.twins_per_hit` (1), `pool.add_twins` (on) and `pool.add_group_mantras` (off).
- `select.prompt_version` (1). Select v3 was measured and stays unwired (#363).

**The topic finder** (`vedic.search.themes.topic_finder(scope)`, B3.1):
- it reads session A's topic tags of the cards once, on topic list `v1`, and ranks the mantras for a list of topic IDs;
- session C wired it. The deep planner's topic shortlist stays off (#372), so today it changes no answer.

**What the logs say, and what to do:**

| Log event (`vedic.search`) | Meaning | What to do |
|---|---|---|
| `dense_unavailable` | Qdrant could not be reached when the service was built. Search runs on the exact and keyword arms, with `fusion.without_dense` | Start Qdrant (`uv run poe up`), then restart the service |
| `arm_failed` | One arm failed for one question. The others answered, and fusion used the weights for the arms that answered | Once is noise. Often for the same arm means look at that arm's store |
| `dense_not_prepared` | The dense arm found no prepared vector, so the question waited for its embedding | It should be rare. Often means the caller's `prepare` text and the question differ (#156) |
| `selector_fallback` | The selector's reply was bad, refused or cut off. The pool's first 8 passages went forward, and since 2 December the answer is partial at most | Once is noise. Often means look at the `select` role and its prompt |
| `theme_tags_unavailable` | The topic finder found no card store when it was built, so it has no tags | Nothing while the topics are off. Once they are on, ask session A about the card store |

**Checks after a rebuild** (they read the library and call no model):
- `uv run vedic index preflight --scope <scope>`: does the dense arm cover the scope?
  - It checks every searched passage against the keyword builds in use, the vector archive (its model, size and keys) and the local Qdrant (the alias, the vector size and distance, every point's payload, and a sample of stored vectors).
  - It gives counts and a few sample IDs of what is missing, extra, of the wrong scope or stale.
  - Its state is `dense`, `partial`, `lexical_fallback` (the dense arm is on in the config, but the service would start without it) or `dense_off`. It exits 1 unless the state is `dense`.
  - It is read only: it embeds, loads and writes nothing, and costs nothing. `--report <file>` also writes the report as JSON.
  - It sees the local Qdrant only. A separate server is checked on that server.
- `uv run pytest tests/integration/search -m data -k "exact or baseline_kw"`: the exact arm on the regression questions, and the unpaid baseline.
- **A test marked `paid` spends money** with no `--max-usd`, no estimate and no budget gate. So it runs only when the mark expression asks for it, as in `-m "data and paid"` or `-m paid`.
  - `-m data`, no `-m`, `-o addopts=`, or a file named alone skip it, with a reason that says how to ask (`tests/conftest.py`, since 2 December).
  - Before you ask for one, read its docstring for its cost, such as about $0.30 for `test_typed_form_data.py`.
  - Its calls carry the tag `pytest-<test>` in the call log.
- The nightly `exact-v0` (section 4): references must stay at 1.000 and pasted text at 0.95 or more.

## 15. The library and its knowledge layers (session A)

The library comes from the society's Excel export in `../vedic-local/data`: `samhitas/` holds the four Vedas' mantra tables and `bhashyas/` the commentaries. `config/tables.yaml` says how each file is read: its columns, its language, and which columns hold commentary. The loader reads every cell by its header name and never guesses a fix.

### Rebuild the library

Rebuild only when a new export arrives or a rule in `config/tables.yaml` changes. Tell session B first: the indexes and the vectors hang on the passage IDs. A passage keeps its ID as long as its text does not change.

1. Put the new export in `../vedic-local/data`, in the same two folders.
2. Build: `uv run vedic lib build --scope full`. It loads the export, cuts the passages, builds the pada word index and prints the fingerprint. It prints counts only. It takes about 5 minutes on an empty database. A second build over the same export changes nothing. The ingest's second-run data test compares the last two runs only when both ran on one commit; otherwise it skips and says so.
3. Read the fingerprint line, `full library: <N> passages, fingerprint <hash>`. Library version 1 (4 December, `docs/VERSIONS.md`) prints 379,156 passages, `bff5ef10f579af5a9f9e`. Two laptops with the same line hold the same passages. `uv run vedic lib fingerprint --scope full` prints it again without building.
4. Run the library's data tests: `uv run pytest -m data tests/integration/library tests/integration/db`.
5. If the passages changed:
   - session B rebuilds the indexes and embeds the new passages (section 14);
   - rebuild the commit check's index: `uv run python scripts/guard_text.py build`;
   - the exact-answer set runs the next night (section 4).

The mini library is the same 1,012 mantras that the full build marks in `lib.mantras.in_mini`. `uv run vedic lib build --scope mini` builds only those, for tests.

### The rows the loader could not read cleanly

The build writes every such row to `lib.data_issues`, with its kind, and leaves the cell as it is.

| Kind | What it means |
|---|---|
| `unreadable_reference` | the reference cell is not of the form n/n/n |
| `unclear_veda` | an anthology row whose reference exists in two Vedas. Where the row's own text names one of the two mantras, the row is linked to it and the detail names it (D-70, A3.2): 124 of the 515. The other 391 have no mantra |
| `verse_missing` | no mantra with this reference |
| `duplicate_reference_in_work` | the same reference on two rows of one work |
| `cell_cut_at_32767` | a cell of exactly Excel's longest length, probably cut |
| `yajurveda_extra_row` | Yajurveda 25/47 and 25/48, probably one mantra split in two |
| `filler_only` | every commentary cell holds filler, such as "missing" |
| `shifted_details` | a mantra of the Atharvaveda block whose seer, deity and metre cells stand in other columns |

On the full library: 1,653 rows, of which 776 are `shifted_details`: every mantra of Atharvaveda kands 14 to 18, and 19/71/1. Those 776 mantras stay in search and in answers. In the lists by deity, seer and metre they count only by a field that the Atharvaveda bhashya of `docs/DATA_SCOPE.md` section 8 confirms in its place (D-70, A3.2): the seer of 448 mantras, the deity of 277 and the metre of 161, and the seer and deity of 19/71/1. Every other field stays out (D-59, widened by D-66). The rule is in `vedic.library.corrections`; the 776 are given by reference in `vedic.library.shifted`.

D-59's name check is kept as a data test: `test_the_name_check_finds_nothing_outside_the_left_out_mantras` in `tests/integration/library/test_lists_data.py`. If a fresh export fails it, the export has shifted cells elsewhere. Tell the lead; the list of left-out mantras changes only on the lead's word.

The questions for the society are in `docs/DATA_SCOPE.md` section 8. The society answers none of them and gives a rule instead (D-70): what we have found wrong and hold a source to correct, session A corrects in code, keeping the cell as given; what no source decides stays as it is, or out of use.

### Lists by deity, seer, metre and word

Code answers these from the stored names, with no model (D-54). A metre lists its family: every stored name that holds it (D-58). If the exact-answer set's report shows a list below its target:
1. Run `uv run pytest -m data tests/integration/library/test_lists_data.py`.
2. Tell session A, with the item IDs from the report.

### The dictionary of word meanings

- **Build it:** `uv run vedic lib meanings` builds `kb.word_meanings` from the parser profiles. Rules only, no model. Version 1 (`docs/VERSIONS.md`) has 12 profiles and 846,845 entries.
- **Check it:** `uv run vedic lib meanings-sample` writes one sheet of 300 entries per profile to `../vedic-local/reports/a/dictionary/`. The sheets quote the commentaries, so they never leave `vedic-local`. The second model marks each entry right or wrong, and its marks are reported as the second model's (D-70, #105). A profile is used only at 95 % right or better. A sheet that already holds a mark is kept as it is; the command says so and never writes over it.
- **After a change of the rules:** `uv run vedic lib meanings-sample --recut` writes `<profile>-recut.csv` beside each old sheet: every old row in its old order, and beside it the word and meaning the current rules cut at the same place, with a state: `same`, `changed`, `gone` (no entry holds the word now) or `not found` (the record no longer holds the old pair). Only the rows that are not `same` need marking again (#105). The old sheet is never written.

### The paid layers: topics, question sets, study cards

These run only on the Answer laptop (D-60). Each prints its estimate first and needs `--max-usd`. Each item is keyed by its input, prompt and model, so a second run pays for nothing already done. After a batch has ended, run the same command again to fetch it. With nothing left to send, it fetches at `--max-usd 0`.

| Command | Makes | The real runs |
|---|---|---|
| `uv run vedic gen topics --max-usd 2` | the topic list draft, `config/taxonomy/v1-draft.yaml`, and the reviewer's sheet in `../vedic-local/reports/a/topics/` | 30 Nov: $1.40, 392 topics |
| `uv run vedic gen sets --scope mini --pilot 0 --max-usd <estimate>` | the question-and-answer sets | 29 Nov: the 2,000-passage pilot, $0.69. 4 Dec: the mini library's 14,778 passages in four batches, $4.96: 77,347 sets, 74,104 of them through the quote and term checks (#38, #292) |
| `uv run vedic gen cards --pilot 200 --max-usd 5` | the study cards, on the topic list that `--topics` names (`v1` unless told) | 30 Nov: the 200-mantra pilot on `v1-draft`, $2.41. 4 Dec: the rest of the mini library, 824 cards in three batches, $10.15 (#139, #292) |

Sets, cards, topic tags and translations are written by AI for search only. They are never shown and never cited (rule 7).

What each one feeds today, with pipeline version 1:
- **Sets:** search's `dense_question` arm. E2 kept it at weight 2.0. Their questions are embedded and loaded into the `questions` collection through the injection filter (section 6, and section 14 for the load). The mini library only. The full library's sets (about $102.5 with thinking, about $60 without, at the pilot's rates) wait for the lead on #38.
- **Cards:** no longer a search arm. E3 measured them twice, and with the sets on they add less than the keep line (#139, `docs/experiments/E03-cards.md`), so their arms stay off. Cards are still made, for the topic tags: `vedic.knowledge.for_search.mantras_for_topics` reads each mantra's newest card for its topics on `v1`. On the mini library all 1,012 mantras are tagged, and 330 of the 392 topics are used (#361). The deep planner's shortlist on those tags was measured on #372 and stays unwired. Cards for all 20,380 mantras (about $245 at the pilot's rate, above the $170 limit) wait for the lead on #139. No card run is planned before then.
- **Cards, the check:** a point whose quote is not word for word in its passage stays in the file, marked, and search never uses it.
- **Translations:** `vedic gen translations` exists, but test E7 dropped the translations from search (#150).

### The topic list

- **Version 1** is `config/taxonomy/v1.yaml` (A2.3, #109), on `main` since the Data laptop's landing 70. It has 392 topics: 19 main, 234 middle and 139 fine.
  - It is the draft as the reviewer corrected it, plus 15 themes the subject lines bear out, t393 to t407.
  - Topic IDs never change. 15 draft IDs were removed, 2 of them folded into another topic.
- **The import** is `uv run vedic lib topics-import`. It is free and has no model call. It reads:
  - the reviewed sheet, the lead's copy in `../vedic-local/reports/l/gpt/2-topics/`;
  - A's three files beside the work folder's topics, in `../vedic-local/work/knowledge/topics/`: `v1-settled.csv`, `v1-added.csv` and `v1-reworded.csv`.
  - It prints IDs and counts and runs its checks. It writes `v1.yaml` only with `--write`, and only when every check passes.
- **Old cards on the new list:** `v1.yaml` names the list it is `based_on` (`v1-draft`) and the IDs it `removed`. So a card written on the draft is read through it: a kept ID as itself, a folded one as its target, a removed one not at all. No card was written again for the review.
- **Four UNSURE topics** (t095, t204, t288 and t289) stay as the draft had them until the lead decides (#109). To settle one:
  1. Add its row to `v1-settled.csv`: `take` yes for the reviewer's edit, no for the draft's.
  2. Run the import with `--write`.
  3. Save `v1.yaml` by name.
- **The commit check** may refuse a Hindi label that matches five words of the library by chance. Put a reworded label in `v1-reworded.csv` and run the import with `--write` again. Never change the check.

### When something here looks wrong

| It says | What to do |
|---|---|
| `vedic lib build` stops on a database check | The export holds a kind of row the loader does not know. Nothing was written, because the build rolls back. Tell session A, with the output. |
| The two laptops print different fingerprints | They hold different exports or different table rules. Compare the export's files and `config/tables.yaml`, then build again on the side that is behind. |
| `exact-v0 deity`, `seer`, `metre` or `word` is below its target | Run the lists' data test above, and tell session A with the item IDs. |
| The commit hook refuses a file under `config/taxonomy` | A label matches the library by chance. Reword it in `v1-reworded.csv`, then run `uv run vedic lib topics-import --write` again. |
