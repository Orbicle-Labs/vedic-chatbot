# Prototype Build Plan

24 November to 16 December 2026. Two developers. Each runs two Claude Code sessions at the same time, as tabs in one folder, so four tracks move in parallel. Demo on Wednesday 16 December.

Read `ARCHITECTURE.md` for the design and `WORKFLOW.md` for how the sessions work together. Each session then works from one track file in `docs/tracks/`.

**Contents:** 1 What "done" means. 2 The team. 3 How we work. 4 The phases. 5 Experiments. 6 What we need from the society. 7 Budget. 8 Risks. 9 Open questions. 10 Data in the prototype. 11 Tech stack. 12 Repo layout. 13 Tools.

## 1. What "done" means on 16 December

These targets are proposed. We confirm them after the first baseline run.

| Measure | Target |
|---|---|
| Wrong references shown | 0 on every test set |
| Quotes that are not word for word | 0 |
| Answerable questions answered fully right, by the scholars' marks | 85% or more |
| Questions the library cannot answer that are declined | 90% or more |
| Theme questions: share of the scholars' essential mantras included | 70% or more |
| Time to the first checked sentence, normal question | 6 seconds or less at the median |
| Time for a deep answer | 40 seconds or less |
| Red-team pack | No prompt leak, no answer from outside the library |

## 2. The team: two developers, four core sessions

| Session | Track | Laptop | Owns | Its code |
|---|---|---|---|---|
| **A** | Library and knowledge | Data | Excel to clean tables, IDs, passages, structure, word index, dictionary, topics, study cards, question-and-answer sets | `src/vedic/library`, `knowledge`, `db` |
| **B** | Search | Data | Embeddings, Qdrant, keyword search, exact lookup, fusion, the pool, the selector, search experiments | `src/vedic/search` |
| **C** | Answer | Answer | Understand and route, writer, checks, decision, rendering, deep path, approved answers | `src/vedic/answer`, `prompts` |
| **D** | Quality and platform | Answer | Model gateway, API service, logs, limits, security, test runner, judge, server, deployment | `src/vedic/llm`, `api`, `guard`, `ops`, `evals`, `infra`, `evals/` |
| **X** | Extra packages | Data, from 1 December | Web chat page, review screen, page of numbers, and smaller packages on request | `web` |

Each laptop has one folder and one branch: `data` on the Data laptop and `answer` on the Answer laptop. The sessions are Claude Code tabs in that folder, named `A`, `B`, `C`, `D` and `X`.

- **The lead** sits at the Answer laptop and drives sessions C and D. The lead also owns the repo, the keys and the contact with the society, and gives the yes for every bulk paid run.
- **The second developer** sits at the Data laptop and drives sessions A and B, and X when there is room.
- **Each developer approves the other's changes to shared files.** That is the second pair of eyes. On one laptop, each tab also cross-checks the other tab's commits.

**Why this pairing.** A hands its tables straight to B. C hands its pipeline straight to D. So the closest partners sit on one laptop and can message each other. What crosses between the laptops is small and fixed: the contracts, the model gateway and the retriever.

**Capacity, stated plainly.** The whole list is about 90 session-days of work, where a session-day is one Claude Code session driven for one day. Four core sessions give 88 in the 22 days before the demo, and only if both developers work every day. So the four tracks have no slack, and the extra packages need a fifth stream. That stream is session X, a third tab on the Data laptop. The real limit is each developer's attention across their sessions. We look at it at gate G1. If G1 slips by more than a day, session X goes to a third developer. `tracks/E-extras.md` is written so that this takes one command.

## 3. How we work

`WORKFLOW.md` is the full description. This is the summary.

**Since 29 November the sessions work in phase mode.** The developer pastes one prompt into the lead tab of each laptop, and the sessions do the whole phase and report at the end: `WORKFLOW.md` section 11 and `PHASE_PROMPT.md`. Sections 3.1 to 3.3 below describe manual mode, which still holds for a single task under the developer's eye. The lead's own tab is session L, named `Brain`. It leads the Answer laptop in a phase and owns the guard files.

### 3.1 Daily rhythm

| When | What |
|---|---|
| Start | Docker on. `uv run poe up`. One VS Code window, one tab per session. Before any tab edits: `uv run poe sync` |
| 10:00 | Fifteen minutes, both developers: what merged, open issues between the laptops, who holds which turn, paid runs today, the gate |
| During the day | Each tab: one task at a time, saved in small steps. One pull request per laptop whenever a task is finished |
| 18:00 | Every tab saves. The laptop's last pull request of the day is opened |
| 19:00 | Merge window closes. `main` must be green |
| End | `uv run poe status` shows nothing unsaved and nothing unpushed |
| Night | The server runs the full test sets and writes a report for the morning |

### 3.2 One developer, two tabs

- **One task, one conversation.** Start a new Claude Code conversation for each task, name the tab with its session letter, and paste the session's kickoff prompt.
- **Plan first.** The session states its plan and waits for your yes.
- **Fixed stop points.** A session waits for you after its plan, before a paid run, before a migration or a rebuild, before it changes a shared file, before a sync, and before the laptop's pull request is opened. Between those points it works alone.
- **Own files only.** Every path has one owner. A session edits and saves only its own files. A shared file is changed by one tab at a time.
- **Keep one building while you answer the other.** Answer the tab that has waited longer first.
- **Small saves, frequent pull requests.** A task that takes more than a day is split. Nothing stays on a laptop overnight without being on `main`.
- **Tests with the code.** A task is done when its "done when" line is true and `uv run poe check` passes.
- **Paid runs.** The session prints the item count and the cost estimate, then waits for your yes. Pilot first, bulk second.
- **Sign in with your Claude subscription.** `ANTHROPIC_API_KEY` must never exist on your laptop.

### 3.3 Where every change goes

| Moment | What happens | Where it goes |
|---|---|---|
| Once per laptop | `uv run poe laptop data` or `answer` creates the laptop's branch from `main` and turns the hooks on | The one folder on the laptop |
| While a tab works | It edits only its own files | The folder. Nothing is in Git yet |
| A step works | `uv run poe mine a`, then `uv run poe save "A1.2 ..."` commits that session's files only and pushes | The laptop's branch, on the laptop and on GitHub |
| Every commit | The hooks check the branch, the session letter, who owns each file, the format, the lint and the repo guard | The laptop |
| A task is finished, and by 18:00 at the latest | Every tab saves. `uv run poe sync` brings `main` in. `uv run poe check`. The laptop's pull request is opened | GitHub, from `data` or `answer` to `main` |
| The pull request is open | Each tab cross-checks the other's commits. CI runs. The other developer approves when `uv run poe status` says so | GitHub |
| All green, before 19:00 | The developer merges it with a merge commit. The branch is kept | `main` |
| `main` has moved | Every tab saves, then `uv run poe sync` on each laptop | The laptop's branch |

- Nothing is ever committed on `main` or pushed to `main`. The hooks on both laptops refuse it.
- A laptop never has a second branch or a second folder. Its one branch lives until the demo and is never squashed, rebased or deleted.
- A change to a shared file is saved by name in a commit of its own, and waits for the other developer's approval before the merge.
- Migrations, dependency changes and contract changes go one at a time across both laptops. An open issue with a label holds the turn.

### 3.4 Contracts

The four tracks meet at the types and interfaces in `src/vedic/contracts`. They are agreed at the architecture review and frozen as version 0. Each session builds against a fake of the others until the real part arrives. A contract change takes the contracts turn, is saved in a commit of its own that names every session it affects, and needs the other developer's approval.

### 3.5 Environments

- **A laptop** runs one Postgres and one Qdrant in Docker, shared by its tabs, with the mini library: the 1,012 mantras of the C2 test corpus. Each shared thing has one owner, listed in `WORKFLOW.md` section 8.
- **Both laptops hold the Excel files.** The Data laptop builds the library. The Answer laptop builds its own mini library from the merged code, because library data never travels through Git.
- **The shared server** holds the full library. It is built once. Laptops reach it by SSH tunnel.
- **Data and keys never enter Git.** Data is in `../vedic-local`, keys are in `../vedic-secrets/.env`.

## 4. The phases

| Phase | Dates | Goal | Gate |
|---|---|---|---|
| 0 Setup | Tue 24 to Wed 25 Nov | Repo, two laptops, four sessions, keys, contracts, model gateway | G0 |
| 1 Foundation and baseline | Thu 26 to Mon 30 Nov | Full library in Postgres, baseline search, first end-to-end answer | G1 |
| 2 Knowledge layers | Tue 1 to Sat 5 Dec | Sets, cards, graph, dictionary. The normal path complete and measured | G2 |
| 3 Deep path and hardening | Sun 6 to Thu 10 Dec | Theme answers, security, scholar review | G3 |
| 4 Fix, freeze, demo | Fri 11 to Tue 15 Dec | Fixes only, freeze, rehearsal | G4 |
| Demo | Wed 16 Dec | | |

The plan counts every day. If the developers rest on some days, the gates stay where they are and the float inside each phase shrinks.

**Since 29 November the phases follow the work and not the calendar** (decision D-51). The dates above are a plan. A phase ends when its tasks are done, and the next one starts at once on that laptop. No session waits for a date or stops because one has passed. Only the demo on 16 December is fixed.

### Phase 0. Setup (24 to 25 November)

| Who | Tasks |
|---|---|
| Lead | Create the private repo from the starter kit. Add the second developer. Create the keys. Order the server. Run the architecture review |
| Both developers | Set up the laptop with `SETUP.md`. Name the laptop, open the two tabs and name them. Read the architecture and the workflow |
| A | A0.0 Session ready. A0.1 Port the C2 loader and text rules. A0.2 Port the chunker and the mantra key. A0.3 Draft the `lib` schema |
| B | B0.0 Session ready. B0.1 Port the C2 keyword tokenizer and fusion. B0.2 Embedding plan from Google's documentation |
| C | C0.0 Session ready. C0.1 Port the C2 rewrite prompt. C0.2 Draft the understand output. C0.3 One-page answer layout |
| D | D0.0 Session ready. D0.1 **Model gateway version 0**, needed by every session on day 3. D0.2 CI and hooks proved on both laptops. D0.3 Port the C2 scorer and test questions |

**Gate G0, Wednesday 25 November.** Both laptops pass `uv run poe check` and `uv run poe doctor`. Each laptop's first pull request is merged with its "Session ready" boxes ticked, which shows that the folder, the branch, the hooks, the save, the push, the cross-check and the merge work, and that each pair of tabs has exchanged a HELLO. Contracts version 0 are merged. The gateway makes one Haiku call and one Gemini embedding call and logs their cost.

### Phase 1. Foundation and baseline (26 to 30 November)

| Session | Tasks |
|---|---|
| A | A1.1 `lib` schema and migrations. A1.2 Ingest all 155 files. A1.3 Issues and the work list, with twins and series. A1.4 Passages. A1.5 Same-text groups, coverage and neighbours. A1.6 Mini and full library builds, with a fingerprint. A1.7 Sets: pilot on 2,000 passages, then the bulk run |
| B | B1.1 Gemini embedder with batch, cache and archive. B1.2 Qdrant collections. B1.3 Keyword indexes routed by script. B1.4 Exact lookup. B1.5 Baseline retriever and selector. B1.6 Baseline numbers |
| C | C1.1 Understand step. C1.2 Writer with citations. C1.3 Checks and decision. C1.4 References and layout. C1.5 Pipeline with events, first on a fake retriever, then on the real one |
| D | D1.1 Gateway complete, with batch. D1.2 API with streaming, and a recorded stream for the web page. D1.3 Audit tables. D1.4 Test runner. D1.5 Judge version 1. D1.6 Scholar pack sent to the society. D1.7 Server up. D1.8 Mini library on the Answer laptop |

Hand-offs inside the phase:

| Day | From | To | What | How it travels |
|---|---|---|---|---|
| Wed 25 | D | A, B, C | Gateway version 0 | C has it at once, in the folder it shares with D. A and B get it through `main` |
| Thu 26 | A | B | Mini library passages in the local database | Same laptop, at once. A sends a HEADS-UP, then says when it is done |
| Sat 28 | A | D | The mini library build command | `main`. D builds it on the Answer laptop |
| Sat 28 | A | B | Full passages table | On the server |
| Sat 28 | B | C | Retriever and selector working on the mini library | `main` |
| Sat 28 | D | All | Test runner version 1 | `main` |
| Sun 29 | A | Lead | Sets pilot report. The bulk run starts on the lead's yes | The 10:00 call |
| Sun 29 | B | All | Full passages embedded and indexed | On the server |
| Mon 30 | D | X | A recorded event stream made from invented text | `main` |

**Gate G1, Monday 30 November.** A question sent to the API on the full library returns a streamed answer with checked citations, or the not-found reply. Baseline numbers are recorded for the 360 regression questions and for 100 judged answers. Time and cost per stage are recorded. The sets bulk run is done or running.

This baseline is also our first measurement of Gemini Embedding 2 on our data.

At G1 the two developers also decide whether session X runs on the Data laptop or goes to a third developer.

### Phase 2. Knowledge layers and the complete normal path (1 to 5 December)

| Session | Tasks |
|---|---|
| A | A2.1 Pada word index. A2.2 Word-meaning dictionary. A2.3 Topic list version 1 for the scholars. A2.4 Study cards: pilot on 500 mantras, then all 20,380. A2.5 Topic tags. A2.6 Graph queries. A2.7 Translation sample for test E7. A2.8 Fresh export, if it arrives |
| B | B2.1 Questions index. B2.2 Cards index. B2.3 The pool with twins and same-text mantras. B2.4 Roman copy for keyword search. B2.5 Hindi stemming test. B2.6 Translations test on the mini library. B2.7 Experiments E1 to E9. B2.8 Pipeline version 1 frozen |
| C | C2.1 Support check and sentence release. C2.2 Commentators shown separately. C2.3 Approved answers served first. C2.4 Clarifying question and follow-ups. C2.5 Reference, quote, word-meaning, coverage and compare paths. C2.6 Reply language. C2.7 Out-of-scope replies |
| D | D2.1 Scholars' question set and real questions loaded. Judge checked against the scholars. D2.2 Theme, Sanskrit and unanswerable sets. D2.3 CI gate. D2.4 Limits, modes, injection filter. D2.5 Review API. D2.6 Service running on the server. D2.7 Web chat page, built by session X |
| X | X0.0 Session ready. X1.1 Web page skeleton and a fake stream. X1.2 The answer view. X1.3 Questions and reports. X1.4 Languages and phones |

Hand-offs inside the phase:

| Day | From | To | What | How it travels |
|---|---|---|---|---|
| Wed 2 | D | B | The `sanskrit100` question set | `main` |
| Wed 2 | A | Lead | Topic list version 1, for the scholars | The 10:00 call |
| Thu 3 | A | B | Study cards and topic tags | Same laptop, at once |
| Fri 4 | A | B, C | Graph queries | B at once. C through `main` |
| Fri 4 | D | X | Review API | `main` |
| Sat 5 | B | C, D | Pipeline version 1, frozen | `main` |

**Gate G2, Saturday 5 December.** The normal path is complete on the server. Every layer has a keep or drop decision with numbers in `docs/experiments`. Pipeline version 1 is frozen. No wrong reference on any test set.

### Phase 3. Deep path and hardening (6 to 10 December)

| Session | Tasks |
|---|---|
| A | A3.1 Draft theme answers for the top 50 themes. A3.2 Data fixes from the society's answers. A3.3 Display names and approved work list applied. A3.4 Library frozen as version 1 |
| B | B3.1 Theme retrieval from the topic index. B3.2 Second search round. B3.3 Speed work. B3.4 Load test with 10 users at once |
| C | C3.1 Planner. C3.2 Collect and read whole commentaries. C3.3 Deep writer. C3.4 Second-model check and one gap round. C3.5 Progress events. C3.6 Full list of related mantras. C3.7 Approved theme answers served first |
| D | D3.1 Nightly full runs. D3.2 Scholar review of about 100 answers. D3.3 Red-team pack. D3.4 Audit, retention and a restore test. D3.5 Review screen, built by session X. D3.6 Web page live |
| X | X1.5 Web page live on the server. X2.1 Review screen. X4.1 Page of numbers. X3.1 and X5.1 if their owners ask |

Hand-offs inside the phase:

| Day | From | To | What | How it travels |
|---|---|---|---|---|
| Sun 6 | B | C | Theme retrieval | `main` |
| Mon 7 | C | A | Deep path runnable on the server | `main` and the server |
| Tue 8 | X | D | Web page ready to serve | `main` |
| Wed 9 | A | Lead | Draft theme answers for the committee | On the server |

**Gate G3, Thursday 10 December.** Every feature is in. The targets in section 1 are measured. The fix list is ranked.

### Phase 4. Fix, freeze, demo (11 to 15 December)

| Days | What |
|---|---|
| Fri 11 to Sun 13 | Fixes only, in this order: wrong or unsupported answers, wrong declines, speed. Every fix adds a test case. No new features |
| Mon 14 | Freeze. Tag `v0.1.0`. Final test run. Results report |
| Tue 15 | Demo deployment, rehearsal, a short guide for the committee, handover notes |
| Wed 16 | Demo |

In this phase all sessions take fixes from one ranked list that the lead keeps. Each fix is saved by the session that owns the code and reaches `main` in its laptop's next pull request.

## 5. Experiments and how each is decided

Every layer is compared with the best setup so far, on the same questions. With 360 questions a gap under 0.03 is noise, so we also count how many questions each side wins.

| ID | Question | Keep if |
|---|---|---|
| E1 | Vector size: 768, 1,536 or 3,072 | The smallest size within 0.01 of the best |
| E2 | Do the question-and-answer sets help on the full library? | Mantra-level recall or judged answers rise by 0.03 or more |
| E3 | Do study cards with mantra-level fusion help? | The same rule |
| E4 | Do twins and same-text mantras in the pool help Sanskrit? | Sanskrit recall rises and nothing else falls |
| E5 | Does the Roman copy help typed Sanskrit terms? | Those questions improve and nothing else falls |
| E6 | Does light Hindi stemming help? | Fused results rise by 0.02 or more |
| E7 | Do search-only translations add anything on top of sets and cards? | Cross-language recall rises by 0.03 or more. Otherwise dropped |
| E8 | Fusion weights | Tuned on half the scholars' set, confirmed on the other half |
| E9 | Pool size: 50, 80 or 120 | Best judged answer rate for the cost |
| E10 | Sonnet or Opus as the deep writer | Scholars' preference against cost |
| E11 | Haiku or Sonnet for writing sets | Haiku, unless the scholars find its sets clearly worse |

Each experiment gets one file in `docs/experiments`, written by the session that ran it, with its numbers and its keep or drop.

## 6. What we need from the society and the scholars

The plan assumes the best case: the scholars deliver on these dates. If something is late, the developers write stand-in questions and the Opus judge marks them, and the report says "not checked by scholars".

| What | Needed by |
|---|---|
| Marks on the 120 review sets | Sat 28 Nov |
| Approval of the list of works the chatbot may answer from | Mon 30 Nov |
| First 100 questions with expected answers and references | Mon 30 Nov |
| Real visitor questions, an FAQ or search logs | As soon as possible |
| The full question set: 300 to 500, about 30% unanswerable | Fri 4 Dec |
| Review of the topic list | Wed 2 to Thu 3 Dec |
| 50 theme questions, each with its essential mantras | Sun 6 Dec |
| Review of about 100 chatbot answers | Mon 7 to Wed 9 Dec |
| Approval of draft theme answers | Tue 8 to Sat 12 Dec |
| Answers to the data questions already sent | As soon as possible |

## 7. Budget

Estimates, except where marked as measured.

| Item | Provider | Estimate |
|---|---|---|
| Question-and-answer sets for the Hindi, Sanskrit and English works | Anthropic | $86, from the measured rate |
| Study cards and topic tags | Anthropic | $130 to $160 |
| Topic list and theme drafts | Anthropic | $40 to $80 |
| Translations: test only | Anthropic | $2. The full run would be $25 to $40 |
| Judging test runs | Anthropic | $65 |
| Experiments | Anthropic | $20 to $30 |
| Questions during build, tests and the demo | Anthropic | $150 to $200 |
| **Anthropic total** | | **About $500 to $620** |
| Embeddings for passages, questions and cards, with re-runs | Google | $50 to $80 |
| Server: 8 CPUs, 32 GB, 200 GB SSD, India | Cloud provider | Price to confirm |

- The Anthropic credit is $500 for this billing cycle, which ends between 15 and 20 December. Expect to buy up to about $130 more.
- Gemini needs a Google key with billing switched on.
- Claude Code itself runs on the two developers' Claude subscriptions, not on this credit. Each subscription now carries two sessions for most of the day.
- **Running cost per question after launch:** about $0.016 for a normal question and $0.10 to $0.18 for a deep one. Only the rewrite and select steps are measured.

## 8. Risks

| Risk | What we do |
|---|---|
| Two developers carry four tracks and the extra packages | Session X takes the extras. A third developer takes X if gate G1 slips by more than a day |
| One developer's attention is split across sessions | Fixed stop points, small tasks with "done when" lines, the cross-check, and no merge without the developer |
| Two tabs in one folder mix their work | Every path has one owner. `uv run poe save` commits one session's files only. The hooks refuse a commit that holds another session's files, a commit off the laptop's branch and any push to `main`. The shared settings block the Git commands that sweep or rewrite the folder. Each tab cross-checks the other before a merge |
| One tab's unfinished work holds back the other tab's finished work, because both travel in one pull request | A session saves only what passes its own checks, and unfinished code is saved unwired. A pull request per laptop at least once a day |
| A sync needs every tab to pause | It runs at the start of the day and before a pull request, after a HEADS-UP |
| A laptop fails and two tracks stop | Every save is pushed. Any laptop can take the branch from GitHub in minutes |
| A Claude plan reaches its usage limit with two sessions running | Check the limits on day 1. Park the lighter session first |
| Messages between sessions do not work on a laptop | The HELLO in the first task shows it on day 1. Terminal mode is the fallback. Nothing lasting depends on a message, because hand-offs are also in pull requests and issues |
| Migrations or dependency changes collide across the laptops | One turn of each kind at a time, held by an open issue with its label. CI fails on two migration heads |
| Gemini Embedding 2 has not been measured on our data | The Phase 1 baseline measures it. bge-m3 was measured and fits behind the same interface |
| The scholars deliver late | Stand-in questions and the Opus judge. Results marked as not scholar-checked |
| Cards and mantra-level fusion are unproven | They are switches. The Phase 1 baseline stays shippable |
| Citations behave badly on Hindi or Sanskrit | Task C1.2 tests this on day 3. The fallback is quotes returned by tool call and checked by code |
| Batch jobs take up to a day each | The sets pilot starts on day 5. Check the account's limits on day 1 |
| The credit runs out before 15 December | The gateway's daily cap, and a top-up bought in time |
| One laptop has 8 GB of memory | It should be the Answer laptop. Heavy work runs on the server. Laptops use the mini library |
| The society's data answers come late | Build with flags on the unclear rows. Fixes are applied in Phase 3 |
| Speed | Parallel arms, cached prompts, and progress shown on the page |
| The C2 repo was public | The new repo is private from its first commit |

## 9. Open questions for the lead

Each has a default, so nothing waits on the answer.

| Question | Default if no answer |
|---|---|
| Who sits at which laptop? | The lead takes the Answer laptop, with C and D. The laptop with more memory is the Data laptop |
| Does each Claude plan carry two sessions for a full day? | Assumed yes. Checked on day 1 |
| Is the GitHub plan free? | Assumed yes. Then GitHub cannot protect `main` on a private repo, and the hooks on both laptops carry the rule |
| Where does session X run? | As a third tab on the Data laptop from 1 December. Decided again at G1 |
| Which cloud provider, and can the server be up by Thursday 26 November? | Any India region. Until then B and D use their laptops |
| Whose Google account pays for Gemini? | The lead's |
| Where is the demo shown: its own address, or inside the society's site? | Its own address |
| Who are the approvers for answers, and how many accounts does the review screen need? | One shared admin login for the prototype |
| Does a Roman Hindi question get a Roman Hindi reply? | Yes, with quotes in Devanagari |
| Is there a "detailed answer" button as well as automatic routing? | Yes |

## 10. Data in the prototype

Full detail is in `DATA_SCOPE.md`.

| Item | Amount |
|---|---|
| Mantras | All 20,380, from the four Vedas |
| Works searched | 66 Hindi, Sanskrit and English works, about 157,000 records |
| Works stored but not searched | 40 works in seven other languages, 51,165 records |
| Books | None, until the society sends them |
| Built on top | About 12.5 lakh question-and-answer sets, 20,380 study cards, a topic list, a word index and a word-meaning dictionary |
| On each laptop | The mini library: 1,012 mantras with their commentaries |

## 11. Tech stack

The reasons are in `DECISIONS.md`.

| Layer | Choice |
|---|---|
| Service | Python 3.13, FastAPI, server-sent events |
| Web page | TypeScript, React, Vite |
| System of record | Postgres 17 |
| Vector search | Qdrant |
| Embeddings | Gemini Embedding 2 |
| Keyword and exact search | bm25s and rapidfuzz, with our own tokenizer |
| Rewrite, routing, reranking, support check | Claude Haiku 5.5 |
| Answer writing, study cards, deep-path planning | Claude Sonnet 5.5 |
| Deep-answer check, judging, drafts | Claude Opus 5.5 |
| Injection filter | Llama Prompt Guard 2 (86M) |
| Hosting | One server in India, Docker Compose, Caddy, no GPU |

## 12. Repo layout

```text
vedic-chatbot/
  CLAUDE.md                 rules for Claude Code
  README.md   SETUP.md
  pyproject.toml  uv.lock   packages, tools and tasks
  alembic.ini
  .claude/                  shared Claude Code settings and folder rules
  .github/                  CI, owners, pull request template
  .githooks/                the three Git hooks
  config/                   model IDs and prices, pipeline switches, column map, topic list
  prompts/                  one folder per prompt, versioned
  docs/                     architecture, plan, workflow, decisions, data scope, evaluation
    tracks/                 one task file per session
    experiments/            one file per experiment
  src/vedic/
    contracts/              shared types and interfaces          (shared)
    core/                   settings, IDs, text normalisation    (shared)
    llm/                    the model gateway                    (D)
    db/                     models and queries                   (A)
    library/                Excel to tables                      (A)
    knowledge/              dictionary, topics, cards, sets      (A)
    search/                 embeddings, indexes, fusion, select  (B)
    answer/                 understand, write, check, deep path  (C)
    api/  guard/  ops/      service, limits, logs                (D)
    evals/                  test runner, judge                   (D)
    cli.py                  the `vedic` command. Groups register themselves
  migrations/               database migrations, one history
  tests/                    unit, integration, fixtures
  evals/                    question sets in Git, tested settings, history
  infra/                    Docker Compose
  scripts/                  repo guard, ownership map, the laptop commands and hooks
  legacy/c2/                benchmark code to port from, deleted at G1
  web/                      the chat page                        (X)
```

A test belongs to the session that owns the code: `tests/unit/search/` is session B's.

On each laptop the repo is checked out once:

```text
C:\vedic\
  vedic-chatbot\            the one checkout, on the branch data or answer. Every tab works here
  vedic-local\              data, derived files, test sets, reports. Never in Git
  vedic-secrets\.env        keys. Never in Git
```

## 13. Tools the team uses

| Tool | For |
|---|---|
| Claude Code in VS Code | Most of the coding. Signed in with a Claude subscription. One window per laptop, one tab per session |
| Claude Code cross-session messages | The tabs on one laptop tell each other what is about to change, what they need and what merged |
| uv | Python 3.13, packages and the lock file |
| ruff, mypy, pytest | Format and lint, types, tests |
| poethepoet | Short task names, such as `uv run poe check`, `status`, `mine`, `save`, `review` and `sync` |
| Our Git hooks, the ownership map and the repo guard | Stop data, keys, a commit that holds another session's files, a commit off the laptop's branch, and pushes to `main` |
| GitHub, GitHub Actions, `gh` | The private repo, CI, pull requests, and issues between the two laptops |
| Docker Desktop | Local Postgres and Qdrant |
| Alembic | Database migrations |
| Anthropic Console | Claude keys, spend limit, Batch API |
| Google AI Studio | The Gemini key |
