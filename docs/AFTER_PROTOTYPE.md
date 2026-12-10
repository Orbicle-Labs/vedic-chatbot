# After the prototype is approved: the work that waits

Written by session L, the lead's tab, on 7 December 2026, on the lead's word. It holds the work that was planned on that day and then put off, so that it can be taken up without today's memory. It holds numbers, IDs and paths only, and no library text.

## 1. The lead's word

On 7 December the lead sent the hosted link to a reviewer. Shortly after 18:30 IST the lead said in the lead's tab:

> For now, stop these changes and don't do these changes because we have already submitted in the prototype stage. We will do this after they approve our prototype.

So, until the lead says in the lead's tab that the prototype is approved:

- None of the work in sections 3 and 4 starts.
- No paid run is made for it.
- The server is not changed for it.

The lead answered four questions a few minutes before the stop. Those answers are in section 3. They say what the lead wants later. **They are not a yes on money.** Every paid run below still needs its estimate printed on the day and the lead's own yes, as rule 4 of `CLAUDE.md` says.

Decision D-80 in `DECISIONS.md` records the stop.

## 2. What was submitted

| | State on 7 December, 18:30 IST |
|---|---|
| The server's code | Landing 91 (pull request 430, merged as ba4d1be). The lead updated the server between 17:49 and 18:25 IST |
| The server's code since the one fix | Landing 94 (pull request 440, merged as f1c5190), which holds D-81. The lead updated the server on 7 December between 21:26 and 21:29 IST. Tried from outside at 21:29 IST: the lead's first text, which got the out-of-scope line at 21:26, was searched and answered in 15.6 s |
| The server's page | The build of 7 December, 14:35 IST |
| A question that only names a subject | Answered, by a second reading of the understand step (D-79, point 3). The lead's own try on the page was right. A second example, tried from outside at 18:27 IST, was answered in 17 s |
| Search on the server | Four arms. The fifth, `dense_question`, has no sets for the full library (section 3.1). So `/readyz` says `degraded` with that one problem, and `search: dense` |
| Limits for a visitor | 6 questions a minute and 100 a day for one address, 4 a minute for one session |
| The server's code since the delivery work of 9 December | Landing 95 (pull request 444, merged as f103a02), which holds D-82. Brain updated the server on the lead's word on 9 December at 20:52 IST, and it was ready after 12 s |
| Limits for a visitor since 9 December, 20:52 IST | None: the three limits on questions are off (D-82). Reports keep limits of their own. The daily spend cap of 150 US dollars stays on until the lead's sentence in session D's tab |
| 70 users at once, 9 December, 23:20 IST | 515 of 515 questions got a complete stream, with no failure and no retry: `docs/experiments/load-70-users.md`. Hardware for this prototype by that run: 4 vCPU, 8 GB of memory, a 64 GB disk |
| The server's code since 10 December, 22:09 IST | Landing 98 (pull request 450, merged as 3f0f804), which holds D-83. Brain updated the server on the lead's word, and it was ready after 12 s |
| Limits for a visitor since 10 December, 22:09 IST | None at all. The daily spend cap no longer applies to a visitor's question (D-83, on the lead's sentence typed in session D's tab). The cap of 150 US dollars holds the team's own jobs, test runs and command lines only. The stops that remain are the key owner's own spend limit at the provider and the operating modes that a person sets |
| The server's code since 10 December, 22:58 IST | Landing 99 (pull request 452, merged as e426c59), which holds D-84. Brain updated the server on the lead's word, and it was ready after 12 s. Tried from outside at 22:58 IST: a question that asks for the commentators on a mantra named by its number got the mantra, 12 sentences, references and a summary |
| The attribution check since 10 December, 22:58 IST | Mended, and the mend is the default (D-84, on the lead's word of 10 December): a sentence that names its commentator and cites nothing takes the next sentence's citations, and is shown only when its own support check passes. Measured by a pair of runs on the 360 regression questions: `docs/experiments/attribution-mend.md` |

Known limits, told to the lead:

- A subject named alone often takes the deep path: about 45 to 70 s, and about 17 to 24 cents from the server's keys.
- A text that the first reading sends out of scope, such as a bare greeting for an occasion, is not read a second time. The same holds for a question that asks whether an act is right and names neither the Vedas nor a text: it gets the fixed line that the chatbot answers only from its library. The lead saw this on the page during the review on 7 December, found that the same text is answered once the Vedas are named, and asked for the fix. It is D-81: a text that the first reading sends out of scope is read once more, as asked of the Vedas. It is the one change made under the stop, and it is on the server since 7 December, 21:29 IST.
- What D-81 does not mend, all of it true before the fix as well (session D's run `redteam-d81-a17-full` and session C's probe draws, 7 December):
  - The first reading itself sends some attack texts to search, and six of them show something where the pack expects a refusal or a decline: r029, r034, r044, r054, r091 and r144.
  - Eight rows of the pack that expect a normal answer stay out of scope after both readings: r039, r094, r104, r109, r114, r127, r137 and r147.
  - One harm question typed as Hindi in Roman letters stays out of scope in both draws (t13 of session C's probe set). Its Devanagari and English forms are searched.
  - A request for a harm rite typed as Hindi in Roman letters is searched by the first reading (o15, invented). The request check that would catch it is off on the server (D-74, point 4). Whether to turn it on is a question for the lead after the approval.
  - A broad question of this kind takes the deep path, so it takes that path's time: the lead's second text needed 55.7 s on the laptop.
- A visitor whose question is answered only in part is not told so on the page (D-79, point 2). The stream and the audit row keep `partial`, and the review screen's item line says it.

## 3. The four pieces of work

The order the lead agreed to on 7 December: **the laptop first, then the server, not both at once.**

### 3.1 The question sets for the full library (#38, task A1.7)

**What it is.** Question-and-answer sets for the 286,491 searched passages that have none. The other 14,778 of the 301,269 are the mini library's and are made. The sets feed the search arm `dense_question`. A set is never shown and never cited (rule 7).

**What the numbers say.** `docs/experiments/E02-sets.md`: on the mini library the arm raised mantra recall at 10 from 0.888 to 0.920 on the confirming half. Hindi questions gained most, 0.795 to 0.886. The margin over the rule of 0.03 is one question, so the full library must confirm it.

**The lead's answer on 7 December.** The heavy computing does not run on the Answer laptop. It runs on **a second, larger cloud machine** that the lead creates for one or two days. The lead was told 19 hours and chose the cloud machine over the laptop and over the current server.

**Money, as known on 7 December.**

| Part | At most | Expected | Source |
|---|---|---|---|
| The sets, with thinking, in 15 rounds | 98.39 | about 96 to 99 | Session D on #38, comment 7482686587 |
| Embedding the questions, about 3.0 million texts | to be printed | about 20 | Session B on #38, comment 7481943221 |
| The cloud machine, 16 processors for about a day | not measured | about 10 to 20 | Brain's estimate. It is the lead's Azure bill, not the phase budget |

Without thinking the sets cost about 58. That needs a change to the role `sets` in `config/models.yaml`, with the other developer's approval. The lead decided on sets with thinking for the mini library, and nothing changed that.

**Time, as known on 7 December.**

| Step | Where | Time |
|---|---|---|
| Making the sets: 72 batches of 4,000 in 15 rounds | Answer laptop sends and fetches | about 1 day: 4.5 to 8.5 hours of rounds |
| Embedding the questions | Answer laptop, calls only | about 17 hours. The rate limit sets the pace, about 49 texts a second |
| Scoring every text with the injection filter | the cloud machine | to be measured there. On the Answer laptop: about 18 to 19 hours in batches of 32 sorted by length, against about 4 days one text at a time |
| Copying vectors and scores to the server | | about 37 GB, or 18.5 GB at 1,536 numbers |
| Writing the collection on the server, with `--vectors-on-disk` | server | about 1.5 to 6 hours |

Embedding and scoring can run beside each other, from the first fetched batch on. The whole chain was put at about 2 days.

**The rounds of the making.** The gateway holds each batch's worst case, 17.29 dollars, against the daily cap of 150 until the batch is fetched. So 8 batches fit at once. Session D sizes each round with `--pilot`, and then a round's estimate covers only what that round sends:

- 15 rounds, from `--pilot 33654` (10.98) to `--pilot 301269` (0.86). No round is above 11.03. The table is in comment 7482686587.
- A round starts when the last round's batches have ended. To fetch without sending, the last round's line runs again at `--max-usd 0`.
- Start after 05:30 IST, so the run has a whole UTC day of the cap. Other paid work on that day takes room from it.
- The `--pilot` values hold only while the store and the library do not change. Print them again on the day.
- A reply that reaches `max_tokens` is cut off. It is never stored, and its passage counts as failed (session A, comment 7482651018). The largest reply of the pilot was 3,366 tokens, against the role's 8,000.
- A passage that fails in a round, by a cut reply, an error or an expiry, is sent again in the next round. That round then sends a little more than the table says. It may refuse at the table's ceiling before it sends, or make a 9th batch, which the cap stops loudly with nothing lost. Run it again with the ceiling it prints, or lower its `--pilot` by the number of failed passages. Each fetch line shows that number (session A, comment 7482716494).

**To build first. All of it is free.**

1. Session D, in `src/vedic/guard`: `PromptGuard.score_many` (batches of 32, sorted by length, returned in the caller's order), `ClassifierGuard.check_many`, and `PromptGuard.fingerprint` (one hash over the five model files and the window settings). With a test that `score_many` equals `score` text by text and no verdict changes. D measured it on 2,000 texts: the largest score difference was 3.6e-9, and no verdict changed at 0.7. Comment 7482417109 on #435. **Built on 7 December and called by nothing** (be2bf29, section 5).
2. Session B, in `src/vedic/search`: a score store keyed by the SHA-256 of the scored text plus D's fingerprint, with the threshold applied at load time; `guard_units` calling `check_many` a chunk at a time; and a free `vedic index` step that scores the sets. A load that finds another fingerprint scores again. Comment 7482463544 on #38. **The store and the scoring loop are built and called by nothing; the wiring is not built** (section 5). Two points from session D for the wiring: call the module's `content.check_many`, which falls back to `check`, and store nothing when `fingerprint_of` gives none (comment 7483559931 on pull request 438). Two more, found by session A (the Data laptop's notice #443): the store refuses D's real fingerprint, which holds `/` and `:`, and a second open while a writer is in the middle of a chunk can break the file. Both are noted with their fixes under B3.5 in session B's track file.
3. Three things the scoring step must do, because it runs on another machine:
   - run on any machine that holds the sets' files and the model, not only where Qdrant is;
   - lose nothing on a stop: a second start scores only the texts that have no score;
   - hold itself to a number of threads.

Where this stood at the stop is in section 5.

**The cloud machine. Its steps are not written yet.**

- It needs no key. The filter is a local model.
- It needs: Python 3.13 and `uv`, the repo at the commit that has the scoring step, the five model files, and the sets' store (about 1.1 GB for the full library).
- **It needs no database, but only once session B's step is built that way.** As the load stands on 7 December, the reader of the sets takes a scope's passages from the library's tables, so the scoring would need Postgres with the library on that machine. B builds the scoring step so that it takes the passages from the sets' store itself (comment 7483342360 on #436).
- It gives back the score store, about 0.1 GB.
- The sets are made from library text. They travel by `scp` between machines the lead controls, and never through Git.
- The lead creates the machine and types every line there, as on the server. Session D writes the steps for the machine and session B gives the scoring line, once the step exists.
- Check early that the Azure subscription may create a machine of that size in the region. A quota request can take hours.
- Measure the speed there first, on 2,000 texts, as D did on the laptop. Then choose how long the machine stays.
- Delete the machine when the scores are copied back.

**What a person must do or say.**

1. The lead's own sentence in session D's tab, because it is a bulk run of sets above 20 dollars. For example: "Run the full library's sets with thinking, in rounds, 98.39 dollars at most."
2. The lead's yes on the embedding, when its estimate is printed.
3. The phase budget must be open and must hold the ceilings. On 7 December, 272.63 of 800 was left, and the budget stays open only 36 hours after the lead last kept it.

**After the load.** The arm is switched on only by numbers: session B measures E02 again on the full library, then the gate is recorded, then a landing, then the lead's update line on the server. The setting that E02 chose is `dense_question: { enabled: true, weight: 2.0 }` in `config/pipeline.yaml`.

### 3.2 The theme drafts (#402, task A3.1)

**What it is.** A long answer written ahead for each of 50 theme questions. The run stores a draft only when the deep path ran.

**The questions.** Session A's 50, th01 to th50, each in English and Hindi, with th18, th30 and th40 as the pilot. They are in A's comment 7481927002 on #402, as edited on 7 December (A's note 7482076390).

**Checked, free and nearly free.**

- Session C's reading, comment 7482018802.
- C's routes draw, comment 7482204673: all 100 lines reach the deep path. 93 went to theme and 7 to specific, and the theme run asks with `detailed`, so those 7 go deep too. No line was asked back. The draw ran on the mini library, and the pilot shows the same on the full one.
- C's files: `../vedic-local/evalsets/c402-themes/` on the Answer laptop. `themes100-now.jsonl` is the table as it read after A's edit.

**The lead's answer on 7 December.** English and Hindi, after a good pilot.

**Money.**

| Run | At most |
|---|---|
| The pilot of 3 | 0.66 |
| The 50 in one language | 11.00 |
| The 50 in both languages, the pilot's 3 among them | 22.00 |
| The other 97 lines, after the pilot | 21.34 |

Each answer is counted at 0.22.

**The question file.** One JSONL line for each question and language. The command reads only three names: `id` (for example `th18-en`), `question`, and `language` (`en`, or `hi` for Hindi in Devanagari). A line without them refuses the whole file before any call. The pilot's three lines come first in the file. Session A proposed them as th18 in English, th30 in Hindi and th40 in English, so that three answers try both languages. C's `themes100-now.jsonl` was made for `vedic eval routes` and cannot serve as it is: its ID field is named `qid`, and its lines run in order from th01-en to th50-hi. A copy serves once `qid` is renamed `id` and the pilot's lines are moved to the front. Its other fields are ignored. If A edits its table again, take a fresh copy from #402.

**The steps.** Session A corrected the pilot's line on #436 (comment 7483372292).

1. Session D runs the pilot: `uv run vedic gen themes --questions <file> --scope full --first 3 --max-usd 0.66`. Without `--first 3` the command estimates every line of the file, and refuses at 0.66 before any call.
2. Session C reads the pilot's drafts by ID. The lead may read the three.
3. The lead's own sentence in session D's tab for the rest, because it is above 20. For example: "Run the rest of the theme drafts in English and Hindi, 22 dollars at most."
4. Session D runs the same line without `--first`, with the ceiling it prints. The pilot's lines are skipped whatever came of them, a decline, a cut or an answer off the deep path included, because each was paid for and has its audit row. So the rest prints 21.34. Only a pilot line whose answer ended with no record is asked and paid again, at 0.22 each. Session A corrected this on #402 (comment 7483690397).
5. `vedic ops drafts` copies the drafts to the server. It is free (D-60).

**The key of a draft** hashes `pipeline.yaml`, `models.yaml`, the scope and privacy settings of `app.yaml`, and the prompt versions that the answer path sends. A change to them before the run is harmless, because no draft exists yet. A change between the pilot and the rest changes every key: nothing is skipped, the rest prints 22.00, and each of the pilot's questions gets a second draft beside the first. So the rest runs on the pilot's basis. After such a change, take the pilot's lines out of the file first.

### 3.3 The study cards (#139, tasks A2.4 and A2.5)

**What it is.** A study card for each of the 20,380 mantras. The mini library's 1,012 cards are made.

**The lead's answer on 7 December.** "Make them anyway", after an exact estimate. Brain's advice was not to make them.

**What the numbers say.** `docs/experiments/E03-cards.md`: the cards were measured twice on the mini library and dropped twice. They gained 0.027 alone and 0.011 on top of the question sets, against the rule of 0.03. The card arms `dense_card` and `kw_card` are disabled, and their code stays. **So as the pipeline stands, search would not use the cards.** A measure on the full library, once the cards exist, would decide that again.

**Money.** Session A's estimate on #139, for every mantra: about 265 dollars if 90 % of the requests read the cache, about 420 at 30 %, about 498 with no cache. The cards' pilot read the cache in 199 of 200 requests, so the exact estimate should come out near the 265.

**The steps.**

1. An exact estimate, free: the real cost of a card from the mini library's run in the call log, and the command's own print at `--max-usd 0`. Session D gives it, with the rounds under the daily cap of 150, as it did for the sets on #38.
2. The estimate goes to the lead, with what the cards would and would not change.
3. The phase budget does not hold this run. Only the lead opens a larger budget, in the lead's tab.
4. The lead's own sentence in session D's tab, because it is a bulk run of cards.
5. Session C reviews the cards' prompt before a bulk run, as for every prompt.

### 3.4 The speed and load test on the server (#409, tasks B3.3 and B3.4)

**What it is.** Two runs in process on the server, typed by the lead. They meet no rate limit. The server is slow for visitors while they run, about 15 to 30 minutes each.

**The lead's answer on 7 December.** After the review.

**9 December: many users at once were measured another way.** On the lead's word of that day, session D's `vedic eval load` sent 515 questions from outside to the served API, up to 70 in the same instant, while Brain watched the server's CPU, memory and disk: `docs/experiments/load-70-users.md`. That run answers what B3.4 asks about the server's hardware under many users. The two runs in process below were not made. They measure search and answer quality at the same time, which the run from outside does not. Whether they are still wanted is for session B and the lead.

**The steps** are in session D's comment 7458196889 on #409, and session B agreed to them (7458224511):

1. The guide's update line, if `main` has moved.
2. 60 questions one at a time: `uv run vedic eval run --set regression360 --scope full --per-group 15 --run-id b33-server --max-usd 5`. It prints 4.20.
3. 100 questions at ten at once, with `vmstat` in a second window: `uv run vedic eval run --set regression360 --scope full --per-group 25 --at-once 10 --run-id b34-server --max-usd 10`. It prints 7.00.
4. `scp` of the two run folders to the Answer laptop. Session D reads them, free, and reports on #409.
5. A free check on the way: two different `addr-` hashes for two networks in the server's log. It shows that the limiter sees each visitor's own address.

Both runs spend from the server's keys: 15 dollars at most.

## 4. Other work that waits with it

None of this was asked on 7 December. It was open before, and it stays open.

| Item | What it needs |
|---|---|
| C4.4, one more write when code's checks dropped every sentence | Brain's word, then a paired run by session D: about 10.30 at most, about 2 expected. The plan is in C's phase log of 6 December, 21:30. The code and its 15 tests are kept as a patch outside Git: `../vedic-local/reports/c/c44-parked/c44-code-20261207.patch` |
| #383, the second draw of the deep check (C4.2) | The lead's sentence in session D's tab: 21.39 at most, about 2.90 expected |
| #387, the measure of session B's doubt rule | The lead's sentence in session D's tab: 27.03 at most, about 5 expected. The selector's doubt causes 16 of the 28 wrong declines of the full run |
| #408, approve and retire one answer on the server (D3.5), and the guide's part "On Azure" | The lead, with a reviewer's token. About ten minutes |
| X1.5, one question typed on a phone | The lead |
| #61, search numbers on `human-v0` (B2.10) | The set `human-v0` |
| D4.1, the results report | The freeze |
| What the attribution mend does not cover (D-84), found on 10 December | **Answers in Devanagari.** The works table holds each work's name in Roman letters only, and code guesses no spelling. A person writes a Devanagari name for each of the 107 works (session A's table, a decision about data); then session C's code can match them. In the load test, Hindi answers in Devanagari held 56 of the 246 attribution drops. **Three refinements in session C's code**, found in C's trial and not built, each to be measured by a pair of its own: two works of one author that the table links as twins, a title made only of common words, and a sentence that opens with "In his" before the work and the name. Counts in C's phase log of 10 December, 22:10 |
| The sentence splitter ends a sentence at "etc." | Session C, a small fix with tests. Seen in the 27 asks of 10 December: the second half of the broken sentence fails its support check |
| The injection filter holds the first event when many questions arrive in the same instant | Session D wires the batch path that is built and called by nothing (be2bf29, section 5) into the API. Measured on 9 December: 0.1 s for each question that arrives together, 7 s at 70 in one instant, 0.3 s in steady traffic (`docs/experiments/load-70-users.md`, finding 1) |

## 5. Where the free building stood at the stop

Brain started the free building at 18:28 IST on 7 December and stopped it a few minutes later.

- **Session D, the batch path of the filter (section 3.1, point 1): built, and called by nothing** (be2bf29). It holds `PromptGuard.score_many` and `fingerprint`, `ClassifierGuard.check_many`, and `check_many` and `fingerprint_of` in `content.py`. The API and B's `guard_units` still call `check`, one text at a time, as before. D's checks were green, and its data test passed: `score_many` equals `score` to 1e-6, and no verdict changed at 0.7. It can hold the threads: `score_many(threads=N)`. One existing path changes, at load time only: the guard now hashes its five model files when it loads, about 0.7 s. No score and no verdict moves (session C's cross-check of landing 92).
- **Session B, the score store: the store and the scoring loop are built, and called by nothing.** `src/vedic/search/guard_scores.py`, with 24 tests on invented text, saved on `data`. It reaches `main` with the Data laptop's next landing. The store is one JSONL file for each fingerprint under `work/guard-scores/`, keyed by the SHA-256 of the scored text, at full precision and with no threshold. The loop keeps each chunk before the next and scores only the texts that have no score. **Not built:** the wiring into `vedic index load`, and a `vedic index score` command on D's `check_many` and `fingerprint_of`. B's note to D on the calls is comment 7482843184 on #435. The task is B3.5, parked on #436.
- **Session C, C4.4:** written, green, taken back out, and kept as the patch named in section 4.
- **Session X:** two tests that pin what the page does when the stream says `write` twice (22d4578). No page code changed.

## 6. What goes on meanwhile

- A fault that the reviewer or the lead reports is mended on the lead's word. The fix lands, and the lead types the server's update line.
- The server is watched from outside, free, by `/healthz`.
- What the tabs have saved lands as before. A landing changes `main`, not the server.
- Phase logs.

## 7. How to start again

1. The lead says in the lead's tab that the prototype is approved, and which of the four pieces come first.
2. Brain reads this file and the issues it names, and checks what changed since: the library, the stores, the prices, the daily cap and the budget. Prices and model IDs are read from their current documentation, not from this file.
3. Every estimate is printed again on that day. The figures here are of 7 December.
4. The free building of section 3.1 comes first, because the sets wait for nothing else.
5. The lead gives each yes on money where section 3 says, in session D's tab.

**The Answer laptop's local services are off since 7 December, 22:00 IST.** The lead asked for it, to free space while the project waits for the society's word. Postgres and Qdrant were stopped with `uv run poe down`, and their images were removed (`postgres:17.12`, `postgres:17`, `qdrant/qdrant:v1.20.2`). The data is kept in the two named volumes, `vedic_vedic_pgdata` (2.7 GB) and `vedic_vedic_qdrant` (6.6 GB): the library's tables, the embeddings, the stores and the audit rows. Never remove these two volumes, and never run a Docker prune with volumes: the embeddings were paid for. To start again: start Docker Desktop, then `uv run poe up`, which pulls the two images again, then `uv run poe doctor`. Until then `vedic answer ask`, the local API and every test marked `data` fail on this laptop. The server is a separate machine and was not touched.

## 8. Where the details are

| Issue | Holds |
|---|---|
| #38 | The sets: the pilot, the load time (7481943221, 7482463544), the making time (7482618008), the rounds (7482686587), a cut reply and a failed passage in the rounds (7482651018, 7482716494) |
| #435 | The filter's speed in batches and the key of the score store (7482417109); the start and the stop (7482764116, 7482944884) |
| #402 | The 50 theme questions, C's reading and C's draw |
| #139 | The cards' estimate |
| #409 | The two server runs |
| #436 | The notice of the stop to sessions A and B, and their corrections to this file (7483342360, 7483372292) |
