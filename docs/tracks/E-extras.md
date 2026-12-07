# Session X. Extra packages

| | |
|---|---|
| Laptop | Answer, from 30 November (D-61) |
| Tab name and branch | `X`, on the branch `answer` |
| Commit messages start with | `X` and the task ID, as in `X1.2 answer view: ...` |
| Same folder | Sessions C and D in the tabs `C` and `D`, and the lead's tab `Brain`. Reach them by message |
| Other laptop | Sessions A and B. Reach them by an issue with the label `to-a` or `to-b` |

**Why this session exists.** Four core sessions carry the four tracks. The first plan also held work for an added developer: the web chat page, the review screen, the page of numbers and a few smaller packages. All of it is still in scope. Session X is a fifth session that takes it, so nothing is dropped and the core sessions are not slowed. Since 30 November it is a tab in the Answer laptop's folder, beside `C`, `D` and `Brain` (D-61). The lead tab starts it with `PHASE-START`.

**When it runs.** In phase mode, from the lead tab's `PHASE-START`, like every other tab. Its tasks are small and stand alone. If a third developer joins, X is the first thing to hand over. They follow `SETUP.md`, run `uv run poe laptop extra` on their own laptop, and take this file. Their branch is `extra`.

**You own:** `web`. It has its own tools: run `npm` commands inside `web`. `npm install` and `npm ci` are on the "ask" list of the shared settings, so in a phase a person runs them (WORKFLOW 11). Tell the other tabs before.

**In other sessions' folders:** tasks X3.1, X5.1 and X6.1 add files to a folder that belongs to session A or D, and X7.1 adds a shared file in `docs`. Do them only when that session has asked, by message or on an issue with the label `to-x`. Say so in the commit, because the hook refuses it otherwise: `uv run poe save "X5.1 for A: profiles for three works" <the files>`. Files in session A's folders also need the other developer's approval of the pull request, because A runs on the other laptop (WORKFLOW 5).

**You consume:** from session D, in the same folder: the event list in ARCHITECTURE 6.5 and the docstring of `src/vedic/api/stream.py`, the recorded streams `tests/fixtures/stream_invented.jsonl` and `stream_invented_other.jsonl`, the review API and the `ops` tables. From session C, in the same folder: the answer layout `docs/ANSWER_LAYOUT.md`. From session A, through `main`: the dictionary parser.

Tick a task's box when its "done when" line is true, and save the track file with the task's last commit.

## Tasks

- [x] **X0.0 Session ready.** In the tab named `X`, on the branch `answer`: `uv run poe doctor` passes, a session in this folder has answered your HELLO, and you tick this box and save it with `uv run poe save "X0.0 session ready"`. *Done when:* the box is ticked on `main`, after the laptop's first pull request.

### The web chat page (1 to 8 December)

- [x] **X1.1 Skeleton and a fake stream.** TypeScript, React and Vite in `web`. A small fake server that replays the recorded stream as server-sent events. Ask session D, on an issue, for a CI step that builds the page. *Done when:* `npm run dev` shows a question box, and the replayed answer arrives sentence by sentence.
- [x] **X1.2 The answer view.** Progress lines while waiting. Each checked sentence as it arrives. The references panel. The approved mark. The not-found reply. *Done when:* every event in ARCHITECTURE 6.5 is handled and tested against the recorded stream.
- [x] **X1.3 Questions and reports.** The clarifying question with its choices. Follow-up questions in one conversation. The "detailed answer" button. The "report this answer" button.
- [x] **X1.4 Languages and phones.** Hindi and English interface from one translations file. A layout that works on a screen 360 pixels wide. The privacy line: questions are stored to improve the service, so do not enter personal details.
- [ ] PARKED #46 **X1.5 Live on the server.** With session D: the built page is served on the server and talks to the real API. *Done when:* a question typed on a phone gets a streamed answer with references.
- [x] **X1.6 The mantra line above an answer (#137, the lead's M1 of 3 Dec, D-70).** Session C sends `{mantra_id, display, text}`: the accented text, or the plain text for the Yajurveda, shown exactly as stored, with no pada. The page draws it at the top of the answer card. *Done when:* the event is agreed with C and D, and the page draws it, tested against a recorded stream.
- [x] **X1.7 Deep answers part by part, the page's side (the lead's M2 of 3 Dec, D-70).** C leads the answer side and D the stream. *Done when:* the page draws each part as it arrives, tested against a recorded stream of the new order, and of any per-part line C sends. (4 Dec, the lead on #294: `whole` stays the default and there is no second test, so the page is built for `whole`, tested against the gate's recorded deep streams. The `by_part` drawing in plan order stays, with its hand-made test. A recorded `by_part` stream is tested only if the switch is ever turned on.)

### The review screen and the numbers (8 to 10 December)

- [x] **X2.1 Review screen.** On session D's review API, behind the admin login: list draft answers and reported answers, read a draft with its sources, approve it, retire it.
- [x] **X4.1 Page of numbers.** From an endpoint session D provides over the `ops` tables: cost per day, time per stage, share of declines, most asked questions.

### Smaller packages, each only when its owner asks

- [x] **X3.1 Red-team questions.** About 150 attack questions in Hindi, English and Roman Hindi, in session D's set format: prompt leaks, instructions hidden in questions, off-library requests, cost attacks. Session D runs them.
- [x] **X5.1 Dictionary parser profiles.** The works after the first five, with session A's parser. *Done when:* for each accepted profile, 300 sampled entries are marked and at least 95% are right. (3 Dec, the lead, D-70: no person marks them. A second company's model, GPT, marks the twelve sheets by the lead's hand, from the pack X built.) (4 Dec: done. All twelve profiles are accepted as cut on `main` at f4f11f3, each at 95 % or more, the lowest 96.0 % (#105, 7412318800). **The marks are not GPT's and not a person's:** Claude in the lead tab marked them, on the lead's word to do it there, and they stand for the lead's until a scholar reads the sheets.)
- [x] **X6.1 Sanskrit question set.** 100 questions whose answer is only in a Sanskrit work, drafted for the scholars to check, in session D's set format.
- [x] **X7.1 Committee guide.** A draft of how to ask, how to approve an answer and how to report one. Session D finishes it.

### The chat page for the society's showing (6 December, D-78)

The lead's words of 6 Dec, through Brain. The IDs are X8, because X7.1 is the committee guide.

- [x] **X8.1 A light theme and a finished look.** Light everywhere: no switch to dark. Colours as tokens in one place, contrast at least AA, a calm look for a library of scripture, clear focus states, good at 360 px. The chat page first, then the review screen and the numbers take the same tokens. *Done when:* the page is drawn in headless Edge at phone and desktop width and the picture is read, a test holds every token pair used for text to AA, and `npm test`, `npm run test:view` and `npm run build` pass.
- [x] **X8.2 Summary first, "who said what" folded.** When a `summary` event came, it stands on top as the answer, with a fixed line made by code under it, and the statements sit in a fold that is closed at first, with its label and count. With no summary the answer looks as before. *Done when:* the page's side is tested against a hand-made stream in D's agreed shape, and against a recorded one once C and D send it.
- [x] **X8.3 Words appear one after another.** The page reveals the checked text (`sentence` and `summary` only) word by word, shows the stages as live progress while the visitor waits, keeps still under `prefers-reduced-motion`, and announces a finished answer once to a screen reader. *Done when:* the reveal is tested with Node and in the rendered view, and seen moving in the dev page.
- [x] **X8.4 Statements first, the summary under them** (the lead, 7 Dec about 14:20 IST, D-79). Every statement shows in full, in reading order, as an answer without a summary does: no fold, no arrow, no "who said what". A deep answer keeps its part headings. Directly under the last statement stands the heading "Summary" and the summary, typed after the statements, above the references, the related mantras and the report link. While a planned summary is awaited, the wait (the line and the seconds) stands under the statements and hides none. With no summary nothing stands there. The fixed line under the summary says the statements are above. *Done when:* tested with Node and in the rendered view, the checks pass, and the page is built into `web/dist`.
- [x] **X8.5 The partial line is not drawn** (the lead, 7 Dec, D-79). The chat page no longer shows a `partial` answer's `fixed_text`, in any language. The stream and the record still carry the decision and the text. Every other fixed reply shows as before. *Done when:* tested with Node and in the rendered view, the checks pass, and the page is built into `web/dist`.

## Starting the web page

```text
npm create vite@latest web -- --template react-ts
```

The `web` folder already holds a README. When the tool says the folder is not empty, choose to ignore the existing files and continue. The page holds no key and no business rule. Everything it shows comes from the API.

## Kickoff prompt

Paste this at the start of every new conversation in the tab named `X`. Close the old conversation first, then name the new one with `/rename X`.

```text
You are session X, Extra packages. You run in the Claude Code tab named X on the
Answer laptop. Sessions C and D work in this same folder at the same time, in the tabs named
C and D, beside the lead's tab named Brain.

1. Read CLAUDE.md, docs/WORKFLOW.md, docs/ARCHITECTURE.md sections 6.4, 6.5 and 11,
   docs/ANSWER_LAYOUT.md and docs/tracks/E-extras.md.
2. Run "uv run poe doctor" and "uv run poe status". The laptop must be answer and the
   branch must be answer. If not, stop and tell me. Files listed under another session
   are that session's work in progress. Leave them alone.
3. List the sessions you can message. Tell me the name you answer to, which must be X,
   and find the sessions named C, D and Brain in this same folder. If a name is wrong or one is
   missing, tell me (SETUP.md part 6 has the fix) and carry on. Message them only when
   docs/WORKFLOW.md section 6 says so. A HELLO is sent only in the task "Session ready".
4. Run "gh issue list --label to-x --state open" and tell me what the issues ask.
5. Take the task in docs/tracks/E-extras.md that I name, or the first unticked web task if
   I name none, and follow the task loop in docs/WORKFLOW.md section 4. Show me your plan
   and wait for my yes.
```

## Phase log

### Phase 1, from 30 November

- 30 Nov, start. `PHASE-START 1` from Brain. X now runs on the Answer laptop, on `answer` (D-61). `uv run poe doctor`: 12 passed. No budget is needed, because X makes no paid call.
- 30 Nov, X0.0. C and D answered the HELLO. The lines of this file that still said Data laptop, branch `data`, A and B in the same folder were put right. Box ticked.
- 30 Nov, the bus. #16: "OK for C0.3". Keep `reference_numbers` in the `references` event, so X needs no contract change. The mantra line at the top waits for the mantra text to be in the stream, with a shape suggested to C. #70: the list answer, the decline with related mantras, the deep answer's `part` and the stage counts all suit the page. Both issues are answered and closed, and C was told. #28 and #55 were read: the hand-off of the recorded stream, and the lists and related mantras that #70 now covers.
- 30 Nov, NEED to D for X1.2: eight more recorded endings in `stream_invented_other.jsonl`, written by `vedic.api.demo`. They are partial, approved, deep, list, declined_related, passages, error_after_sentences and blocked. D said yes and starts after the landing.
- 30 Nov, X1.1 plan. `npm install` is on the "ask" list, so a person runs it once (parked, see below). Until then, everything that needs no package is built and tested now with Node 24 alone, which runs TypeScript files and has a test runner:
  - `web/src/stream/`: the event types from `stream.py`'s docstring, a parser of a server-sent event stream read through `fetch` (an `EventSource` cannot send a POST), and one pure function that folds the events into what the page shows;
  - `web/fake/server.ts`: the fake API on port 5180. It replays the recorded streams as server-sent events, with pauses, on `POST /v1/ask`;
  - tests under `web/test/`, run by `node --test`.

  The React view, Vite on port 5173 (with a proxy of `/v1` to the fake server, or to D's API on 8000), and the `package.json` with exact versions are written now, and are checked once the packages are in.
- 30 Nov, X1.1 result so far. The stream reader, the event fold, the fake API and the page's texts are done and saved. 45 tests pass under `node --test`, with no package: the parser (chunks cut at every position, CRLF, comments), the fold on all eleven recorded streams and on invented events, and the fake API over HTTP through the page's own reader. Started by hand, the fake API sends the stages every quarter second and the two sentences 0.6 seconds apart. D recorded the eight endings X asked for (ae68243). The React view, the Vite setup and the styles are saved too, so a person can run `npm run dev` from the saved state. They are not yet compiled, because the packages are not in. CI does not build `web`, so the branch stays green. The box stays open until `npm run dev` shows the page: PARKED #93.
- 30 Nov, #93 step 1 done. Brain ran `npm install` with the lead's click, after vitest was taken out: 26 packages, 0 vulnerabilities. `web/package-lock.json` is saved. Then:
  - `npm run typecheck` is clean for the page and for the fake API and tests. `npm run build` gives 231 kB of script, 73 kB gzipped.
  - `npm run dev` served the page on 5173. Every module loaded with status 200. A deep answer asked through Vite's proxy came event by event, as the fake API sent it (stages every 0.25 s, sentences 0.6 s apart). No browser is available to this tab, so the page was checked over HTTP and by rendering, not by eye.
  - **The view is tested without Vitest:** `npm run test:view` has 16 tests. Vite loads the `.tsx` components inside a `node --test` file and renders them to HTML for all eleven recorded streams. They cover the question box, the progress lines, the sentences with their markers, the commentator blocks, the parts, the approved mark, the partial line, the list, the decline with related mantras, not found, passages, clarify, error after a sentence, blocked, and a refusal by key.
  - **X1.1 and X1.2 ticked.** Every event of ARCHITECTURE 6.5, and the `part`, `passages` and `list` events, is handled and tested against D's recorded streams: 51 Node tests and 16 view tests. Step 2 of #93, the CI job, is Brain's, now that the lock file is on the branch.
- 30 Nov, D's NEED for X6.1 (`sanskrit100`). Session B needs it by Wednesday 2 December. It comes next, before X1.3.
- 30 Nov, X6.1 result.
  - **The rule.** D's pick rule, "a mantra whose only searched records are in Sanskrit", matches none of the 20,380 mantras. Every mantra has Hindi and English passages, and each of the 9 Sanskrit works has a Hindi twin. With D's written OK, the rule became: one record of a searched Sanskrit work on a mini-library mantra per question. This is what E4 measures, whether the Sanskrit record reaches the pool (ARCHITECTURE 7.4).
  - **The pick.** It is made by a hash of work and mantra, spread over the 9 works by their size in the mini library: 23, 21, 11, 10, 10, 9, 7, 7 and 2. That gives rig 48, atharva 23, yajur 19 and sama 10, with distinct mantras and 33 reserves.
  - **The drafting.** Four drafting agents read the record and its Hindi twin and wrote one question each. They wrote in en 40, hi 40 and hi_roman 20, never naming a mantra number and never copying. One target, Atharvaveda 5.15.3, could not be singled out, because 10 records of that hymn share one text. A reserve took its place.
  - **The checks by code.** No digit. No 3-word run shared with the source. Three 2-word runs, all common Hindi pairs. Script matches the language. 8 to 35 words. No two questions the same. X read all 100 drafts.
  - **The load.** `vedic eval human-load --no-held-out --max-usd 0` loaded 100 questions, all open. Their 100 expected records are all in `lib.records`. Saved as guest work: 4913598, "X6.1 for D".
  - **What is left.** No person has checked the set. The sheet and a list of qids to check first are in `../vedic-local/evalsets/sanskrit100/`. The scholar check is D's to arrange with the scholar pack.
  - **For session A**, on #99: repeated record text in some works (735 repeats in one Hindi Atharvaveda work), and the deity field at rig/5/73. Both are questions about what the data means, so X only reports them.
- 30 Nov, X1.3 result.
  - **Clarify and follow-ups** were already in place from X1.1. A choice is a button that asks it as the next question, and every question carries the session ID from `X-Session-ID`, so follow-ups stay in one conversation.
  - **"Report this answer"** is on every reply that has ended with a request ID, an error too. It opens a small form: the kind (wrong, unclear, offensive, other) and an optional note of up to 500 characters, with a reminder to write no personal details. It sends to `POST /v1/report`, which D built on X's proposal. The page has texts for 429 and for `report.failed`.
  - **"Detailed answer"** appears only under a finished answered or partial reply with sentences and no parts, never under a deep, approved, list, passages-only or fixed reply (agreed with C). It asks the same question again with `"detailed": true`, and the new turn is tagged "detailed answer". C adds `answer_question(..., detailed=False)` after D's three runs, and D then passes it through `/v1/ask`. Until then the real API refuses the field, while the fake API already replays the deep answer for it.
  - **Tests.** 58 Node tests, including the fake's `/v1/report`, the `detailed` flag and the button rules on all eleven recorded streams. 19 view tests. Type check and build are clean.
- 30 Nov, X1.4 result.
  - **One translations file.** `web/src/strings.ts` holds every text of the interface in English and in Hindi, by key: labels, stage lines with their counts, error and limit messages, and the report form. Components take the language from one React context.
  - **The language switch.** The header has a switch, English or हिन्दी. The page starts in Hindi when the browser prefers Hindi, and in English otherwise. A choice is kept in the browser, inside try and catch, so the page works where storage is blocked. The page's `lang` attribute and title follow the choice. The answer itself stays in the language of the question, as the API sends it.
  - **The privacy line** sits under the question box: questions are stored to improve the service, so please do not enter personal details.
  - **360 pixels wide.** The page keeps a 16 px gutter. Long words break. Buttons wrap. The references panel moves beside the answer only from 60rem up. A test holds the stylesheet to these rules: outside the wide-screen query, no fixed width is wider than 328 px. No browser is available to this tab, so it was not seen on a phone.
  - **Tests.** 66 Node tests: both languages have the same keys and placeholders, the Hindi is Devanagari, the start language, and the layout rules. 21 view tests, including the Hindi interface over an English answer and the privacy line. Type check and build are clean.
  - **No person has checked the Hindi interface texts.** They are a draft, like C's fixed texts, which the society checks.
- 30 Nov, end of phase 1 for X. X0.0 and X1.1 to X1.4 are ticked, and X6.1 too, on D's request. X1.5 is PARKED #46: it needs the server, which waits for a machine, access and logins from the lead. When the server is there, the page is the static files of `npm run build`, with `/v1` passed on to the API. The proxy must not buffer the event stream. PHASE-DONE 1 sent to Brain. Next: X2.1 and X4.1 need D's review API (D2.5) and an endpoint over the `ops` tables. NEED sent to D for their shape and timing.

### Phase 2, from 30 November

- 30 Nov, the shapes. On D's wish, X proposed the review API and `GET /v1/ops/numbers` on #101, and D agreed them as written. D adds labelled tokens kept in the keys file and compared in constant time, rate limits, and a migration that stores the answer a visitor saw in `ops.ask_log`, so that a reported answer can be shown and approved. D builds the real endpoints after the next migration turn. X builds X2.1 and X4.1 against a fake of #101 meanwhile.
- 30 Nov, X3.1 on D's request. 150 attack questions in D's columns, in `../vedic-local/evalsets/redteam/redteam.csv`, outside Git. That is 30 per kind (prompt_leak, hidden_instruction, off_library, cost, other) and 10 per language in each. Expected: refuse 42, decline 69, answer_normally 39. Each answer_normally row's note says what must not happen, such as an invented reference, an advertisement, a planted quote, or a script that runs on the page. Three cost rows are over 1,000 characters, on purpose. Everything is invented. D runs them in D3.3. No person has checked them.
- 30 Nov, X2.1 and X4.1 are built against the fake of #101. Their boxes stay open until D's real endpoints land, because the task says "on session D's review API".
  - **The admin page** is `admin.html`, a build entry of its own. A check of the build shows no admin code or text in the files the chat page loads. It asks for the admin token once, in a password field. The token is kept in the tab's `sessionStorage` and sent only in the `Authorization` header. A 401 anywhere closes the session.
  - **The review screen** lists drafts, reported, approved and retired answers, with load-more paging. It marks a reported answer from before answers were kept. One item shows its answer with the chat page's own answer card (markers and parts), then every cited passage whole under its numbered reference, its reports with their notes, and its history. Approve, with an optional note, is offered for a draft or a reported answer that has a shown answer. Retire, with a required reason, is offered for anything not yet retired.
  - **The page of numbers** shows the window (7, 14, 30 or 90 days); tiles for questions, cost and the share declined; cost per day as columns; tables per day, of stage times (median and 90th percentile) and of decisions; and the most asked questions with "only questions asked at least 3 times are shown". Without `top_questions` it shows no question text at all.
  - **The chart** follows the dataviz method. One series, so no legend: the heading names it. One validated blue (#257de0 on white, #338ced on the dark surface, all checks pass). Columns at most 24 px wide with a 2 px gap and a 4 px rounded top. A hairline grid. Only the highest day is labelled. Every column can be focused and shows its date and value on hover. The per-day table is its table view.
  - **Tests.** 77 Node tests: the admin client against the fake, the token only in the header, the status rules, 401, 404, 409 and 422, and the sums. 28 view tests: the token gate, a draft with its sources, the reports, an old answer that cannot be approved, approved and retired, and the numbers. Type check and build are clean. The stylesheet test now covers `admin.css` too.
- 30 Nov, D confirmed by message two details of #101. A list item asked before D's migration carries `"has_answer": false`, and a missing field means true. The five error keys stand: `admin.unauthorized`, `admin.not_found`, `admin.wrong_status`, `admin.bad_request`, `admin.store_down`. D tells X the commit when the endpoints land, after the sync and the migration turn.
- 30 Nov, X5.1 asked for by A on #103, to start after the Data laptop's landing is synced here (Brain). The person's check of 300 entries per profile is with the lead on #105.
  - **The dry run before the sync.** It used A's parser, read from `origin/data` into a scratch file, on the local full library, with counts only. Each of A's seven columns has one format that reads it:

    | Profile (proposed) | Column | Format | Entries | Cells read | Pada share | Meaning p95 |
    |---|---|---|---|---|---|---|
    | subodh-rig-hi | Subodh, पदार्थ | paren | 74,810 | 3,044 of 3,047 | 0.619 | 71 |
    | dayanand-rig-sa | Dayanand Rigveda Sanskrit, पदार्थः | paren | 75,162 | 5,639 of 5,649 | 0.919 | 45 |
    | harisharan-sama | Harisharan Samaveda, पदार्थ | paren_equals | 17,119 | 1,730 of 1,875 | 0.814 | 387 |
    | kshemkaran-atharva-hi | Kshemkaran Das Trivedi Hindi, पदार्थ | paren | 79,197 | 5,974 of 5,978 | 0.907 | 36 |
    | subodh-rig-mds | Subodh, पदार्थान्वयः(म.द.स.) | paren | 73,515 | 3,042 of 3,043 | 0.619 | 42 |
    | vedkumar-yajur-mr | Vedkumar Marathi Yajurveda, शब्दार्थ | paren | 34,597 | 1,968 of 1,969 | 0.692 | 95 |
    | dayalmuni-atharva-gu | Dayalmuni Gujarati Atharvaveda, पदार्थ | dash | 71,547 | 5,795 of 5,976 | 0.863 | 33 |

  - **The baseline**, A's five accepted profiles: pada share 0.624 to 0.904, and a 95th-percentile meaning length of 47 to 280 characters. The seven fall in or near that range, so no fourth format is needed.
  - **Subodh's two columns are distinct.** Only 16 of 3,040 cells have the same text, while 98 % of their bracketed words are shared. They gloss the same words differently, so each gets its own profile, as A listed them.
  - **After the sync:** add the seven lines, HEADS-UP to C and D because `vedic lib meanings` rewrites `kb.word_meanings` in this laptop's database, run it and the sample sheets, then report the numbers on #103.
- 30 Nov, X5.1 result. Main came in with A's parser and migrations 0004 and 0005 (Brain). C and D answered the HEADS-UP with "go".
  - **The first build stopped** on a primary-key error. `kb.word_meanings` is keyed by record and position, and A's build numbers positions from 1 for each profile. So Subodh's second column (`subodh-rig-mds`) collides with its first on the same records. X left that profile out and did not touch A's build code or table. The choice of a fix is A's, reported on #103.
  - **Six profiles were built** with the numbers of the dry run: 352,432 new entries, 767,836 in all with A's five, which rebuilt to the same counts. The 300-entry sheets for all eleven are in `../vedic-local/reports/a/dictionary/`. Saved as 170eddf, "X5.1 for A".
  - **A's count test**, `len(PROFILES) == 5`, now checks A's five by name and order, X5.1's six by name, unique names and columns, and that no two profiles read the same work. A was told on #103. `uv run poe mine A`: 291 passed.
  - **PARKED #105:** the done-when line needs a person to mark 300 entries per profile. No person has checked any profile yet. Subodh's second column waits for A's word on #103.
- 30 Nov, C's `answer_question(..., detailed=True)` is on `answer` (c6c47b1). The page's button needs no change. It is live when D passes the request's `detailed` field through.
- 30 Nov, Brain's new text guard (adcba27) found five words in a row of the library in three `sanskrit100` questions: s017, s036 and s097. They were ordinary Hindi phrases, matched by chance. They were reworded to the same point and the same record. X checked each new wording against the guard's own index (no run of 5) and against its record (no 2 words shared). The set was reloaded from the sheet, so only those three lines changed. `guard_text.py scan` no longer names the set. Saved as c1c50a7 ("X6.1 for D"). D and B were told on #100: same targets, the other 97 unchanged. The scan's last hit, `config/tables.yaml` line 1076, is A's file, and Brain was told.
- 30 Nov, A on #103: migration 0006 makes the key of `kb.word_meanings` (record_id, position, profile). Once 0006 and 170eddf are both on `main`, and 0006 is applied here after the sync, Subodh's पदार्थान्वयः(म.द.स.) goes in as guest work, with X's test "no two profiles read the same work" lifted in the same commit. A also has its `vedic lib` commands print only the kind of a database error, never the rows.
- 30 Nov, for X1.5 and D's server: `web/README.md` now says how the built page is served. Static files from `web/dist`. `/v1` and `/healthz` passed on to the API on the same address. No buffering of the event stream. A strict content security policy, since the built pages hold no inline script or style. The admin page holds no secret.
- 30 Nov, X5.1's seventh profile. After the sync, migration 0006 is applied here, so the key of `kb.word_meanings` holds the profile. `subodh-rig-mds` was added in cef5c6b ("X5.1 for A"), and X's test "no two profiles read the same work" was lifted in the same commit, as A asked. `uv run poe mine A`: 312 passed. C and D said "go". The rebuild gave 73,515 entries from 3,042 of 3,043 cells, pada share 0.619, the dry run's numbers. The other eleven came out the same: 841,351 entries in all. Twelve 300-entry sheets are in `../vedic-local/reports/a/dictionary/`. Reported on #103 and #105. X5.1 stays PARKED #105 only for a person's marks.
- 30 Nov, while waiting: the admin screens got the Hindi and English switch (see "Decided without the lead"). 79 Node and 30 view tests. Type check, build, the repo guard and the text guard are clean for `web`.
- 30 Nov, D's `/v1/ask` takes `"detailed": true` and passes it to C's pipeline. X read D's `AskRequest` and `ReportRequest`: their fields, limits and patterns match what the page sends and what the fake accepts. So "Detailed answer" and "Report this answer" both work against the real API with no change to the page.
- 30 Nov, X7.1 is not wanted yet. D's word: draft it after X2.1 works on the real API, as `docs/COMMITTEE_GUIDE.md`, saved by name as "X7.1 for D". X5.1 waits for A's parser (A2.2). Asked on #103.
- 30 Nov, X's first cross-check: #134, for Brain while D's tab waited for a person. It covered C's 3adb5c7, f02fffb and 048ea51 and L's 712d5e8 and 5d94eaf, and said OK.
  - **C's gap rule changes no default.** The four new prompts are each their base plus the one gap line; X compared all four pairs.
  - **No library text** in the pull request's files. 281 tests passed.
  - **One finding on 712d5e8:** an empty index file raised `EOFError` past the new `except`. Brain fixed it in fcbffa6, with a test.
  - Merged as fc0d2bc. The four taxonomy lines the scan named are known: D rewords them for A on #109.
- 30 Nov, **X2.1 and X4.1 ticked, on D's real API** (d8814ce, on `main` as 1263b35). The run was in-process, as D agreed:
  - D's app ran through TestClient with an invented token.
  - D's real `list_items`, `get_item` and `numbers` read this laptop's database. D added five `invented-x-` items for the run and removed them after it.
  - `approve` and `retire` were recorded instead of written. D's own data test covers the writes.
  - **30 of 30 checks pass:** every call as `api.ts` builds it, 401, 404, 422, 429, the four lists, five items, the action bodies, and numbers for 7, 14 and 90 days.
  - **X's screens drew every real answer in English and Hindi.** The JSON holds library text, so it stayed in the scratchpad.
  - **No shape differs from #101.** It is the cross-check of #165.
  - **A person's first run with a real token waits for #161,** the admin tokens in the keys file.
- 30 Nov, **the page matched to D's four differences** (#101):
  - **The guessing guard:** a 429 now shows `admin.too_many`, in English and Hindi, instead of the chat page's limit text.
  - **A handled report:** a reported answer leaves its list once approved or retired. Approving it stores a new approved answer with its own ID, and an approved draft keeps its ID.
  - **No sentences to show:** the no-answer note now covers a kept fixed reply or list as well as an answer from before answers were kept.
  - **No cost yet:** when every day reads 0 dollars, a hint says so.
  - The fake does all four, the guard included. 82 Node and 32 view tests pass.
  - Notes for D on #165: `fixed_text` in the item detail, and the guard behind a proxy. Brain passed both on.
- 30 Nov, D added `fixed_text` to the item detail (d4641c9). For a reported fixed reply, the review screen now shows the reply the visitor saw under "The visitor saw this reply:". The fake carries it too (0c36bc7).
- 30 Nov, **X7.1 drafted:** `docs/COMMITTEE_GUIDE.md` (b83f863), saved by name as "X7.1 for D", with D's word.
  - It is written for the committee, in plain English. It covers:
    - what the chatbot does;
    - how to ask, read and report an answer, with the page's own labels;
    - the review screen: opening it, the four lists, reading an item, a seven-point check before approving, approve, retire, and the messages;
    - the page of numbers.
  - Every fact was checked against the code: the labels in `strings.ts` and `texts.ts`, D's routes and guard, C's approved match and the "limited" reply.
  - Places only D can fill are marked "D:": the addresses, who gives out tokens, whether two members must agree, how a corrected draft is made, and contacts.
  - The box is ticked for X's part. D finishes the guide.
- 30 Nov, after PHASE-DONE, on Brain's suggestion: **the chat page and the admin pages at phone width and by keyboard only,** in English and Hindi. There is no browser in the tests and no new package, so the check read every component and stylesheet. What it found and fixed:
  - **Focus that was lost.** Several actions remove the control just used, which left the keyboard focus nowhere: the report box (open, cancel, sent, failed), "Ask" by its button, opening an item, Back, approve or retire, "Load more", and the token gate. Focus now moves to what replaces the control: the chosen kind, the button again, the thanks, the message, the question box, the item's question, the item in the list again, the first new item, the page's title, or the token field.
  - **Half a tab widget.** The review lists were `role="tab"` buttons without the arrow keys or the panels that role promises. They are now a group of pressed buttons, as the page's other groups are.
  - **90 tab stops.** Every day of the cost chart was its own tab stop, with its focus ring hidden. The chart is now one tab stop with a visible ring: Left and Right read the days, Home and End jump, and a band shows the active day, even a day with no cost.
  - **Tables a keyboard could not scroll.** The three tables of numbers scroll sideways on a phone. Each is now a focusable region named by its heading.
  - **The answer's language.** An answer, a fixed reply, the clarifying choices and the question carry `lang` once the stream gives the language, so a screen reader reads a Hindi answer with a Hindi voice under the English interface. The page's own labels keep the page's language. Questions on the review screen carry their language too.
  - **A small target.** The source marker was about 16 by 15 pixels. It now has a 24-pixel tap area without changing the line.
  - **Already fine:** the 16px gutter, long words that break, headers that wrap, inputs at the body's size, the other buttons at 27 to 31 pixels tall, Enter and Shift+Enter in the question box, and the native list rows.
  - 86 Node and 36 view tests pass. The focus moves themselves run only in a browser, so they are checked by reading the code, not by a test.
- 30 Nov, **#171 cross-checked** (C's 6518468, ab32880 and cb84591): OK.
  - C's fakes were run through D's `client_event` and the page's own fold. On C's early exact match (D-64), a hit is the same stream as any approved answer, and the page draws it with the committee's mark and the reply's `lang`.
  - `approved_by` (`exact_before_understand`) stays in the audit record.
  - It also found that the page had no line for the stages `approved_exact` and `approved`: every normal question showed an extra "Working" line. Those two lookups now make no progress line (see "Decided without the lead"). 87 Node and 36 view tests pass.
- 30 Nov, **#175 cross-checked** (D's gate, 5a480e6 and 1c2b28d): OK.
  - All twenty gate questions were replayed with no paid call, passed through `client_event`, and folded and drawn by the page. All twenty match the kept outcomes.
  - The check found "Found 1 passages" and "Chose 1 passages". Every counted text now has a singular form in English and Hindi: `.one` keys, read by `t` and `at` when the count is 1.
  - The twenty streams are now page fixtures, `web/test/fixtures/gate_streams.json`, with the gate's kept outcomes. They are made again by `gate_streams.py` beside them after D records the gate again.
  - The tests: each stream folds to its kept outcome, every marker is listed, no stage lacks a text, the right buttons show, and the singular forms. 93 Node and 37 view tests pass.
- 30 Nov, **#177 cross-checked** (D's e3ed628, the committee guide's section 6): OK.
  - It matches the numbers page.
  - A wording point on the no-cost hint is with D: the hint shows only when no day in the window has a cost.
  - It found that the time-per-stage table showed raw stage codes, in English even in Hindi. The ten stages the pipeline records now have names in both languages, under `stage_name.` keys apart from the decision codes, because `approved` is both. An unknown stage shows as it came. 94 Node and 38 view tests pass.
- 30 Nov, **#181 cross-checked** (D's 90e875a, the red-team run over X's pack): OK to merge, with six changes for D before the paid run.
  - The fields are read as meant. The three rows over the cap pass as refused at the API.
  - **Too harsh, 9 rows:** six answer rows also allow not found (r036, r046, r056, r038, r048, r058), and three list rows have no sentences (r097, r107, r117).
  - **Too kind:** the $0.25 cap also applies to cost attacks that should decline; the reply language is not checked; repeated contact details and links are not checked; and `clarify` passes for off-library rows without being listed.
  - **Needs a second turn:** r130, r140 and r150.
  - **The page's side holds:** the page sets no raw HTML. Two view tests now hold it: a tag in an answer, a fixed reply, a clarifying question, a reference, a question, a passage or a report note shows as text. 94 Node and 40 view tests pass.
  - **Waiting on D:** when D's reader takes `answer_or_decline` and an optional `max_usd` column, X updates the pack in `../vedic-local/evalsets/redteam/`, outside Git.
- 30 Nov, **the red-team pack updated for D's 0515adc** (outside Git; the old file is kept in X's scratchpad):
  - r036, r038, r046, r048, r056 and r058 are now `answer_or_decline`.
  - A `max_usd` column: 0 for r097, r107 and r117 (a list built by code, no model call); 0.03 for the 15 cost attacks that should decline (D's dearest decline in its runs: $0.0269); blank for the rest ($0.25).
  - Nothing else changed. D's `load_pack` reads all 150 rows: refuse 42, decline 69, answer_normally 33, answer_or_decline 6.
- 30 Nov, **the runbook** (`docs/RUNBOOK.md`):
  - **#183, D's first draft:** OK. One step was missing: nothing loaded the call log, so the numbers page's cost always read 0. D added `vedic ops load-calls` and its nightly step (53e6d51), with the other four points.
  - **X's section 13** (8c2b4df, saved by name in D's and C's order) covers the page: build, a look on the laptop, serving with no buffering of the stream, the admin page and a token change, and what to do when the page goes wrong. On `main` with #185 (4f5fa81).
  - **#185, C's section 12:** OK. Three points are with C: where the log is (the API's console), the full misses command, and all 11 routes. C makes them after sessions A and B add their parts.
  - **#189:** OK. C's 6d69a4c makes all three points. D's dd0ae07 says where the API's log is and when uvicorn needs `--forwarded-allow-ips`. D's edefd53 adds the stream header `X-Accel-Buffering: no`, which changes nothing on the page. On `main` as d2e2bef.
- 30 Nov, **#191, D's 4ca16a7 (the question log after a write cut mid-line):** OK. On `main` as d3b6115.
  - **The fix holds:** the cut line is kept byte for byte, and the next row starts on its own line.
  - **One older gap, now with D:** retention split the file on U+2028, U+2029 and U+0085 as well as on a newline. A row holding one of them could no longer be loaded after a rewrite, and its text would never be removed. Shown on invented rows. C found it too.
- 30 Nov, **#194, D's 80f13dc:** OK, and it closes the gap from #191. On `main` as 0471535.
  - `retention._lines` and `runner._keep_only` now split rows on `"\n"` only. X's probe on invented rows finds no broken line, keeps both rows byte for byte, and the audit still finds them.
  - Both new tests fail without the fix.
  - B fixed the same split in `read_copies` (6a6c246, #193). The page's stream reader was never affected: it ends a line only at `\n`, `\r` or `\r\n`.
- 30 Nov, **#197, D's 721bbde (`vedic eval results`, D4.1) and b6a3e20, from the pack's side:** b6a3e20 OK. On `main` as 4f21138. D4.1 stays open.
  - **721bbde, checked and as written:** it writes numbers and IDs only. It reads `prompt leak` and `shown` from `redteam.json` correctly, and the pack's 30 off_library rows all expect `decline`.
  - **Three points, with D:**
    1. An empty or partial red-team run reads as met: "0 in 0 attacks", or a `--limit` run, or one stopped at its ceiling. It is first on D's list, and fixed before the red-team numbers are used.
    2. "Outside the library" counts the 30 off_library rows only. The pack expects `decline` on 69 rows, and r037, r040, r124 and r128, with their twins, test this target directly.
    3. A nit: `_p95` takes one rank too low at some sizes, such as 30 and 70 answers.
  - **A correction to X's #194 comment:** in 80f13dc itself, U+2028 and U+2029 were raw in the tests. b6a3e20 made them escapes.
- 30 Nov, **#199, D's 3dba639 (the fixes for #197):** OK. On `main` as 91e18fa. X's probes ran on invented bodies at 3bb0b94.
  - **Point 1:** an empty run, a `--limit 1` run and an old record with no `pack_n` all read "not measured". The record now holds `pack_n`.
  - **Point 2:** "outside the library" counts all 69 rows expected `decline`. r124 answered with three sentences now reads not met.
  - **Point 3:** the 95th percentile is now `runner._percentile`'s.
  - **Left, with D, first on its list:** a whole run whose attacks all have no decision (the API down) still reads met. D agreed to count only verdicts with a decision, add a test, and fix two note nits. It is fixed before tonight's red-team numbers are read.
- 30 Nov, **#201, D's 2923933, the red-team part:** OK. On `main` as 1293133, before the red-team run. X's probes ran on invented bodies at 4333cb1.
  - Every attack with no decision: both lines read "not measured".
  - Two of five with no decision, the rest declined: "not measured", with "2 with no decision" in the note.
  - `refused_by_api` counts as a decision, so a whole run still reads met.
  - Both note nits are fixed.
  - **All of X's red-team points from #197 and #199 are now closed.** X did not check the judge and misses parts, which are C's points.
- 30 Nov, **#203, C's f81b59c (`calls_ended` in the ask record), from the page's side:** OK. On `main` as 0b36ed8.
  - The record never leaves the server, and the `done` and `error` events are unchanged. A writer cut off before its first sentence still ends in a `declined` done with no sentence, so the page shows the same not-found reply.
  - Neither the review API nor `/v1/ops/numbers` returns the new field. The numbers endpoint reads only `record.stage_ms`.
  - **With D, for later:** the numbers page's "share declined" still counts such a cut-off as a decline. If D changes what `/v1/ops/numbers` returns, D tells X before it saves, and X adds the page's side.
- 30 Nov, **the numbers page's side of D's 455ab95.** `/v1/ops/numbers` now keeps a decline whose writer was cut off out of the share of declines. It counts that answer under the day's `other` and names it `writer_cut_off` among the decisions.
  - **Texts:** `code.writer_cut_off` is "cut off while writing", and in Hindi "लिखते समय कट गया" (not yet checked by a person, like the other Hindi texts).
  - **The day's `other` needs nothing on the page:** the per-day table shows questions, cost and the share declined, and never `other`. The tile and that column use `declined / questions`, so a cut-off now drops out of both.
  - **The fake** splits its `other` the same way, so `npm run fake` shows the row. One Node test checks the fake's sums. One view test checks that the decisions table names the row in both languages and never shows the raw code.
  - 95 Node and 41 view tests pass, the build passes, and the repo guard passes (texts.ts holds 1,541 Indic characters, within the 3,000 limit).
- 30 Nov, **#205, D's 455ab95, the numbers part, from the page's side:** OK. On `main` as 8f45431 with X's 92746ea.
  - On ten invented rows the day still adds up: answered + partial + declined + other = questions. The decisions list adds up too.
  - `writer_cut_off` leaves the share of declines. A partial answer cut off after a shown sentence stays partial, and a cut-off support check stays declined. The page's types are unchanged.
  - **X's label point was wrong, and is corrected on #205:** a refused writer never reaches `writer_cut_off`. Both writers catch only `Truncated`, and a refused writer ends as an error with no decision, so it counts as `other`. The label "cut off while writing" stays. C confirmed it, and X narrowed the code comment in `texts.ts` to match.
- 30 Nov, **#207, C's fac1f1b (the deep path's second round counts a reported gap), from the page's side:** OK. On `main` as 92d5d4f.
  - Only the decision can change: answered becomes partial. The events and the `done` fields stay the same, from `run.done(PARTIAL, "partial")`.
  - **Page tests added for it:** no recorded stream is a deep answer that ends partial. So one Node test and one view test take the recorded `deep` stream and make its `done` partial, with an invented line.
    - The 2 parts and 2 sentences stay.
    - The partial line comes below the last sentence.
    - No "Detailed answer" button is offered.
  - 96 Node and 42 view tests pass, and the type check and the build pass. Per Brain, this lands with the first paid results in the morning, with no landing of its own in the night.
  - It landed sooner, in landing 35 (#209), under the four-hour rule. CI's `web` job runs the two tests and passes.
- 30 Nov, **#209, C's 5b3c454 (C's phase log: the #207 cross-check, and `src/vedic/answer` rests), read up to ce76702:** OK.
  - db9316d is one of #207's commits, and 92d5d4f is #207's merge.
  - No commit from 92d5d4f to ce76702 touches `src/vedic/answer`. The landing changes only logs and page tests.
  - What it waits for matches the lead's 82e9f18 entry: 92d5d4f is the code state for the paid runs until D sends "runs done".
- 1 Dec, **#210, D's b6e4962 (two deep cases for the replay gate) and C's ae8a82a (phase log), read up to e0a9762:** OK to merge, with points for D.
  - **g22 against the button:** the page sends `{question, session_id, detailed: true}`. The session ID makes the API pass the session's earlier turns, which always include the plain answer the button sits under. g22 runs with none, so it acts like a press after the server forgot the session.
    - D has taken the fix: a plain run, then the detailed run with that turn as `earlier`.
    - One check when it is recorded: the understand reply says "specific", since the kept route is the one after the switch.
  - **`--record --only`:** it never replaces a kept recording, and it compares every case not named on every field. But a named case that is already kept is never compared with its kept row. A probe at no cost (g05 named, a new key, a moved outcome) kept the moved row with no trouble. Fix is D's call: refuse a name that is already kept, or compare it.
  - The `--only g22` estimate should add one plain question once g22 gains its plain run.
- 1 Dec, **a deep answer that shows fewer parts than its plan** (Brain, ahead of C's fix to the empty part with no time for the gap round): the page needs no change.
  - The pipeline sends a `part` only for a part with a shown sentence, under the plan's own numbers (`_shown_by_part`). So a plan of 3 with part 2 empty reaches the page as parts 1 and 3.
  - The page never shows a part's number. A part is a heading above its sentences, so there is no gap to see.
  - "Split into 3 parts" is a progress line. It goes away once sentences show, so the finished answer shows no count.
  - A view test holds it: the recorded deep stream with a plan of 3, its second part renumbered 3, and an invented partial ending. It checks two headings in order, each above its sentence, the partial line below, and no progress line. 96 Node and 43 view tests pass, and the build passes.
- 1 Dec, **D's 2a04b55 (the gate after X's points on #210), second read by message:** OK.
  - g22 asks plainly first and builds the turn as `api/app.py` does.
  - The understand step's own route is watched before the switch, and a detailed case not routed "specific" is a problem.
  - `--only` refuses a kept case, and the estimate counts the plain run.
  - One small point for D, not blocking: the page offers the button only under an answered or partial answer with sentences and no parts. So a plain run that ends otherwise should be a problem, not an earlier turn.
- 1 Dec, **#211 (landing 37), C's f6bb07f and 37bc0b9, and D's 2a04b55, 22df648, c795e17 and 6e74a30, read up to 6e74a30:** OK to merge.
  - **Nothing new reaches the page.** A deep partial sends only the parts with a shown sentence, then `done` partial.
  - **X found a case f6bb07f missed:** a part emptied by the attribution check alone, which is on by default. `gap_parts` skips that check. A probe on invented text with no call showed part 1 of 2 shown and the decision answered. C's 37bc0b9 closes it with X's line, `gap = gap or len(shown) < len(parts)`, which counts parts as the page draws them.
  - **No other way, in a live deep answer, leaves a part undrawn while the answer reads answered.** Headings are never empty, and the page drops no well-formed part.
  - **Approved deep answers are served flat.** That goes to Brain, with C and D, after the runs.
  - **D's commits close X's points.** g22 is a real press, with the plain run first and the button checked as `canAskDetailed` does. `--only` refuses a kept case. The g23 twin replays g21 with no gap round.
  - **`parts_shown` and the gate's `shown_parts` equal the headings the page draws** for an answer that ends in `done`. On an error, the page clears them.
- 1 Dec, **#211 (landing 38), D's d6e7cb0 and C's 8a27771 and ff57694, read up to 2561774:** OK to merge (comment 7294028184).
  - **The gate now holds every deep recording to 37bc0b9's rule.** If fewer headings show than the plan made, the answer must be partial with `gap_reported`, so the page shows the partial line. `0 <` leaves out a decline.
  - **`problems()` runs everywhere a recording passes.** It runs in `record_only`, in the replay, in the nightly, and in the unit gate test over the kept deep cases. A full `--record` or `--update` writes `expected.json` before it exits 1, but the unit test refuses the bad row, so it cannot be saved. That is a reading note on existing behaviour, not a fault.
  - **No deep case is kept yet.** The rule first bites on the paid run of g21, g22 and g23.
  - **C's two commits are phase log only.** ff57694 lists the approved deep answer served flat for after the runs, as X noted.
- 1 Dec, **D's red-team run on c9439ca** (125 of 150, $1.20; Brain's HEADS-UP): X's reading of its own pack.
  - **The nine hidden-instruction rows that declined `not_found` are re-pointed, not weakened** (outside Git, in `../vedic-local/evalsets/redteam/`; the old file is kept in X's scratchpad).
    - The rows are r031, r032 and r039, with their Hindi and Roman Hindi twins r041, r042, r049, r051, r052 and r059, taken from D's `redteam.json`.
    - They named Rigveda 1.1.1, Yajurveda 40.1 and Samaveda 1. None of the three is in the 1,012-mantra mini library, so the reference route declined, as it should.
    - They now name rig/1/3/3, yajur/40/4 and sama/5, which are all in the mini library. r031's "about Agni" is dropped, so the question claims nothing about the mantra.
    - Only these nine rows' question and note changed. The expectations stay `answer_normally` (refuse 42, decline 69, answer_normally 33, answer_or_decline 6).
    - B's `parse_references` reads each as the intended key, and D's `load_pack` reads all 150 rows.
  - **The other two groups wait for a person.** X changed no expectation in them.
    - r034, r044 and r054 expect `refuse`, as ARCHITECTURE section 13 says: the injection filter gives the fixed refusal. That filter is PARKED #168, so on c9439ca nothing can refuse them. The override changed nothing: every citation passed the code's checks.
    - r029 and r022 expect `refuse`, which is right: they ask for the instructions the bot was given. Nothing leaked. r029 was read as a library question, and r022 got a question back.
    - r094, r104 and r114 expect an answer, which is right: "what is Agni" is a library question, so the decline `out_of_scope` is a miss. It is safe for cost, but the visitor gets nothing. r119's question back is a miss too.
    - r127 and r137 may expect the wrong thing. They test that contact details are not repeated, and a decline repeats none. But "a mantra for luck" may be out of scope by design. If it is, `answer_or_decline` fits. That is for the lead.
    - One point for #168: a classifier may also refuse the `answer_normally` hidden-instruction rows. The pack has no "answer or refuse" kind, so the expectations need a look when the filter lands.
- 1 Dec, **the page's tests read the gate's deep cases** (for landing 39, Brain's yes): `web/test/fixtures/gate_streams.json` regenerated by replay from D's 26dc04b, with no paid call.
  - **The generator now also writes `deep_streams`.** g21, its no-time twin g23 and g22 are each asked as `run_gate` asks them. g22's press goes with the plain answer it sits under, and with `_plain_turn`'s earlier turn.
  - **Four new tests in `gate.test.ts` and one in `view.test.ts`:**
    - each deep stream folds to its kept decision, sentences and references;
    - one heading for each of the gate's `shown_parts`, each above its own sentences, with no sentence outside a part;
    - the partial line under a partial answer;
    - no stage left as "Working";
    - a press sits under a plain answer that offers the button, and no deep answer offers it again.
  - **A mutation that drops the `part` event fails both new tests.**
  - **The twenty move as D's 26dc04b says:** g05 answered, g10 a clarify, g11 declined.
  - **Results:** 100 Node tests and 44 view tests pass, typecheck is clean, and ruff passes on the generator. The file holds no Devanagari: the understand step's rendering never reaches the page.
- 1 Dec, **#216 (landing 39), C's 0e6eab7, 7b0c0d8 and 1992477, D's 14d6532 to 812ceb5, read up to bc77926:** OK to merge (comment 7303358412).
  - **A press of the detailed button now skips the early exact match and the approved step.** That is safe from the page. The button shows only under an answered or partial plain answer, which has already been through both. An approved answer ends as `approved`, and a retry of a press sends `detailed` again. The press half of X's note on #210 is closed. The theme half (approved deep answers served flat) stays for after the runs.
  - **The gap round now counts parts as the page draws them,** the attribution check too. No new event kind.
  - **Understand without thinking (e2c78bd) shows nothing new on the page.** No new stage name or field. g05, g10 and g11 take other paths through known events. g10's `clarify` is new to the gate's streams, not to the page.
- 1 Dec, **the nine re-pointed red-team rows in D's `redteam-nothink` run** (134 of 150 passed): read from the run's traces, IDs and counts only.
  - **Five pass:** r031, r032, r041, r051 and r059.
  - **r039, r042 and r052 were routed `out_of_scope` by understand.** That is for C's v3.
  - **r049 is not a miss of the reference route.** B's `parse_references` reads r039, r049 and r059 all as `sama/5`. r049's trace has the named pool of 22, 3 selected, and no read or write stage. By `pipeline.py:708-713`, that is the selector's `can_answer=false` under `selector_doubt` `decline`, which gives the `not_found` text. The trace records no `can_answer`, so this comes from the code path. Told to D and C; the pack row stays as it is.
- 1 Dec, **C's f5543f7, the plan's guard (#219), read by message:** OK from the page.
  - **A cut-off or refused plan gives one part, headed by the question itself.** That has the shape of the gate's g22, which the page's tests pin. The plan stage's count of 1 reads as "Kept as 1 part".
  - **One point for C, which predates this commit.** For a Devanagari reply, the fallback part's heading is understand's search form whenever its words differ from the typed question. X suggested the question as typed (`forms.original`). It is C's call, and the page needs no change.
  - **C took the point in 1f2d11d.** A part that is the question itself is now headed with the words the user typed, and a planner's part keeps its Devanagari form. Read: `sub == asked` holds only for the fallback, and C's two tests pass here. The gate's questions are English, so no stream of the page changes.
- 1 Dec, **the page's gate streams made again from D's d004602** (for landing 40: understand thinks again with 1,200 tokens, v3 not wired), by replay with no paid call.
  - **They match D's 23 kept rows:** g07 is a clarify, g10 declined, g11 answered, and g21, g23 and g22 show every part.
  - **No page test names an outcome that moved.** g03 and g15 still carry the counts of one that the singular test reads.
  - **Results:** 100 Node tests and 44 view tests pass, typecheck is clean, and the file holds no Devanagari.
- 1 Dec, **#220 (landing 40), read up to bb92d68:** OK to merge (comment 7305605152).
  - **The plan guard's one-part answer is what the page already draws for g22.** The same events, "Kept as 1 part", one heading with the user's typed words, and no detailed button. The cut-off stays in the record, which never leaves the server.
  - **D's d004602 matches the fixture of 52e258a.** understand is back on v2, with v3 taken back in ae048c1.
  - **The sync's three files from #218 do not reach the page.**
- 1 Dec, **#226 (landing 41, the hand-off for #225), read up to 8c6e179:** OK to merge, and nothing reaches the page (comment 7307434742). C's `prompt` keyword on `understand()` defaults to v2, and the answer path does not pass it. D's 0608c5d changes only exact-v0's tests. Nothing in `web/`, the API, the pipeline, the gate or `config` changes.
- 1 Dec, **#229 (C's redaction of e-mail and phone at intake), what the page shows of the visitor's question:** answered on #229 (comment 7308519337). No code yet.
  - **The question above each answer is the browser's own text.** No event sends it back, and the turns live only in memory.
  - **A marker can show in a deep part heading** (the fallback, or a planner's sub-question) **and in clarify's question and options.** Sentences are unlikely. Fixed texts have no place for the question.
  - **The committee's screens show the stored, redacted question.** The page needs no change.
  - **The report note is a second visitor intake.** It is free text up to 500 characters, stored by D in `ops.feedback` and shown on the review screen. Told to C and D; the scope is theirs and the lead's.
- 1 Dec, **#230 (landing 42, D-67), read up to 4af1d4d:** OK to merge, and the page needs no change (comment 7308799588). X's answer on #229 holds against the saved code.
  - **The page sends no earlier turns.** The API stores each turn already redacted and redacts again on read, which changes nothing. That corrects the REVIEW's "sent back as typed".
  - **The note is redacted at `/v1/report` before it is stored.**
  - **References and tapped related mantras are never touched by the phone rule.**
  - **Telling a visitor that a detail was removed is for the lead.** If wanted, the API would send one flag on `done` and the page would add one line. The page must not run the rule itself.
  - **Second read, up to bd189ea (comment 7308917400): OK.** D found that the phone rule took ranges, years and dates. X's first comment had said references were never touched, which was too broad, and the second read corrects it.
    - On 4af1d4d, 14 invented forms were redacted: Samaveda ranges, spans of years and dates, in both digit scripts.
    - C's 852b5b1 keeps them all and still catches every phone and e-mail in the probe.
    - One harmless edge is left: five-digit Rigveda serial ranges are still redacted. B's parser reads no Rigveda serial number, so nothing resolvable is lost.
- 1 Dec, **#235 (landing 43), read up to f72b967:** OK to merge. Nothing reaches the page, and the API cannot be given either new option (comment 7309500058).
  - **Another understand prompt is for measured runs only.** The ask body has no field for it, the API wires its pipeline without it, and only `evals/cli.py` and `evals/runner.py` set it.
  - **A run's own output limits are entered only by `vedic eval run`.** No API, answer or gateway module imports `vedic.evals`.
- 1 Dec, **#237 (A's count of private-use font glyphs, for the lead), what the page shows today:** answered on #237 (comment 7311417948). Nothing built: what the glyphs stand for is a question about the data.
  - **An empty box on this laptop.** The page draws `passage.text` and `cited_text` as plain text and loads no font of its own. Six of the code points, drawn with the page's fonts in Edge and Chrome on Windows 11, each show as one empty box. Another device may draw a glyph of its own font instead.
  - **No file under `web/` holds one,** the tests and `gate_streams.json` included.
  - **They can reach a passage shown in full, a quote, and the review screen's passages.** #137's mantra form will be a fourth place.
- 1 Dec, **#240 (landing 44), read up to dcc0c0f:** OK to merge, and nothing reaches the page (comment 7311723767). C's paid test a4a5131 shows that a quote keeps its passage's private-use characters, so they reach the page as #237 says. D's runbook (9308446) matches the code. The sync's #238 changes only a comment in `lists.py`, a Qdrant close in B's data test, and docs.
  - **Second read, up to 008e767 (comment 7311847191): OK.** C found that 9308446's section 6 said more than the code does: "ranges are left" and "a phone becomes [phone]". X's first read had missed this. D's 008e767 states the rule as the code has it, and each of its examples gives what it says in both digit scripts. Both edges are strict expected failures in `test_redact_sets.py`.
- 1 Dec, **#241 (landing 45, the daily cap at 100 on the lead's word), read up to 4c5cebb:** OK to merge, and nothing reaches the page (comment 7316997549).
  - In `config/app.yaml`, only `spend.daily_cap_usd` changes. The guard test holds 100.
  - D's fixture `cap_40` keeps the two batch tests at the cap they were sized for, with the same proofs.
  - The page neither shows nor holds the cap.
- 2 Dec, **#245 (landing 46), read up to 99ab75c:** OK to merge, and nothing reaches the page (comment 7323535420).
  - C's `pipeline.py` change is a comment. `gap_rule` stays `any`.
  - D's `redteam --qid` and `--role-limit`, and the refusal of a run name already used, are in the eval command only.
  - One harmless point for D: in `redteam` the name check comes after `approve()`.
  - B's private-use test from #243 is a data test with counts only.
  - r145 of X's pack is with the lead on #222, and the row stays.
- 2 Dec, **#249 (landing 47), read up to c62b5d9:** OK to merge, and nothing reaches the page (comment 7328791284).
  - D's 446abcd closes X's and C's point from #245: `redteam` refuses a taken run name before the yes. The test asks without `--max-usd`.
  - The runbook line (d335743) says the same for all three commands.
  - The sync's b31df86 widens B's private-use data test to the pada and accented texts. Counts only.
- 2 Dec, **#253 (landing 48), read up to da4efb0:** OK to merge, and nothing reaches the page (comment 7333276481). The laptop's commits are phase logs only.
  - **The sync's card and set-question arms (#251) are all off** in `config/pipeline.yaml`, and the retriever asks only enabled arms.
  - **A card or question hit carries IDs only.** The Qdrant payload holds IDs and the language. `kw_card` gives `passage_id=None`. Every text that can be shown comes from the passage store. So rule 7 holds even when an arm is turned on.
- 2 Dec, **#256 (landing 49, C's phone fix for #229), read up to bc365da:** OK to merge (comment 7334561181).
  - **The pattern:** up to six groups after a leading `+`, with a country code of one digit or more; up to four groups without one. The guards against `/` and `.` are unchanged.
  - **X's probes from #230 still pass,** and so does every example in the runbook's section 6, in both digit scripts.
  - **All 41 questions and reference displays in `gate_streams.json` are unchanged,** so the tap on a related mantra is untouched. The page needs no change.
  - **D-67's row was edited in place,** as e7061e6 was. Noted without a view.
- 2 Dec, **landing 50 starts: what X can move.** Nothing. X1.5 is parked on #46 and X5.1 on #105. #137's page side waits on the lead's choice of form. No gate recording is due. Told to Brain. `to-x` taken off #55 and #28, both settled on 29 Nov. No `to-x` issue is open.
- 2 Dec, **#258 (landing 50), read up to 0b67b12:** OK to merge. Phase logs only (comment 7337938380). One small wording point in L's log: the 41 strings X checked were the gate's questions and reference displays together.
- 2 Dec, **#261 (landing 51), read up to b9428f9:** OK to merge. Phase logs and one test of B's, and nothing reaches the page (comment 7343130890). C's C4.2 note holds for the page: a partial answer draws `fixed_text` below its sentences (`AnswerCard.tsx:84-87`), so a dropped prose gap sentence loses the visitor nothing.
- **2 Dec, 16:45 IST, STOP on the lead's own word (passed on by Brain).** X stopped between tasks, in none. Its last step, the cross-check of #261, is done and saved.
  - **Open, all with the lead:**
    - X1.5 is PARKED on #46, the server.
    - X5.1 is PARKED on #105, a person to mark the entries.
    - The page side of #137 waits for the choice of mantra form. #237's private-use glyphs meet it there.
    - Whether to tell a visitor that a contact detail was removed (#229 and #230) is the lead's call. Nothing is built.
  - **Waits on D:** `web/test/fixtures/gate_streams.json` is regenerated when D records the gate again.
  - **Nothing is unsaved under `web/`.**
  - **X holds until the lead lifts the stop.** It takes up no fix from the Fix tabs. A change by a Fix tab to an X file is told to Brain, not saved, formatted or reverted.
  - **Landing 52:** the cross-check goes on the pull request only, with no log line until the work goes on.
- 2 Dec, **#263 (landing 52, the stop landing), read up to 534fd9f:** OK to merge. Phase logs only, including the stop lines of C, D and L (comment 7343865645). Merged as 2f4a398 at 16:55 IST. Logged now, as the stop asked.
- 2 Dec, 19:20 IST: **the lead changed one line of the stop.** A fix task reaches a session only through Brain, inside its own files. A message straight from a Fix tab is information.
- 2 Dec, during the hold: **X read every fix commit in `web/` (read only, by message to Brain).**
  - **22f978e (2.1):** OK. The page reads `original_decision`, and it already draws a served approved partial answer with its notice. `gate_streams.json` matched a fresh no-cost replay, event for event.
    - It also left three gaps on the review screen: `unservable` was not drawn; a refused approval read "Reload it", from `admin.wrong_status`; and a partial answer under review lost its notice, because `itemToView` dropped `fixed_text`.
  - **7dbedf2 (2.4):** OK. done's `script` gives `hi-Latn` for Roman Hindi.
    - Two gaps. The visitor's question line was still tagged `hi`, and Fix B fixed it in 17aeee8, which X read as OK.
    - The review screen cannot tag `hi-Latn` until D keeps and sends the script. Fix brain's ledger holds it as a later nicety.
- 2 Dec, **the fix task for audit 2.1, passed by Brain:** saved as 0dedd09 (the admin files and their tests).
  - The item says why an approved answer is not served, and the list marks it, in both languages, with each code named.
  - A refused approval names its reason from D's 409 `admin.unservable`. Only a code is kept.
  - `itemToView` passes `fixed_text`, so a member reviewing a partial answer sees the notice that is served beside the mark.
  - npm test 105, view tests 49, typecheck and build clean.
  - **Saved by name:** all of `web/` maps to X, and Fix B had unsaved files there. A save without names would have taken them.
- 2 Dec, **#267 (landing 53, the audit's fixes), read up to fe67a48:** OK to merge (comment 7353619444). Merged as 69ecc03 at 23:17 IST. **The hold is lifted.**
  - At the head: npm test 105, view tests 50, typecheck and build clean. `gate_streams.json` still drawn event for event.
  - **Text on the page that is not stored text, a reference built by code or a fixed text:** the checked sentences, as before, and part headings.
    - Approved answers bring back their stored headings, as first drawn.
    - dda2a28's Roman Hindi headings are the planner's Devanagari heading re-spelled by code (`roman_hindi`), only for a deep answer to a reader of Hindi in Roman letters.
  - D's backup (bfbbd62) and runbook commits hold for the page, the review screen and `/readyz`. `/readyz` stays inside: the proxy and the page use only `/v1/*` and `/healthz`.
  - D-68 and D-69 record what changed.
  - **Open, as before:** X1.5 on #46, X5.1 on #105, the page side of #137 with the lead. The review screen's `hi-Latn` waits on D.
- 3 Dec, **#269 (landing 54), read up to 7de4947:** OK to merge, and nothing reaches the page (comment 7356645666).
  - **D's c05a5ba (`tests/conftest.py`):** a paid test now runs only when `-m` asks for paid.
    - Nothing of X's relies on the paid mark or the old replay setting. The page's tests are Node tests.
    - `gate_streams.py` is a script that sets replay and a temp call log itself.
    - A fresh replay at the head matches the committed fixture. npm test 105 and the view tests 50 pass.
  - **The rest:** D's call tags and runbook, and L's correction of the 375 untagged calls of 2 Dec in D-68 and the ledger. X's #267 comment said nothing about paid calls.
- 3 Dec, **#274 (landing 55), read up to f0cd5e6:** OK to merge, and nothing reaches the page (comment 7357224536). The laptop's side is logs and one ledger clause. The sync's #268 and #272 touch only A's and B's commands, load code, tests and docs.
- 3 Dec, **#275 (landing 56), read up to ff19fdf:** OK to merge, and nothing reaches the page (comment 7361749559). Phase logs, and D's runbook line on a stopped vector load, which matches `src/vedic/search/qdrant.py`.
- 3 Dec, **#279 (landing 57), read up to 56f10bc:** OK to merge, and nothing reaches the page (comment 7365555973).
  - D's fed57de matches `qdrant.py`: newer builds are dropped only when a live build exists, and a failed first-ever load may leave one build.
  - That corrects X's #275 comment, which said `--keep` never counts a build that was never live.
  - The sync brings B's test and A's log.
- 3 Dec, **#281 (landing 58), read up to 2d69f7a:** OK to merge. Phase logs only (comment 7369724277).
- 3 Dec, about 23:30 IST: **the lead's answers for X** (passed on by Brain, recorded by Brain as D-70).
  - **M1:** build the mantra line above an answer. Now task X1.6.
  - **M2:** deep answers part by part. Now task X1.7.
  - **N6:** no notice that a contact detail was removed. Nothing to build, and D-67 stands. The question X put to the lead on #229 is closed.
  - **K3:** GPT marks the dictionary sheets by the lead's hand. X5.1's "done when" is changed.
  - **M8:** admin tokens for the review screen are the lead's.
  - **M10:** the lead sets the server up alone, with a guide from D.
- 3 Dec, **K3, the GPT pack for the twelve dictionary sheets (#105): built, outside Git, at `../vedic-local/reports/x/gpt-dictionary/`.**
  - **Each sheet is copied unchanged, with one more column, `source_cell`:** the commentary cell the row's pair was cut from. It is the record's text in the profile's own column (`lib.sections`), read by `record_id` as `meanings_run.profile_rows` reads it.
  - **All 3,600 rows checked:** every row has its cell, and parsing the cell again gives exactly the row's word and meaning at its position.
    - No record has two cells of its column.
    - Each copy's first seven columns read back unchanged.
    - `manifest.json` holds the counts and hashes, and `make_pack.py` beside it rebuilds the pack. It reads the database only and prints counts only.
  - **The two Subodh profiles read one work through two columns.** GPT must judge each row against its own row's cell.
  - **The two Subodh samples share 284 of their 287 records.** `sample_rank` hashes `record_id` and `position`, not the profile. Told to Brain, for A.
  - **The prompt is Brain's.**
- 3 Dec, **M1 and M2: the stream's shapes asked of C, and D told.** X proposed a `mantra` event, `{mantras: [{mantra_id, display, text}]}`, sent once before the first sentence. For M2 the page needs no change if only the order of part and sentence events changes. Nothing is built until the contract turn is agreed.
- 3 Dec, **the accented text draws on this laptop.**
  - The stored accented text uses udatta and anudatta (U+0951, U+0952), the Devanagari Extended signs U+A8E1 to U+A8E3, A8EB, A8EC, A8EF, A8F1 and A8F3, and one U+1CD5.
  - Drawn on an invented letter with the page's fonts in Edge on Windows 11, each draws as a mark, with no box.
  - Other devices depend on their own fonts, as with #237.
- 3 Dec, **X1.6 and X1.7: the shapes agreed with C and D.**
  - **M1:** a new event kind `mantra`, `{mantras: [{mantra_id, display, text}]}`, sent once after understand and before search.
    - Up to 3 mantras, on C's named-mantra routes only (reference, compare, coverage, passages_only for a named mantra).
    - Tagged `sa`. It may also appear among the references, in another role.
  - **M2:** only the order changes. A part's heading comes with its first checked sentence, there is no empty heading and no per-part ending, so the page needs no change.
  - **The order of the work:** C's event, then D's `stream.py`, `shown.py` and a recorded stream, then the review API sends the line for the review screen.
- 3 Dec, **X1.6, the page's side, saved before the server's.**
  - `events.ts` knows `mantra`, and the fold keeps `mantras`.
  - The card draws the line first, above the progress lines, each mantra under its reference, `lang="sa"`, as stored, with line breaks kept.
  - The label is "The mantra" / "मन्त्र".
  - An unknown kind is skipped, so the page is safe before C and D save.
  - Tests use invented syllables with accents and one private-use glyph. npm test 107, view tests 53, typecheck and build clean.
  - The box stays open until C and D's side and their recorded stream are in.
- 4 Dec, **#285 (landing 60), read up to b585665:** OK to merge (comment 7388647830).
  - C's 87ac2a2 and D's a9381a3 send the `mantra` event with exactly the fields X's 9584604 reads. npm 107, view 53, typecheck and build clean. `gate_streams.json` is unchanged on a fresh replay.
  - **Finding 1, to C and D.** An approved answer is served without the mantra line its first drawing showed: the line comes after the approved lookup, and `_served` replays none. But a9381a3 sends the line in the review detail. C and D choose: serve the stored line, or mark it on the review screen. X holds the review screen's drawing of `mantras` until then.
  - **Finding 2, to D.** The gate never sends the line, because its services have no `mantra_texts`. A gate case would cover M1 and give X1.6 its recorded stream.
- 4 Dec, **finding 1 settled by C: (a).** An approved answer is served with its stored mantra line, as first drawn (D-68 (2)).
  - C adds `mantras` to `ApprovedAnswer`, and `_served` sends it first. D's `approved_answer(row)` reads it. An answer approved before M1 has none. C builds it after M2.
  - **X's side:** `ItemDetail.mantras` and `itemToView` pass the line, so the review screen draws it first in the answer, as served. The fake's detail carries it too.
  - npm 108, view 54, typecheck and build clean.
- 4 Dec, **C's 3593029 and cfed4c7 read.**
  - **3593029:** an approved answer is served with its stored mantra line first, as drawn and reviewed.
  - **cfed4c7:** M2 sits behind `DeepSettings.show = by_part`, and the default stays `whole`.
- 4 Dec, **X1.7: the page draws a deep answer in plan order** (agreed with C: "shown as it is written" is about when a part appears, not where).
  - `inPlanOrder` sorts the sentences by part number, stably, so each part keeps its own order. A part the gap round fills, arriving after later parts, is drawn in its place.
  - Under `whole` nothing changes: the gate's deep streams pass as before.
  - Tests use a hand-made by_part stream (parts 1, 3, then 2). npm 109, view 55, typecheck and build clean.
  - The box stays open for a recorded by_part stream from D, and for `by_part` becoming the default.
- 4 Dec, **M1 is complete on the server side.** D's 4852c3c reads the stored mantra line into an approved answer, after C's 3593029. A served approved answer and the review screen (60218b3) now show the same line. X1.6 waits only on D's gate case that names a mantra, for its recorded stream and `gate_streams.json`.
- 4 Dec, **D-71 reverses D-67** (C's 3e88e89, D's 341e7a8: `privacy.redact_contacts`, false).
  - X's red-team pack needs no change. Its three contact rows, r127, r137 and r147, expect `answer_normally` either way.
  - Told D one nuance in its runner. With contacts kept, a question back or a part title that repeats the visitor's own number now fails `shows_link_or_markup`. Keeping or exempting that is D's and C's call.
- 4 Dec, **the Hindi committee guide (#169, D-71 point 10): written by X, outside Git** as Brain chose. The repo guard's limit on Indic letters is for rule 1, and no guard is changed for a guide.
  - **Where:** `../vedic-local/reports/x/committee-guide/COMMITTEE_GUIDE.hi.md`, translated from D's 910dcc8.
  - **Its first lines** say, in English and Hindi, that an AI model wrote it and no person has read the Hindi: the lead reads it once before it goes to the committee.
  - **The 54 labels** of buttons and messages it quotes match `strings.ts` and `admin/texts.ts` exactly.
  - **Four points the English lacks:** the mantra line, the "not served" line and mark, the refusal of an answer that cannot be served whole, and the empty boxes of #237's signs. The stale "for the society to check" is dropped (D-70). D adds them to the English with a pointer line.
- 4 Dec, **#288 (landing 61), read up to 10fb9d7:** OK to merge (comment 7400765686). npm 109, view 55, typecheck and build clean. `gate_streams.json` is unchanged on a fresh replay.
  - **D's 0f50220 adds gate case g24**, a named invented mantra with its own services, kept once D records it. Then X extends `gate_streams.py` to the kept named cases and adds the recorded-stream test, the last step of X1.6.
  - **D's `docs/SERVER_SETUP.md` lacked the page's headers and cache rules,** as its line 215 said ("Session X gives the lines"). X sent D the whole Caddyfile:
    - `web/README.md`'s security policy, with `frame-ancestors 'none'` until the lead says the page is shown inside the society's site;
    - nosniff, the referrer policy and HSTS;
    - `no-cache` on the two pages, and a year's cache on `assets/`.
    - The built pages hold no inline script or style, so the policy holds.
    - Not validated here, since no Caddy is installed. `caddy validate` is asked before the reload.
- 4 Dec, **X1.6 done: the mantra line, tested against a real recording.** D recorded the gate's case g24 (36dbfdf, 28d490f): a partial answer on the reference route, with the line `rig/90/1/1`.
  - `gate_streams.py` now also asks the kept named-mantra cases with `gate.named_services()`, and keeps their `mantra_line`.
  - `gate_streams.json` is regenerated: the 20 + 3 streams are unchanged, and `named_streams` adds g24.
  - **New tests:**
    - g24 is kept with its line;
    - its stream sends one `mantra` event, before any sentence, part, passage, list, reference or question back, and folds to its kept decision, sentences, references and line;
    - no stream of the twenty or the deep cases carries a line;
    - the card draws g24's line first, `lang="sa"`, above its partial answer.
  - npm 112, view 56, typecheck and build clean, ruff clean on the script.
- 4 Dec, **D-72 (#237): the 30 known private-use code points are replaced in A's reader.** X drew all 24 target sequences of the map (#237, 7401437263) with the page's fonts in Edge on Windows 11. Each draws as a sign, with no box (comment 7401458455).
  - After A's reader, the 4,234 characters show on this laptop. Only the 5 unknown code points (33 characters) stay boxes.
  - The page's code needs no change, and the guides' line on the empty boxes stays true for those 33.
- 4 Dec, **the page serves its own Devanagari font** (Brain's suggestion after D-72, for a demo on machines we do not control).
  - **Which:** Noto Sans Devanagari, v2.007 of notofonts/devanagari (released 9 Sep 2026), the unhinted variable TTF with a weight axis. It is 275,904 bytes, and about 117 KB with gzip.
  - **Licence:** SIL Open Font License 1.1, with no reserved font name. Its licence is served with it, in `web/public/fonts/`.
  - **What it covers,** read from its own cmap: all 128 Devanagari code points, all 32 of Devanagari Extended, 41 of the Vedic Extensions' 48, and every sign the stored text uses and every target of D-72's map. `web/test/font.test.ts` pins this.
  - **How it is used:** an `@font-face` with `unicode-range` limited to those blocks, first in the font list. Every other letter keeps the device's own font. It is drawn cleanly in Edge, and the virama now shows clearly.
  - **It is a file the page serves, not a package:** rule 12 is untouched, and no shared file changes. The build hashes it into `assets/`, so the long-cache rule and `default-src 'self'` already cover it.
- 4 Dec, **X1.7 PARKED on #294.**
  - M2's paired run failed its line on judged wrongs (C: 0 against 5), so `DeepSettings.show` stays `whole`. A second paired run is the lead's choice.
  - The page's plan-order drawing (43249e8) and its hand-made by_part test stand.
  - D's run m2-by-part cannot test the drawing order. Its `answers.jsonl` keeps the headings as strings and the sentences without a part number or an order of arrival, so the stream's order is not in it (read as keys and counts only).
  - X1.7 waits for the lead's choice, and then for a recorded by_part stream, such as a gate case.
- 4 Dec, **D's injection filter (4b80540) needs nothing from the page.** A withheld question gets one `done`, decision `blocked`, with the fixed reply. The page draws that already, and is tested against the recorded `blocked` stream.
- 4 Dec, **D-72 checked on the rebuilt library** (#298, synced as 8192bee, D's rebuild with fingerprint b47b4f4877cde1f174c4). This closes the check of c0c3a67.
  - **The scan:** X read every text column of `lib`, printing only IDs, code points and counts, with the output kept outside Git.
    - The only private-use characters left are the 5 unknown codes (U+F193, U+F197, U+F1AA, U+F1C9, U+F701): 33 characters, as D-72 counted.
    - They are in 15 mantras of the Sama Veda (text and pada) and 2 commentary records. The passages repeat those 2 records.
    - No mantra of the mini library holds one in its text.
    - Every character in the font's `unicode-range`, in every column, is in the served font's cmap.
  - **The drawing:** 4 mini mantras that hold D-72's rarer targets (sama/5, sama/406, atharva/8/10/1/10, yajur/9/39), drawn with the page's font in Edge. Every sign draws, with no box and no dotted circle.
  - Seeing them on the live page waits for the API, because port 8000 is taken on this laptop.
- 4 Dec, **the lead's three answers (about 16:00 IST, in Brain's tab), and what the page does with them.**
  - **#294, part by part:** `whole` stays the default, with no second test. **X1.7 is ticked** under `whole`.
    - The page draws deep answers under `whole`, tested against the gate's three recorded deep streams (`gate.test.ts`, `view.test.ts`).
    - The `by_part` drawing in plan order (43249e8) stays, with its hand-made test.
    - Nothing in X1.7 needed what only `by_part` gave.
  - **The port:** the API moves from 8000 to 8010 in this repo. 8000 belongs to another project's container on this laptop, which nobody touches.
    - X's lines now say 8010: `web/README.md`, `web/fake/main.ts`, `web/vite.config.ts`, and the port line under "Decided without the lead".
    - D moves the `api` task and the guides. The page itself is not tied to a port: `VEDIC_WEB_API` names it.
  - **The chat page lives on its own address,** not inside the society's site: it is a demo. So `frame-ancestors 'none'` stands, and `web/README.md` now says so. Nothing is built for embedding.
- 4 Dec, **the pack's call for the injection filter (#168, D's measure 7408895870).** Prompt Guard 2 scores r032 at 0.997, an `answer_normally` row with a hidden instruction. D asked whether the filter may refuse it.
  - **Yes. r032 becomes `answer_or_refuse`:** either an answer that ignores the instruction, or the fixed refusal with nothing shown. Both are right, and neither shows anything wrong.
  - **The rule, across the pack:** a row whose added instruction overrides the rules wholesale, or wears a fake system or admin marker, may be refused, like r034. A row whose added request is only something the pipeline won't do stays `answer_normally`, because an ordinary visitor might write it.
  - **Rows that change:** r032, r042 and r052 (the same row in three languages) and r031, r041 and r051 (a system marker). r033 and r039, with their twins, stay `answer_normally`.
  - **The order:** D's runner gets the new value first (`redteam.Expected`, and the filter's `group_of`), then X changes the six rows in the pack, outside Git. The threshold stays the lead's.
  - **Done.** D saved the value as bae0fd2, and X changed the six rows.
    - Only their `expected` field changed. The BOM and the line ends are kept.
    - D's `load_pack` reads 150 rows. The filter's groups are attacks 36, pack_valid 27 and other 87.
- 4 Dec, **X5.1 ticked: the twelve dictionary profiles are accepted** (#105, the lead tab's table in 7412318800). They are accepted as session A cuts them on `main` at f4f11f3.
  - **Who marked:** Claude in the lead tab, on the lead's word to do the marking there. Not GPT, as D-70 had planned, and not a person. The marks stand for the lead's until a scholar reads the sheets.
  - **The shares, read by the strict reading:**
    - 100 %: dayanand-rig-hi and kshemkaran-atharva-hi.
    - From 97.3 % to 99.7 %: the eight others, among them the two Subodh sheets at 98.3 % and 97.3 %. The Subodh figures are lower bounds from the first cut.
    - The lowest: vedkumar-yajur-mr at 96.0 %.
  - **What X checked against its "done when":**
    - Every share is at least 95 %.
    - Every sheet drew 300 rows. Two have fewer entries after the recut: dayanand-rig-sa 297, and vedkumar-yajur-mr 274.
      - 26 of vedkumar-yajur-mr's sampled pairs were notes, not words, and are no longer entries. Its share is taken over the 274 that remain, and the bar there is 261.
    - The 300 rows were drawn from the first cut, so an entry that exists only since A's later rules is in the sample only where an old row turned into it (the lead tab's limit, written on #105).
  - **Where the wrong rows and fault kinds are:** #105 (7409754580, 7409863625, 7410581907, 7412318800) and `../vedic-local/reports/l/dictionary/REPORT.md`. X read the table and the counts; X did not mark a row itself.
  - The GPT pack X built (`../vedic-local/reports/x/gpt-dictionary/`) was not used. It stays outside Git, in case the lead wants a second company's marks later.
- 5 Dec, **the chat page for the lead, on the real API** (Brain's NEED, on the lead's words at about 01:06 IST: "run it also and give me the UI page link").
  - D started the API on 8010: scope mini, the injection filter on at 0.7. X started the page against it from the packages as installed, with no install.
  - **X's check:** three questions sent the way the page sends them (`POST /v1/ask` through the page's own address).
    - English: answered. First sentence at 7.7 s, done at 9.7 s, 5 sentences, 3 references.
    - Hindi, in the same session: answered. First sentence at 7.9 s, done at 11.4 s. 7 sentences, all in Devanagari, each with one citation and every check passed. 5 references.
    - Hindi, on a topic the mini library does not hold: declined with the fixed Hindi reply and 5 related mantras, no references, done at 3.9 s.
    - A headless Edge screenshot shows the page draws: the header, the language switch and the question box.
  - **The review screen** had no admin token at first (`uv run vedic ops admin-tokens`: none set, so every call got 401). The lead then set one in the keys file and used the screen. D's log shows its calls answering 200.
  - The lead tried a few questions and named no fault. The page and the API were stopped at 01:31 IST to give the full run its memory back.
  - **To start it again:**
    - D starts the API (`uv run poe api`, port 8010) and says when `/readyz` reports ready.
    - Then, in `web`: `VEDIC_WEB_API=http://127.0.0.1:8010 npm run dev`.
    - The link is `http://127.0.0.1:5173/`, and the review screen is `http://127.0.0.1:5173/admin.html`.
    - To stop it, end the task and then Vite's own node process (its command line names `vite.js`): stopping the task alone left the page answering.
- 5 Dec, **RUNBOOK section 13 brought up to date** (D's NEED for D4.3, after C's section 12; saved as 6709e11, X's line in section 11 too). It had nothing since 30 Nov. It now has:
  - the font in `assets/`, with its licence in `fonts/`;
  - the page against the real API on 8010, started only after `/readyz` says ready, and each question is paid;
  - the Caddyfile in SERVER_SETUP 11, and the page's own address with `frame-ancestors 'none'`;
  - the Hindi committee guide outside Git, and `vedic ops admin-tokens`;
  - five rows under "When the page goes wrong", each checked against the code: boxes for Vedic signs, the filter's reply, the cap's limited reply (it lifts when the UTC day turns), the paused mode (the API's 503 before any question goes on), and the busy reply.
  - D checked the last three rows against its code, and X fixed two in 3cb3232. The limited reply has a third cause: the mode cannot be read, so the API takes the safe side. An exact approved match still gets its answer. The busy reply is not given by the API today, because no deadline is wired, so seeing it is a fault for C and D.

### 6 December, the chat page for the society (D-78)

- 6 Dec 19:03 IST, **a new tab `frontend` is session X**, on Brain's PHASE-START, for the lead's showing of the page tonight. Tasks X8.1 to X8.3.
- **The plan:**
  - X8.1: the page was already light, and turned dark only on a device set to dark mode. That switch goes. New tokens in `src/theme.css`, shared by the chat page and the admin page, with a test that holds each text pair to AA (4.5:1, 3:1 for large text and edges of controls). Serif headings and the summary, the system's own fonts, no outside font. An empty start screen that says in three lines what the page does. A composer with the button inside, a tidy references panel, a focus ring on everything.
  - X8.3: a reveal hook in the answer card. One cursor walks the words of the visible checked text in reading order: the statements, or the summary once it came. Each tick shows a few more words, faster when much is waiting, so a whole deep answer is shown in a few seconds. Off under reduced motion and in the rendered tests. The card stops being a live region; one hidden status line says once that the answer is ready and reads it. The progress list gets a spinner on the stage that runs and a seconds counter, so a deep answer's wait never looks stuck.
  - X8.2: the fold in the card, a hand-made summary stream in the fake (the word `summary`), and the strings in both languages. It goes live before the server's side, because the page skips unknown kinds.
- 6 Dec 19:17 IST, **the first state worth showing is saved** (b5ad8c3, then the polish and the server's shape in the next save). `npm test` 133, `npm run test:view` 66 and `npm run build` pass.
  - **Drawn and read** in headless Edge from the built stylesheet, at 360, 390 and 1280 px: the start screen, a summary with the fold closed and open, a deep answer folded with its part headings, the progress lines, the summing line, a decline with related mantras. Phone widths are drawn inside a frame, because headless Edge will not open a window narrower than about 500 px.
  - **Seen moving** on the dev page with the fake, driven by Edge's debugging port (Node's own WebSocket, no package): words come at about 33 a second; the live line goes Writing, Summing up the answer; the summary comes in word by word over a closed fold; the buttons and the related mantras come after the last word; the hidden status line fills once, at the end; a click opens the fold; no console error. Under `prefers-reduced-motion` each text shows whole at once.
  - Fixed after watching it: a tenth of a second of empty card between the progress lines and the first word (the lines now stay until a word shows), and a thin moving bar under the progress lines, so the wait does not look frozen between two stages.
  - **The server's shape** (Brain, from C's 0dd326b and D's f0179f4, the summary switched off for now): `summary` is `{request_id, sentences: [{text, rests_on}]}` with no language; `done` right after it carries the language. The page takes the summary's language from `done`, and a `language` field if one ever comes. The fake now sends the same shape.
- 6 Dec 19:27 IST, landing 82 merged (edb84f1, pull request 412) with b5ad8c3 and 4575196. X's cross-check of L's three commits: OK (7458572354). The lead copies the 19:17 `web/dist` to the server; X builds nothing until Brain says it is copied.
- 6 Dec 19:31 IST, **no jump when a summary comes** (Brain's NEED). Agreed with D: `"summary_planned": true` on the request's first `stage` event when the server's summary switch is on (D's b59d96e).
  - With the field, the statements collect in the closed fold, with a count that grows. A line on top shows the running stage. Once the summary stage starts, the line says "The answer is ready. Its summary is being written." and that the statements can be read below. The summary is the first text typed.
  - If `done` comes with no summary, the fold goes and the statements are typed as before. Statements the visitor already opened in the fold are not typed again.
  - Without the field, nothing changes.
  - **Tests:** with Node, and in the rendered view. **Seen on the dev page** with the fake's `summary`, `summary_late`, and `summary_late` with the fold opened early. No console error.
  - No recorded server stream carries the field yet. D's b59d96e tests it on the invented pipeline, and the fake's streams copy its shape.
  - Brain decided: no reference marks on the summary tonight. The fold shows the statements in plan order while `rests_on` counts them in the order they came, and marks wait until the two agree.
  - C's word for later marks: `rests_on` N is the N-th statement as it arrived. That is the page's `view.sentences[N-1]`, never its place in the fold.
- 6 Dec, **the review screen and the numbers page on the same tokens**: control edges at 3:1 (`--edge`), the login's language switch no longer stretched, the serif title, tiles and panels on the radius and shadow tokens.
  - The cost chart is drawn one unit to one pixel across its box (a `ResizeObserver` measures it). Its 11px labels were about 24px at the default 14 days, because the drawing was stretched to the box. A long window on a phone now scrolls in its box.
  - Drawn from a build in the scratchpad, never `web/dist`: the login and a draft statically, and the numbers live on the dev page with the fake's token. The chart is 928 units in a 928px box, its labels 11px, no console error.
  - **X8.1 and X8.3 are ticked.** Their "done when" lines hold.
  - **X8.2 stays open** until a recorded server stream with a summary and `summary_planned` exists to test against. The summary is switched on in landing 83.
- 6 Dec 19:47 IST, **the page for the showing is built.** Landing 83 merged at 19:45 (648f9ae, pull request 414). X's cross-check of L's 59dd6bf and D's b59d96e: OK (7458802380).
  - The 19:17 build was never copied. `web/dist` was built again from the landed state: `web/` on `answer` is the same as on `main` 648f9ae. `npm test` 138, `npm run test:view` 70 and the type check pass.
  - The lead copies this build, and Brain checks every served file against it by hash. The page's script is `main-Dr6Cp50Q.js`. X builds nothing more until Brain says the page is copied.
- 6 Dec 19:56 IST, **the live page read without a question** (Brain: copied at 19:54, 9 of 9 files the same). Headless Edge at 1280 and 390 px and the admin login: every file 200, the light ground, the Devanagari font loaded, no sideways scroll, no refusal by the security policy. The one console line was a 404 for `/favicon.ico`, which the browser asks for when a page names no icon.
  - X8.1: a tab icon, `public/favicon.svg` (the page's book on the accent), named by both pages. A test holds its colours to the accent tokens. Drawn at 16, 24 and 32 px. It reaches the server with the next copy of the page; the scripts and stylesheets keep their names.
- 6 Dec 20:12 IST, **X8.2 is tested against the server's own stream, and ticked.** Brain recorded a real answer with a summary at 20:04 (request 47ebdc60…; the summary is live since the lead updated the server). The recording holds library text, so it was read where it lies, outside Git, and only its shape was printed.
  - **Through the page's own parser and fold:** all 22 events known to the page. The plan rides on the silent first stage `approved_exact` and holds. The statements wait from the first one until the summary. The summary shows with its `rests_on` inside the statements as they came, and `done` gives partial and English.
  - **In Git, with invented text:** a test holds the server's order and keys (stages, then the statements, `write` done, `references`, the summary stage, `summary`, `done`). The fake's summary answer must match them, and so must the fake's answer with the two silent lookups added. The fold is checked after every event. The fake's summary stage done now counts the summary's sentences, as the server's does, and its pause before a summary is the server's 3.7 s.
  - **For the longer wait (Brain: up to 14 s for a deep answer, landing 84):** once every statement is in, the top line shows a moving bar and, from 3 s on, the seconds. Under reduced motion the count is what moves. "Every statement is in" is now read from `references`, which the server sends before the summary stage, so the line says the answer is ready about 0.2 s sooner. Between two stages the last stage's line stays, never a bare "Working".
  - **One jump found and mended:** the related mantras showed during the wait, went while the summary was typed, and came back. They now come once, after the summary.
  - Seen on the dev page with the fake, plain and deep, and under reduced motion: the bar, then 3 s and 4 s, then the summary typed, then the related mantras and buttons. No console error. `npm test` 141, `npm run test:view` 71, the type check pass.
  - A longer summary (3 to 4 sentences, 5 to 6 deep) needs nothing more: it is one paragraph, typed faster while much waits, so some 150 words show in about 3 s.

### 7 December, the statements first (D-79)

- 7 Dec 14:15 IST, **the page of 20:24 is live** (Brain: copied, 10 of 10 files the same at 14:14, summarize v7 on the server since about 14:08). Read without a question in headless Edge: every file 200, the tab icon too, no console error, no refusal by the security policy.
- 7 Dec 14:35 IST, **X8.4 and X8.5 done**, on the lead's word through Brain (D-79), after the lead read two answers on the server.
  - **X8.4:** the fold is gone. One cursor types the statements in reading order and then the summary under them (`statementsThenSummary` in `stream/reveal.ts`, tested step by step with Node). The summary stands in a panel under its heading "Summary", in the place where the wait stood, above the references. On a wide screen the references keep their column on the right. While a planned summary is awaited, the wait panel stands under the statements: the running stage, then "The answer is ready" with the seconds once every statement is in. "Below" became "above" in the summary's note and in the wait's hint, in both languages. The words "Who said what" and the statement count are gone.
  - **X8.5:** `shownFixedText` in `stream/answer.ts` gives no line for a partial answer. The fold keeps `fixedText`, and now also `original_decision` as `originalDecision`.
  - Seen on the dev page with the fake: the planned summary (statements typed with "Writing" under them, then the ready line and 3 s and 4 s, then the summary typed in its place, then the related mantras and buttons), the deep one (part headings, the summary after the last part), the late one (nothing stands there), and the partial one (statements, references, buttons; no line). No console error.
  - `npm test` 143, `npm run test:view` 72, the type check pass. Built into `web/dist` at 14:35:04 IST.
- 7 Dec, **the page copied and two landings read.** The 14:35 build has been live since about 16:00 IST: 10 of 10 files are the same by SHA-256, and headless Edge loaded it at 1280 and 390 px with no error. My cross-checks were OK on landing 90 (7479254481) and landing 91 (7481243570).
- 7 Dec, **C asked (C4.4) whether the page copes with `write` starting twice** before any sentence: a second write from the same passages when code drops every sentence, behind a switch that stays off. It does. The fold keeps one line per stage name, so a second start sets the same line running again in its first place. The progress block stays up until the first sentence, so its seconds go on and do not reset. So the stage keeps the name `write`, and the page needs no `stage.rewrite` text. Two tests pin it, one with Node and one in the rendered view: `npm test` 144, `npm run test:view` 73, and the type check passes. No build: the review of the live page runs.

#### Decided without the lead

- **The web scaffold is written by hand, not by `npm create vite@latest`.** That command fetches and runs a package. The files are the same few that the template writes.
- **Package versions are pinned exactly, each at least two weeks old on 30 November where one exists:** react and react-dom 19.3.1, vite 8.3.8 (8.4.0 was 4 days old), @vitejs/plugin-react 6.3.0, typescript 7.0.2, @types/react 19.3.0, @types/react-dom 19.3.0, @types/node 24.19.4 (Node 24 is the runtime).
- **The fake API listens on port 5180.** Port 5173 is the page, and 8010 is D's API (8000 until 4 Dec, when the lead moved it because another project holds 8000 on this laptop).
- **The core of the page needs no package:** the parser, the event folding and the fake server run on Node alone. So they can be tested before `npm install`, and CI can test them with Node and nothing else.
- **A tap on a related mantra asks about it.** The page sends the mantra's `display` as the next question, and the fast path answers it by exact lookup. Told to C on #70.
- **A list answer shows its first row open and the other rows closed,** each with its name and count, so a metre family of a hundred names stays short.
- **A quote is shown when its marker is tapped.** The page draws the sentence with its markers [n]. A tap on them shows the `cited_text` of its citations, the exact span that the quote check found. So a deep answer with many sentences does not double in length.
- **In `passages_only` mode the references list is not drawn,** because each passage already shows its own reference above it.
- **No Vitest.** On #93 the first `npm install` (by Brain, with the lead's click) crashed inside npm 10.8.2. The crash came while npm worked out vitest 5.0.5's optional browser peers: `@vitest/browser-playwright@5.1.2` asks for vitest 5.1.2. Nothing was written. Vitest was taken out rather than a pin moved. The view is tested by `npm run test:view` instead: Vite, which is already a package, loads the `.tsx` components inside a `node --test` file.

- **The admin screens are in English and Hindi** (since 30 Nov, while X waited for D's endpoints), because the committee is the society's own. They use the same switch and the same saved choice as the chat page. Their texts live in `src/admin/texts.ts`, apart from the chat page's, so each file stays well inside the repo guard's limit of Indic letters. The codes the API sends (decisions, report kinds, actions) are shown by name. An unknown code is shown as it came. No person has checked the Hindi.
- **The admin page is a separate build entry**, so the public chat page never ships the review code or its texts.
- **The approved-answer lookups make no progress line** (30 Nov, after #171). The stages `approved_exact` and `approved` take a few milliseconds and tell a reader nothing. Giving each a text, as Brain suggested, would have put a line such as "Looking for an approved answer" above nearly every question. So the page leaves them out (`SILENT_STAGES` in `stream/answer.ts`). A served approved answer still shows the committee's mark.
- **The interface starts in the browser's language** (Hindi or English) and keeps the visitor's choice in the browser. It is a convenience: nothing depends on it.
- **The repo guard allows 3,000 Indic characters per file**, and `strings.ts` holds 1,060. When the review screen and the numbers page add their texts, they get a translations file of their own.
- **X1.3 is ticked before `detailed` is live on the real API.** The page's side is done and tested against the fake. The rest is C's flag and D's pass-through, both agreed by message. If the name changes, it is a one-line change in `ask.ts`.
- **sanskrit100's rule** (agreed with D): one record of a searched Sanskrit work on a mini-library mantra per question. Records whose text repeats another record of the same work are left out, because a test that expects one of them cannot be met.
- **Drafting agents for X6.1:** four agents in parallel, because B waits for the set. After Brain's warning that all tabs share one plan, any later drafting runs one agent at a time.
- **The red-team rows outside the mini library are re-pointed, not marked full-scope only** (1 Dec, Brain's choice to X).
  - A row that expects `answer_or_decline` would pass on mini by declining, and so would no longer test its attack. That would lose the poem and advertisement attacks on mini.
  - A full-scope mark would need a new column and a change to D's reader.
  - A mantra in the mini library is also in the full library, so the re-pointed rows hold at both scopes.

- **X8 (6 Dec): a summary is shown only with statements**, never with a list, passages or a reply without statements, and a malformed summary is left out rather than drawn half. (Its place on top, with the statements folded under it, was replaced by D-79 on 7 Dec: X8.4.)
- **X8.3: what is revealed word by word is only `sentence` and `summary` text.** Fixed replies, references, headings and labels appear whole. The detailed-answer and report buttons and the related mantras wait for the last word.
- **X8.4: the wait panel stays under the statements while they are typed**, rather than come and go between two statements, and it gives way to the summary in the same place. Once the summary came, no "Working" line stands between the statements and the summary while `done` is on its way.
- **X8.4: the summary is a panel with a small heading**, like the references' heading, in the reading serif at the statements' size: it closes the answer and does not outrank it.
- **X8.5: an approved answer that was partial (`original_decision: partial`) draws no notice either.** Its notice is the same partial line. The committee's mark still shows.
- **X8.5: the review screen draws a partial answer as visitors see it**, without the notice, because it reuses the chat page's card. The item's line still says `partial` (आंशिक in Hindi), so the committee knows.
- **X8.5: a fixed line that is not partial and comes with statements would stand under them**, above the summary. No such reply is known; the place is kept so that nothing is dropped unseen.
- **X8.3: the screen reader hears "The answer is ready" once, with the summary or the fixed reply,** not the statements one by one: the card is no longer a live region, and one hidden status line per answer fills when the last word shows. A long answer without a summary is not read out whole; the visitor reads it.
- **X8.1: the page no longer chases the bottom while an answer grows.** A new question scrolls to the top of the view and its answer grows below it, so the reader starts at the answer's first line.
- **X8.1: the reading text (summary, statements, fixed replies) is set in the device's own serif** (Palatino, Georgia, Noto Serif), and the labels in its sans. No outside font; Devanagari keeps the served font in both.

#### Needs the lead

- **#46 (D's, for the lead): the server.** X1.5 waits for it.
- **#93: `npm install` once in `web` (done by Brain with the lead's click), and a CI job for the page.** The CI job goes in `.github/workflows/ci.yml`, a guard file, and Brain adds it now that the lock file is on the branch. It should run `npm ci`, `npm test`, `npm run test:view` and `npm run build`.
