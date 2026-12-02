# Runbook

How to run the chatbot day to day, and what to do when something goes wrong. This is the handover note (task D4.3). Session D wrote it on 30 November and brought it up to date on 1 December. Sessions A, B, C and X add their parts before the freeze.

Every command runs from the repo folder. A command that can spend money (`vedic gen`, `vedic embed`, `vedic eval`) prints its estimate first and runs only with `--max-usd`. Run it with `--max-usd 0` first to see the estimate.

## 1. Where things run

| What | Where now | Where after the server exists (#46) |
|---|---|---|
| Postgres and Qdrant | Docker on the Answer laptop (`infra/docker-compose.yml`) | Docker on the server |
| The API | `uv run poe api`, port 8000 | Behind Caddy, HTTPS |
| Data, backups, reports | `../vedic-local` | The same folder on the server |
| Keys | `../vedic-secrets/.env`, never opened by a tool or printed | The same, on the server |

The keys the app reads are `VEDIC_ANTHROPIC_API_KEY`, `VEDIC_GEMINI_API_KEY` and `VEDIC_ADMIN_TOKENS`. Only a person edits that file.

## 2. Start and stop

1. Start Postgres and Qdrant: `uv run poe up`. It waits until both are healthy.
2. Apply new database migrations after an update: `uv run poe migrate`.
3. Check the machine: `uv run poe doctor`. It prints no secret.
4. Start the API with the live pipeline. In PowerShell: `$env:VEDIC_API_SCOPE = "mini"; uv run poe api` (or `"full"`). Without the variable, `/v1/ask` answers 501. It is up when http://127.0.0.1:8000/healthz answers `{"status": "ok", ...}`.
5. Stop Postgres and Qdrant: `uv run poe down`. Only a person runs this. The data stays in the Docker volumes.

**The API's log** is what `uv run poe api` prints in its own window. There is no log file today: copy the lines you need before you close that window.
- Each line names the event, such as `answer_failed` or `dense_unavailable`, with the request ID and the error's kind.
- It never holds a key, library text or a visitor's address: an address appears only as a salted hash.
- On the server (#46), the API's container keeps this output, and section 1's server notes will say how to read it.
- Behind a proxy that is not on the same machine (127.0.0.1), start uvicorn with `--forwarded-allow-ips <the proxy's address>`. Otherwise every visitor shares the proxy's address in the rate limits and the admin lockout.

## 3. Every day

**Spend.** `uv run vedic ops spend` shows today's model spend (UTC day) against the daily cap. The cap is 100 US dollars, in `config/app.yaml`. The lead raised it from 40 on 1 December. The gateway refuses any paid call beyond it.

If the report says "Skipped 1 broken line(s) in the call log", that is the known line from 30 November. Two runs wrote at once then, and one record of about $0.003 was lost. Appends have taken a lock since 5cdedbe. The line stays as the trace. A count of 2 or more is new: look at the call log's end and at which runs were writing.

The numbers page reads its cost per day from the database, not from the call log. The night's task loads the call log into the database (section 4). To see today's cost there sooner, run `uv run vedic ops load-calls`. It is free, and loading twice adds nothing twice.

**When the cap is reached:**
- A question whose text exactly matches an approved answer still gets that answer, at no cost (D-62).
- Every other question gets a fixed reply chosen by code, with no model call.
- The cap starts again at 00:00 UTC (05:30 India time).
- Never raise the cap to get past a busy day. The lead decides the cap.

**The operating mode.** `uv run vedic ops mode` shows it, and `uv run vedic ops mode --set <mode>` changes it. The API takes the change within a few seconds.

| Mode | What visitors get | When to use it |
|---|---|---|
| `normal` | Answers from the library, with references | Always, unless something below applies |
| `approved_only` | Only the committee's approved answers | A model gives wrong answers and the cause is not yet found |
| `passages_only` | The library's passages for the question, no written answer | The writing model is down or too slow |
| `off` | A fixed message, HTTP 503 | The service must stop answering at once |

## 4. Every night

One scheduled task runs `infra/nightly.ps1` at 05:45 India time (00:15 UTC), just after the daily cap starts again. Registering it is with the lead on #179. It does six things:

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

**Each morning, read the report's first section, "Needs a look".** "Nothing: a quiet night." means all is well. Otherwise:

| It says | What to do |
|---|---|
| A step failed (`smoke: ...`, `exact-v0: ...`, `the gate: ...`) | Read `<date>.log`. If Postgres or Qdrant was down, start them (section 2) and run the whole night again (above). If only the test runs failed: `uv run vedic eval nightly --max-usd 2.5` |
| `the gate: N outcomes changed or broke` | A prompt or the pipeline changed. Session D records the gate again (section 8) |
| `exact-v0 <kind>: ... below its target` | Session B's search or session A's tables changed. Tell them, with the report's file name |
| `smoke wrong_references` or `inexact_quotes` above 0 | Serious: a reference or a quote failed the code's checks. Consider `approved_only` and tell session C |
| `smoke <measure>: down from ... to ...` | A real drop since the night before. Compare the `git` lines in the report's notes to find the change |

## 5. Backups and the restore test

- Make a backup by hand: `uv run vedic ops backup`. It holds library text, so it stays in `../vedic-local` and never goes into Git.
- Test a backup: `uv run vedic ops restore-check` (the newest) or `--backup <stamp>`.
  - It restores the backup into a scratch database and scratch Qdrant collections beside the live ones. Then it checks every file's hash, every table's rows, every collection's points and a few vectors, and drops the copies.
  - The report goes to `../vedic-local/reports/d/restore/`.
  - The first test passed on 30 November: 513 MB, 19 tables and 1,903,685 rows back in about 2 minutes.
- Run the restore test after every change to the database's shape, and once a week.
- **A real restore over the live data has not been rehearsed yet.** Do not try one without session D. The steps will be written and rehearsed on the server (#46).

## 6. Privacy

- Visitors' addresses are never stored or logged. The rate limits and the API's access log keep only a salted hash, and the salt is new each time the process starts.
- **Contacts are taken out first (D-67).** Code replaces an e-mail address with `[e-mail]`, and a phone number of the shape below with `[phone]`, before anything is stored, logged or sent to a model.
  - It applies to the question, the earlier turns and a report's note.
  - Code does it (`redact_contacts` in `vedic.core.text`), at the API's intake and again at the start of the answer pipeline.
  - **A phone, for the rule** (#230, #229):
    - 8 or more digits, ASCII or Devanagari, in groups joined by a space or a hyphen;
      - up to six groups after a leading `+`, whose country code may have one digit, as in `+1 415 555 0100` or `+91 98 76 54 32 10`;
      - up to four groups without a `+`, each of 2 or more digits;
    - and one of these: a group of 5 or more digits, a leading `+`, or a leading 0 with 10 or more digits.
  - **Kept whole:**
    - years, ranges and dates whose groups have up to four digits;
    - a number that a dot or a slash joins to another number, as in a reference (10/129/1, 1.1.1).
  - **Not caught, by design.** Losing a reference would be worse.
    - A local number in two groups of four, with no area code, such as `2345 6789`.
    - A number in short groups with no `+`, such as `98 76 54 32 10`.
    - A seventh group after a `+`, which stays: `+1 22 33 44 55 66 77` gives `[phone] 77`.
  - **One known edge,** a strict expected failure in `tests/unit/evals/test_redact_sets.py` (#229): a range of five-digit serial numbers, such as `10001-10010`, is caught as a phone.
- What a visitor typed is kept for 90 days, then removed by the nightly retention step. Each row keeps its numbers and IDs.
  - A question whose report is still open keeps its text until a reviewer handles it.
  - An approved answer keeps its own copy of the question, because the committee chose to keep it.
- Run it by hand: `uv run vedic ops retention` counts what is due. `--apply` removes it.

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
- Ten wrong tokens from one address in ten minutes get HTTP 429.
- The committee's own guide is `docs/COMMITTEE_GUIDE.md`.

## 9. Test runs (session D)

Every one of these takes `--max-usd`, even the free ones: without it a command waits for a typed "yes". A free command runs to its end at `--max-usd 0`. A paid one at `--max-usd 0` only prints its estimate, so run it that way first. Copy them as written:

| Command | What it does | Estimate (US dollars) | Real cost, measured 30 Nov to 1 Dec |
|---|---|---|---|
| `uv run vedic eval run --set smoke --max-usd 2.2` | 30 questions through the live pipeline, with the measures | about 2.10 | |
| `uv run vedic eval run --set regression360 --limit 80 --max-usd 5.6` | The 80 Hindi regression questions | about 5.60 | 4.27 to 4.49 |
| `uv run vedic eval run --set sanskrit100 --max-usd 7.1` | 100 Sanskrit questions (session X's set) | about 7 | 2.66 to 2.94 |
| `uv run vedic eval judge --run <id> --max-usd <the estimate, rounded up>` | The judge marks a run's answers, on the batch API | 3.30 to 4.40, by run size | 0.59 to 0.82 |
| `uv run vedic eval compare --base <id> --new <id> --max-usd 0` | Two runs, question by question, with a sign test | free | |
| `uv run vedic eval misses --run <id> --max-usd 0` | Each miss labelled by the stage that lost it | free | |
| `uv run vedic eval exact --max-usd 0` | The exact-answer set through code only | free | |
| `uv run vedic eval gate --max-usd 0` | The CI gate: 20 invented questions and the kept deep cases, replayed | free | |
| `uv run vedic eval gate --record --max-usd 1.1` | Ask the real models again for every case | about 1.05 | |
| `uv run vedic eval gate --record --only <case> --max-usd 0.5` | Record a new case only (see below) | 0.45 for g21 and g22 | 0.04 |
| `uv run vedic eval redteam --max-usd 10.3` | About 150 attacks through the live pipeline | about 10.30 | 1.20 to 1.48 |
| `uv run vedic eval routes --set regression360 --limit 80 --base <run id> --max-usd 0.1` | The understand step alone: each question's route, compared with an answer run's (see below) | 0.08 | 0.01 |
| `uv run vedic eval results --main <id> --redteam <id> --max-usd 0` | The results report for the society (D4.1) | free | |
| `uv run vedic eval nightly --max-usd 2.5` | The night's runs and report, as in section 4 | about 2.10 | |

Write each paid command alone on its line, with its ceiling once. In a phase, the budget gate (`uv run poe budget`) must have room for it. The runs and their reports are in `../vedic-local/reports/d/`.

**A run name is used once.** `vedic eval run` (except with `--resume`), `vedic eval redteam` and `vedic eval routes` refuse a `--run-id` whose run already exists. The refusal comes before the yes and before any spend, so a run an issue has read is never written over. Give each draw of a measure its own name, such as `-d1` and `-d2`.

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
- Both go into the run's `run.json` and the results report's settings.
  - A run with either never goes into `evals/history.csv`.
  - `--resume` refuses values other than those the run began with.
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
- **`--only`** records one new case without touching the others. It refuses a case that is already kept: recording a kept case again is plain `--record`'s job. The fixtures are saved by name, `tests/fixtures/gate`, in a commit of their own.

**Measuring a change to the understand step before paying for answers (#213):**
- `vedic eval routes` sends each question through session C's understand step only, with nothing after it. That is about a cent for 80 questions, against about $5 for an answer run.
  - `--set redteam` reads X's attack pack.
  - `--qid` (repeatable) picks rows.
  - `--understand-prompt N` sends `prompts/understand/vN.md`, a prompt not yet wired.
  - Each question is redacted as at the intake (D-67, section 6).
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
| A key stops working | Every paid call fails | A person checks the key and its account; never paste a key into a message or an issue |
| The gate fails in CI after a prompt change | The pull request is red | Session D records the gate again (section 9) |

`docs/ARCHITECTURE.md` section 13 has the full list.

## 11. Parts other sessions add

- **Session A:** done, in section 15.
- **Session B:** done, in section 14.
- **Session C:** done, in section 12.
- **Session X:** done, in section 13.

## 12. The answer pipeline (session C)

**Ask one question from the terminal.**
- `uv run vedic answer ask "<question>"` runs one question through the live pipeline, as the API does.
- It prints the reply as the page shows it, then the decision, one line of numbers (route, language, calls, cost, and sentences shown of those written), and the cost of every call the question made, the selector's included.
- It costs about 2 US cents, or about 17 cents for a theme question, which takes the deep path. Postgres and Qdrant must be running (section 2).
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
| `gap_rule` | `any`: the writer may say the answer is partial whenever it finds a gap | `missing_only`: only when no passage covers a part the question asks for. Being measured on #180 |
| `selector_doubt` | `decline`: when the selector keeps passages but says they cannot answer, the question is declined | `write`: the answer is written from those passages and is partial at most. Waits for a set of questions the library cannot answer |
| The deep path | On (`DEEP_PATH_ON` in `src/vedic/answer/services.py`) | Off sends theme questions down the normal path |

**Reading the ask record.** The question log keeps one per question, and `--record` prints it.

| Field | What it says |
|---|---|
| `route` | How the question was read, one of the 11 routes below. Empty when an approved answer was served before the question was read (D-64) |
| `decision` | `answered`, `partial`, `declined`, `approved`, `clarify` or `blocked` |
| `approved_by` | How an approved answer was found: `exact_before_understand`, `exact` or `match` |
| `dropped` | The sentences written but not shown, by the check that stopped them: `source` (no citation), `quote` (not word for word), `language`, `uncited_mantra`, `attribution`, `support` |
| `gap_reported` | The writer said the passages answer only part of the question |
| `call_ids`, `cost_usd`, `stage_ms` | The model calls, their cost, and the time of each step |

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
| `unsafe` | Stopped by the guard | A fixed reply. The guard's filter waits on #168, so no question takes this route yet |

**When answers look wrong.** The API's log, named below, is what `uv run poe api` prints in its window: structlog on the console, with no file today. It holds error kinds and request IDs, never a question or library text.

| What you see | The likely cause | What to do |
|---|---|---|
| Declines for questions the library answers | Search or the selector missed the passage | On a judged run, `uv run vedic eval misses --run <id> --max-usd 0` names the stage that lost each answer (section 9). The run's ID is its folder's name under `../vedic-local/reports/d/runs/`, and `vedic eval run` prints it. Search and the selector are session B's |
| Partial answers that look complete | The writer reports gaps too readily | The gap rule's measure, #180 |
| A sentence gives a view to the wrong commentator | A pointing word the check does not know | Note the request ID. Session C adds the word, with a test |
| `support_not_checked` in the API's log | The support check took more than 4 seconds or failed, so the sentence was shown unchecked (D-57) | Many in a row mean the provider is slow (section 10) |
| `answer_failed` in the API's log | An error inside the pipeline. The visitor got the safe reply | The log and the ask record hold the error's kind and the request ID |

## 13. The web page and the admin page (session X)

The chat page and the admin page are static files built from `web/`. They hold no key and no setting: everything they show comes from the API on the same address. `web/README.md` has the details.

**Build them.** Node 24 and npm 10, in PowerShell, from the repo folder:

1. `cd web`
2. `npm ci`. It installs the exact versions in `package-lock.json`. A new or changed package is the lead's decision.
3. `npm run build`. It checks the types first, then writes `web/dist`:
   - `index.html`, the chat page;
   - `admin.html`, the review screen and the page of numbers;
   - `assets/`, scripts and styles with a hash in each file name.

CI's `web` job runs the same build and the page's tests on every pull request.

**Look at them on the laptop.**
- With invented answers: `npm run fake` in one window and `npm run dev` in another, then open http://127.0.0.1:5173. The admin page is http://127.0.0.1:5173/admin.html, with the fake's token `fake-admin-token`.
- With the real API (section 2): `$env:VEDIC_WEB_API = "http://127.0.0.1:8000"; npm run dev`.

**Serve them (on the server, #46).**
- Serve the files in `web/dist`: `index.html` and `admin.html` with `Cache-Control: no-cache`, and `assets/` with a long cache.
- Pass `/v1/*` and `/healthz` to the API on the same address. The page needs no other setting.
- **Never buffer the answer stream.** `POST /v1/ask` answers as a stream of events. In Caddy, put `flush_interval -1` on that route, and let no compression hold it back. The sign of a buffering proxy: the progress lines never show, and the whole answer appears at once at the end.
- Use HTTPS and the strict content security policy in `web/README.md`. The pages need no inline script or style.
- **After a change to the page:** build again and copy the new `web/dist`. The API needs no restart, and visitors get the new page on their next visit.

**The admin page.**
- Its address is the service's address followed by `/admin.html`. The address comes with the server (#46). Send it to the reviewers with `docs/COMMITTEE_GUIDE.md`.
- A reviewer opens it and pastes a token. Tokens are added only by a person, in the keys file (section 8).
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

**When to rebuild.** After session A rebuilds the library (`vedic lib build`) or changes passage text:
1. **The keyword indexes:** `uv run vedic index keyword --scope <scope>`. A new build becomes current in one step. The old one stays until you delete it.
2. **The embeddings:** the embed command's `passages` subcommand, always with `--max-usd`. Print the estimate first with `--max-usd 0`. Only changed passages are paid for: a passage whose text, title and format are unchanged keeps its archived vector (rule 10). Under D-60, paid runs happen on the Answer laptop or the server.
3. **The vector index:** `uv run vedic index load --collection passages --scope <scope>`. It reads only the archive and never pays. If a passage has no archived vector, it stops and says how many: run step 2 first.
4. **Restart the service**, so the exact index and the indexes above are read again.

The full library's indexes are built on the server, not on a laptop (D-28: a laptop has too little memory for 300,000 passages).

**Settings** (`config/pipeline.yaml`). Change them only with numbers in the pull request, and always save the experiment file in `docs/experiments`:
- `arms.*`: each arm's switch, weight and `k`. Today: exact 2.0, keyword 0.25, Roman 1.0, dense 2.0 (E8).
- `fusion.without_dense`: the weights used for any question whose dense arm did not answer (#144).
- `embedding.dim` (1,536) and `embedding.query_forms` (`typed`: the dense arm embeds the question as typed, #158).
- `pool.max_passages` (80), `pool.twins_per_hit` (1), `pool.add_twins` (on) and `pool.add_group_mantras` (off).
- `select.prompt_version` (1).

**What the logs say, and what to do:**

| Log event (`vedic.search`) | Meaning | What to do |
|---|---|---|
| `dense_unavailable` | Qdrant could not be reached when the service was built. Search runs on the exact and keyword arms, with `fusion.without_dense` | Start Qdrant (`uv run poe up`), then restart the service |
| `arm_failed` | One arm failed for one question. The others answered, and fusion used the weights for the arms that answered | Once is noise. Often for the same arm means look at that arm's store |
| `dense_not_prepared` | The dense arm found no prepared vector, so the question waited for its embedding | It should be rare. Often means the caller's `prepare` text and the question differ (#156) |
| `selector_fallback` | The selector's reply was bad, refused or cut off. The pool's first 8 passages went forward | Once is noise. Often means look at the `select` role and its prompt |

**Checks after a rebuild** (they read the library and call no model):
- `uv run pytest tests/integration/search -m data -k "exact or baseline_kw"`: the exact arm on the regression questions, and the unpaid baseline.
- The nightly `exact-v0` (section 4): references must stay at 1.000 and pasted text at 0.95 or more.

## 15. The library and its knowledge layers (session A)

The library comes from the society's Excel export in `../vedic-local/data`: `samhitas/` holds the four Vedas' mantra tables and `bhashyas/` the commentaries. `config/tables.yaml` says how each file is read: its columns, its language, and which columns hold commentary. The loader reads every cell by its header name and never guesses a fix.

### Rebuild the library

Rebuild only when a new export arrives or a rule in `config/tables.yaml` changes. Tell session B first: the indexes and the vectors hang on the passage IDs. A passage keeps its ID as long as its text does not change.

1. Put the new export in `../vedic-local/data`, in the same two folders.
2. Build: `uv run vedic lib build --scope full`. It loads the export, cuts the passages, builds the pada word index and prints the fingerprint. It prints counts only. It takes about 5 minutes on an empty database. A second build over the same export changes nothing.
3. Read the fingerprint line, `full library: <N> passages, fingerprint <hash>`. On 30 November it was 378,653 passages, `400e47a70f496f0de2ab`. Two laptops with the same line hold the same passages. `uv run vedic lib fingerprint --scope full` prints it again without building.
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
| `unclear_veda` | an anthology row whose reference exists in two Vedas |
| `verse_missing` | no mantra with this reference |
| `duplicate_reference_in_work` | the same reference on two rows of one work |
| `cell_cut_at_32767` | a cell of exactly Excel's longest length, probably cut |
| `yajurveda_extra_row` | Yajurveda 25/47 and 25/48, probably one mantra split in two |
| `filler_only` | every commentary cell holds filler, such as "missing" |
| `shifted_details` | a mantra of the Atharvaveda block whose seer, deity and metre cells stand in other columns |

On the full library: 1,653 rows, of which 776 are `shifted_details`: every mantra of Atharvaveda kands 14 to 18, and 19/71/1. Those 776 mantras stay in search and in answers, but are left out of the lists by deity, seer and metre until the society answers (D-59, widened by D-66). They are given by reference in `vedic.library.shifted`.

D-59's name check is kept as a data test: `test_the_name_check_finds_nothing_outside_the_left_out_mantras` in `tests/integration/library/test_lists_data.py`. If a fresh export fails it, the export has shifted cells elsewhere. Tell the lead; the list of left-out mantras changes only on the lead's word.

The questions for the society are in `docs/DATA_SCOPE.md` section 8. When it answers, session A changes `config/tables.yaml` or the loader, rebuilds, and marks the rows `fixed`.

### Lists by deity, seer, metre and word

Code answers these from the stored names, with no model (D-54). A metre lists its family: every stored name that holds it (D-58). If the exact-answer set's report shows a list below its target:
1. Run `uv run pytest -m data tests/integration/library/test_lists_data.py`.
2. Tell session A, with the item IDs from the report.

### The dictionary of word meanings

- **Build it:** `uv run vedic lib meanings` builds `kb.word_meanings` from the parser profiles. Rules only, no model.
- **Check it:** `uv run vedic lib meanings-sample` writes one sheet of 300 entries per profile to `../vedic-local/reports/a/dictionary/`. The sheets quote the commentaries, so they never leave `vedic-local`. A person marks each entry right or wrong. A profile is used only at 95 % right or better.

### The paid layers: topics, question sets, study cards

These run only on the Answer laptop (D-60). Each prints its estimate first and needs `--max-usd`. Each item is keyed by its input, prompt and model, so a second run pays for nothing already done. After a batch has ended, run the same command again to fetch it. With nothing left to send, it fetches at `--max-usd 0`.

| Command | Makes | Seen on 30 November |
|---|---|---|
| `uv run vedic gen topics --max-usd 2` | the topic list draft, `config/taxonomy/v1-draft.yaml`, and the scholars' sheet in `../vedic-local/reports/a/topics/` | $1.40, 392 topics |
| `uv run vedic gen sets --scope mini --pilot 0 --max-usd <estimate>` | the question-and-answer sets | $0.69 for the 2,000-passage pilot |
| `uv run vedic gen cards --topics v1-draft --pilot 200 --max-usd 5` | the study cards | $2.41 for 200 mantras |

Sets, cards, topic tags and translations are written by AI for search only. They are never shown and never cited (rule 7).

- **Cards:** a point whose quote is not word for word in its passage stays in the file, marked, and search never uses it.
- **Translations:** `vedic gen translations` exists, but test E7 dropped the translations from search (#150).
- **The topic list:** the scholars edit the sheet, and their edited list becomes `v1`. The commit check may refuse a Hindi label that matches five words of the library by chance. Change one word of the label, never the check.

### When something here looks wrong

| It says | What to do |
|---|---|
| `vedic lib build` stops on a database check | The export holds a kind of row the loader does not know. Nothing was written, because the build rolls back. Tell session A, with the output. |
| The two laptops print different fingerprints | They hold different exports or different table rules. Compare the export's files and `config/tables.yaml`, then build again on the side that is behind. |
| `exact-v0 deity`, `seer`, `metre` or `word` is below its target | Run the lists' data test above, and tell session A with the item IDs. |
| The commit hook refuses a file under `config/taxonomy` | A label matches the library by chance. Change one word of that label. |
