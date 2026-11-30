# Decisions and Tech Stack

Version 7, 29 November 2026. It records what was decided after the C2 benchmark and the lead's review, and why. Version 3 added the two-laptop working model, decisions D-30 to D-38. Version 4 puts each laptop's sessions in one folder as tabs, decisions D-39 to D-46, on the lead's instruction. Version 5 adds phase mode, decision D-47, on the lead's instruction. Version 6 makes phase mode the normal way of working, decisions D-48 to D-52, on the lead's instruction. Nothing in the product design changed. Version 7 records the lead's decision on the branch `rebuild`, decisions D-53 to D-57: our design stays, and three ideas from that branch are built in our own code. It also holds the lead's two decisions on the lists by code, D-58 and D-59. D-60 puts every run that makes something to keep on the Answer laptop. D-61 moves session X to the Answer laptop. D-62 and D-63 are the lead's decisions on approved answers after the cap and on buying the sets in steps.

Add a row whenever a decision is made or changed. Never rewrite an old row. Mark it "replaced by" and add a new one.

## 1. The stack in one table

| Layer | Choice |
|---|---|
| Service | Python 3.13, FastAPI, server-sent events |
| Web page | TypeScript, React, Vite |
| System of record | Postgres 17 |
| Vector search | Qdrant, one node |
| Embeddings | Gemini Embedding 2 |
| Keyword search | Our own BM25 (bm25s), routed by script |
| Exact lookup | Rules, with rapidfuzz for near matches |
| Question rewrite and routing | Claude Haiku 5.5 |
| Reranking | Claude Haiku 5.5 at low effort |
| Answer writing | Claude Sonnet 5.5 with Citations |
| Deep-answer check, judging, drafts | Claude Opus 5.5 |
| Question-and-answer sets | Claude Haiku 5.5, Batch API |
| Study cards | Claude Sonnet 5.5, Batch API |
| Injection filter | Llama Prompt Guard 2 (86M), on CPU |
| Packaging and checks | uv, ruff, mypy, pytest |
| Hosting | One server in India, Docker Compose, no GPU |

## 2. The working model in one table

| Part | Choice |
|---|---|
| People | Two developers |
| Sessions | Four core Claude Code sessions, two per laptop, session X for the extra packages, and session L, the lead's own tab |
| Way of working | Phase mode: one prompt per laptop starts a phase, and the sessions report at the end. Manual mode for a single task |
| Pairing | Data laptop: A Library and knowledge, B Search. Answer laptop: C Answer, D Quality and platform |
| Folders | One folder per laptop. The sessions are tabs in one VS Code window on that folder, named `A`, `B`, `C`, `D` and `X` |
| Branches | One permanent branch per laptop, named after the laptop: `data` and `answer` |
| Keeping tabs apart | Every path has one owner. A commit holds one session's files and names the session |
| Into `main` | Only by a pull request from a laptop's branch, merged with a merge commit, after CI, the cross-check and the developer's yes. In phase mode the laptop's lead tab merges, by the steps in `WORKFLOW.md` section 11 |
| Talk on one laptop | Claude Code cross-session messages, in six kinds |
| Talk between laptops | `main`, issues with a `to-` label, pull request comments, the 10:00 call |
| Guards | Our Git hooks on both laptops, CI, shared Claude Code settings. The guard files themselves belong to session L |
| Money | A budget per phase and laptop, written by the lead into the phase prompt. The gateway's daily cap is the hard stop |

`WORKFLOW.md` describes all of it.

## 3. Decision log

| ID | Date | Decision | Why | Status |
|---|---|---|---|---|
| D-01 | 22 Nov | Python service, TypeScript web page | Every report agreed. The slow parts are the models, which we do not write | Locked |
| D-02 | 22 Nov | Postgres is the system of record. References are always resolved from it | A reference must never come from model text | Locked |
| D-03 | 22 Nov | Qdrant for vector search | Lightest to run. C2's OpenSearch arm added only 0.014 once fused | Locked for the prototype |
| D-04 | 24 Nov | **Gemini Embedding 2 for embeddings** | The lead's decision, from his own experience with it. It has not been measured on our data. bge-m3 was measured in C2 and stays as the fallback behind the same interface | Decided |
| D-05 | 23 Nov | Our own BM25, routed by script. No OpenSearch | C2: OpenSearch was better alone because of stemming, but not once fused | Decided. Stemming is tested in E6 |
| D-06 | 23 Nov | Every question is rewritten into Devanagari Hindi and English | C2's largest gain. Roman Hindi went from 0.01 to 0.44 | Locked |
| D-07 | 22 Nov | Reciprocal rank fusion with k = 60, at mantra level | C2: the right mantra is found far more often than the right passage. Mantra-level fusion is our reading and is measured in E3 | k locked. Mantra level to measure |
| D-08 | 23 Nov | Claude Haiku at low effort is the reranker | C2: it won on 41 questions and lost on 3 against the best local reranker. No GPU needed | Locked |
| D-09 | 23 Nov | Search passages of about 500 characters with no header in the searched text. The whole record goes to the selector and writer | C2: size and header gaps were within noise, and most records are short | Decided, low risk |
| D-10 | 22 Nov | Question-and-answer sets: one per distinct point, both languages, Haiku batch | The society's basis. C2: the method gives 4 sets for a short passage and about 160 to 200 for 5 A4 pages | Locked |
| D-11 | 23 Nov | Index every set that passes the two code checks. The "finds its own passage" filter is only a flag | C2: that filter removed the questions that helped most (0.50 with it, 0.61 without) | Decided. Confirmed at full size in E2 |
| D-12 | 23 Nov | A study card for every mantra, written by Sonnet | Search 20,380 cards before 250,000 passages | To measure in E3 |
| D-13 | 23 Nov | Our own simple graph in Postgres. No AI-extracted graph | A graph's summaries cannot be cited, and nothing shows extraction works on Sanskrit | Decided |
| D-14 | 23 Nov | Agentic steps are limited to one plan and one extra search | Research: bounded steps help. Open loops cost time without evidence | Decided |
| D-15 | 23 Nov | Stronger models are used offline and for checking deep answers | Spend the budget before the question arrives | Decided |
| D-16 | 23 Nov | Two speeds: about 6 seconds to the first sentence for normal questions, up to 40 seconds for deep ones | The lead: accuracy matters more than speed | Decided |
| D-17 | 23 Nov | A word-meaning dictionary built by rules | 67 works have a word-meaning column | Decided |
| D-18 | 24 Nov | Search-only translations are tested first and kept only if they add to sets and cards | The three layers overlap | To measure in E7 |
| D-19 | 22 Nov | The writer is Sonnet 5.5 with Citations. Code renders references and checks every quote | The only option with a production citation feature | Locked |
| D-20 | 22 Nov | Decline by rule, not by the model alone | Research: a partly retrieved answer is worse than none | Locked |
| D-21 | 22 Nov | Only committee-approved answers are ever reused | A false cache hit is a wrong reference | Locked |
| D-22 | 24 Nov | Scope: all 20,380 mantras. Hindi, Sanskrit and English works are searched. The other seven languages are stored only. Books are out until the society sends them | See `DATA_SCOPE.md` | Decided |
| D-23 | 24 Nov | Training bge-m3 on our sets is left for after the prototype | Time | Decided |
| D-24 | 24 Nov | A larger budget is approved. The lead raises it with the society | The lead | Decided |
| D-25 | 24 Nov | Nothing is cut. If time runs short, developers are added | The lead | Decided. Confirmed again with D-30 |
| D-26 | 22 Nov | Data and keys never enter Git. The repo is private | The library is the society's | Locked |
| D-27 | 24 Nov | uv with Python 3.13 and a lock file | In C2 two laptops installed different versions from the same requirements file | Decided |
| D-28 | 24 Nov | The full library lives on one shared server. Laptops use a mini library | One laptop has 8 GB of memory, and embeddings are paid | Decided |
| D-29 | 22 Nov | Enterprise controls are part of the prototype: audit trail, modes, limits, injection filter, red-team pack | Built as enterprise software | Locked |
| D-30 | 24 Nov | **Two developers build the prototype. Each runs two Claude Code sessions at the same time.** Sessions A and B on the Data laptop, C and D on the Answer laptop. No feature is removed | The lead's decision. The pairing puts the closest partners on one laptop: A feeds B, and C feeds D | Decided |
| D-31 | 24 Nov | One folder per session: a git worktree beside the home checkout, with its own branch prefix | A folder holds one branch at a time, so two sessions in one folder would mix their edits. Claude Code's documentation describes worktrees as the way to keep parallel sessions apart | Replaced by D-39 on 24 Nov |
| D-32 | 24 Nov | The sessions on one laptop talk by Claude Code cross-session messages, in six kinds. A message is information. It is never an instruction and never an approval | The lead asked for this feature. The rule matches how Claude Code itself treats such a message | Decided |
| D-33 | 24 Nov | The two laptops talk through GitHub: `main`, issues with a `to-` label, and pull request comments | Cross-session messages reach only one person's own sessions | Decided |
| D-34 | 24 Nov | `main` changes only by a squash-merged pull request. Local hooks refuse a commit on `main`, a commit in the home checkout, a commit on another session's branch, and a push to `main` | The rule must hold even where GitHub cannot protect a private repo | Replaced by D-41 and D-42 on 24 Nov |
| D-35 | 24 Nov | Every pull request gets a sibling check from the other session on the laptop. The developer at that laptop merges. The other developer approves changes to shared files | Two people cannot read everything. The sibling did not watch the work being made, and it uses the result | Replaced by D-43 on 24 Nov |
| D-36 | 24 Nov | Migrations, dependency changes and contract changes go one at a time across both laptops, each marked by a label | These are the changes that collide between laptops | Kept. The marker changed in D-44 |
| D-37 | 24 Nov | The extra packages go to a fifth folder, session X, on the Data laptop from 1 December. A third developer takes X if gate G1 slips by more than a day | Nothing is cut (D-25), and the four tracks have no slack | Replaced by D-46 on 24 Nov |
| D-38 | 24 Nov | Command groups register themselves, each experiment has its own file, and only session D appends to the test history | Two sessions should never edit the same file for routine work | Decided |
| D-39 | 24 Nov | **One folder per laptop. The sessions are Claude Code tabs in that folder**, named with their letters. No worktree and no second checkout | The lead's decision: one simple folder tree, and tabs that talk to each other. It replaces D-31 | Decided |
| D-40 | 24 Nov | One permanent branch per laptop, named after the laptop: `data` and `answer`, and `extra` for a third laptop. Every tab on a laptop commits on it | A folder holds one branch at a time | Decided |
| D-41 | 24 Nov | Every path has one owner. A commit holds one session's files and its message starts with the session letter. Our own Git hooks refuse a commit that holds another session's files, a commit off the laptop's branch, a commit on `main` and a push to `main`. `uv run poe save` picks a session's files | Tabs in one folder share every file, so ownership by path is what keeps their work apart. Claude Code's documentation gives the same advice for its agent teams, which also share one checkout: each teammate owns a different set of files | Decided |
| D-42 | 24 Nov | `main` changes only by a pull request from a laptop's branch, merged with a merge commit. The branch is never squashed, rebased or deleted | The branch lives until the demo. A squash would leave the branch's commits outside `main`, so each later merge would meet the same changes again and could conflict on them | Decided |
| D-43 | 24 Nov | Before a laptop's pull request merges, each tab cross-checks the other tab's commits. The developer at that laptop merges. The other developer approves shared files, `config`, prompts from the Data laptop, and files in the other laptop's folders | Two people cannot read everything. The other tab did not write the code, and it uses the result | Decided. In phase mode see D-47 |
| D-44 | 24 Nov | The turn for a migration, a dependency change or a contract change is held by an open issue with the label | A laptop no longer has one pull request per change, so an issue marks the turn | Decided |
| D-45 | 24 Nov | Nothing may sweep or rewrite the shared folder: no `git add -A`, `commit -a`, `--amend`, `stash`, `reset --hard`, `clean`, `rebase`, and no formatter on the whole repo. `main` is brought in by `uv run poe sync`, only when every tab has saved. The shared Claude Code settings block or ask for each of these | Any of them would catch or destroy the other tab's unsaved work | Decided |
| D-46 | 24 Nov | The extra packages go to session X, a third tab on the Data laptop from 1 December. A third developer takes X on a laptop named `extra` if gate G1 slips by more than a day | Nothing is cut (D-25), and the four tracks have no slack. It replaces D-37 | Decided |
| D-47 | 29 Nov | **Phase mode.** The developer starts a phase with one prompt per laptop. The sessions then do their tasks, land the laptop's work on `main` and report at the end of the phase. Paid runs, guard files, the shared server and open questions still wait for a person. `WORKFLOW.md` section 11 has the rules | The lead's decision. The developers' attention was the limit on four sessions | Decided. Changed by D-48, D-49 and D-50 |
| D-48 | 29 Nov | **Session L, the lead's own tab, owns the guard files:** `CLAUDE.md`, `.claude`, `.githooks`, `.github`, `scripts`, `WORKFLOW.md`, `PHASE_PROMPT.md` and the three tests that guard them. The commit hook refuses them from every other session on both laptops, also inside a merge. A guard file in a pull request no longer stops a landing. `pyproject.toml` stays shared and `config/models.yaml` and `config/app.yaml` stay session D's, but a guard test holds the `uv run poe` commands, the strength of the checks, the spend cap and the model of each role. The hook reads the session letter from the commit message, so it stops a mistake and not a tab that writes another letter | Under D-47 one guard file stopped the landing of every tab, and the pull request that brought phase mode could not land by its own rule. A rule kept by the hook needs no person at each landing | Decided |
| D-49 | 29 Nov | **A budget per phase, kept by code.** The lead writes `BUDGET` into the phase prompt. The lead tab opens it, and Claude Code asks the lead to confirm that: one click for the money of a phase. A Claude Code hook asks the budget gate, `scripts/budget.py`, before every command that names `vedic`. A paid command has one form, alone on its line, with `--max-usd` once. Inside the budget it passes and is counted. With no budget open, for one run above 20 US dollars, and beyond the pilots of sets and cards, Claude Code asks a person. Above the budget the run is refused. The three groups left the "ask" list of the shared settings | The lead's decision. A 2 dollar embedding run blocked five later tasks, so no phase could finish without a person. It changes rule 4 of `CLAUDE.md`. The cross-checks of sessions C and D asked for a count that code keeps | Decided |
| D-50 | 29 Nov | **Phase mode is the normal way of working.** One prompt, pasted into the lead tab of each laptop: `Brain` on the Answer laptop and `B` on the Data laptop. The lead tab keeps a watch on the bus about every 30 minutes, lands at least every four hours and at any hour, and answers or parks what the other tabs ask. A session that is unsure asks the owner, uses the written default, or parks the matter with the label `to-l`. It does not stop | The lead's decision. After five days 8 of 41 planned tasks were done, and every tab waited for a yes | Decided. It changes D-43 and D-47 |
| D-51 | 29 Nov | **Phases follow the work, not the calendar.** A phase ends when its tasks are ticked or parked. The lead tab then lands it, writes the phase report and starts the next phase in every tab by itself. A session that is done with a phase goes straight on. The dates in `BUILD_PLAN.md` are a plan and not a gate. The developers read the reports when they come | The lead's decision: "Don't go according to the dates. Just do the phase as they got completed." It changes D-47, where the developers held each gate before the next phase started | Decided |
| D-52 | 29 Nov | **The bus has a watch.** Each laptop's lead tab keeps `uv run poe bus watch` running. It looks at the labelled issues every minute and ends when something arrives for a session of that laptop. The lead tab then passes it on by message and starts the watch again | The lead's decision: nobody should have to read the bus, and a message should reach its tab as soon as it arrives. Before, a tab read its label only when it started a task, and an idle tab never did | Decided |
| D-53 | 29 Nov | **The branch `rebuild` is for reading only.** It holds a second design of the whole system, written by Himanshu Sharma on 29 November (last commit fbb9649). Nothing is pulled or merged from it, and no laptop switches to it. The lead picks ideas from it, and we build them in our own code. `REBUILD_COMPARISON.md` holds the comparison: what we do now, what `rebuild` does, what we took and what we left | The lead's decision after reading the comparison. `rebuild` has unit tests and has never run on the library or called a model. Our code has loaded the full library on both laptops and answered a real question end to end | Decided |
| D-54 | 29 Nov | **More questions are answered by code, with no model** (taken from `rebuild`). Lists of mantras by deity, by seer and by metre. Where a word occurs, by its exact pada form. A decline lists related mantras. A sentence that names a mantra it does not cite is dropped. Sukta names follow when the society confirms a list. These join the reference path, which answers by code today, and the mantra-quote and word-meaning paths, which are designed and wait for session A's dictionary | An answer by code is exact, costs nothing and comes at once. A model can get a list wrong, and code cannot | Decided |
| D-55 | 29 Nov | **Evaluation rests on questions that people write** (taken from `rebuild`). `human-v0`: 100 questions, then 200, written by the team without reading the passages first. A part of it is held out and runs once, before the freeze. `check-v0`: real answer points, some broken on purpose, to test the support check before we trust it. `exact-v0`: for the answers by code. Every gate runs on the full library, and people read 40 answers at the gate. `regression360` stays, as the guard that search does not get worse. The scholars' `gold` set stays the final measure when it arrives | Our 360 questions were written by AI from the passages themselves, so they share words with the text they must find and cannot show how a person's own question fares. A gate on a small corpus says little: C2's 0.74 on the test corpus was 0.50 to 0.52 on the full library. The scholars' set may come late, and a set the team writes is in our own hands | Decided |
| D-56 | 29 Nov | **Father and children: the writer reads the whole record of a selected passage.** Search stays on passages of about 500 characters, and a short record stays one passage. Every passage knows its record, its mantra and its place in the record. After the selector has picked, code adds the other passages of the same record, in order and within a limit, before the writer reads. A setting widens the family to every commentator on the mantra; both are measured. Every shown sentence still passes the exact-quote and support checks | The lead's decision, agreed with Himanshu. A small piece is found precisely, but the writer needs the commentator's whole thought: a selected piece alone can miss the sentence before or after it. No vectors exist yet, so nothing has to be embedded again | Decided. The setting is kept or changed by numbers |
| D-57 | 29 Nov | **The rest of our design stays, each part with the point where we look again.** Question sets, study cards and topics: each layer is kept or dropped by its Phase 2 numbers (`rebuild` builds none). Qdrant for vectors: look again after the demo (`rebuild` uses pgvector). Claude's citation feature: look again if the writer must move to another provider (`rebuild` cites numbered sentences). The deep path with the Opus check: look again if the theme questions show no gain (`rebuild` shows six selected mantras). A sentence may be shown unchecked when its support check takes over 4 seconds: look again when timing numbers exist (`rebuild` never shows an unchecked point). The React page by session X stays (`rebuild` serves plain HTML) | The lead's decision: what we do now is written down next to the other way, so that we can change a part later if the final results ask for it. Ours is measured on real data where it was tried: every quote exact on real passages | Decided |
| D-58 | 29 Nov | **A list for a metre shows the family, with a breakdown.** A question that names a main metre gets the main metre and every stored variant of it, shown by stored name, each with its own count. A question that names a variant gets that variant only. The answer does not say that a variant is the same metre: it shows what the library stores. Deity and seer names stay exact | The lead's decision. The library stores 1,201 metre names for 20,380 mantras. The name gayatri alone has 2,397 mantras, and the 158 stored names that contain it have 4,267. A visitor who asks for one metre most likely expects the family, and the breakdown keeps the list exact | Decided |
| D-59 | 29 Nov | **663 Atharvaveda mantras are left out of the lists by deity, seer and metre** until the society answers. In the society's export the three cells of these rows, in kands 14 to 19, hold the wrong kind of name: a metre under the deity, a seer under the metre. The rows are recorded in `data_issues`, their cells are not corrected and not guessed, and the mantras stay in the library, in search and in answers. The society is asked which column is right | The lead's decision. The loader reads the cells by their header names, so the fault is in the export (session A on #62). A list made by code is shown as exact, so a list that misses these mantras is better than a wrong one | Decided. Look again when the society answers |
| D-60 | 30 Nov | **Money is spent once, on the Answer laptop.** Every run that makes something to keep happens there, pilot and bulk alike: embeddings, question sets, study cards, theme drafts and recorded test runs. A session of the Data laptop hands such a run to session D with an issue, and session D runs it and answers with numbers and IDs. What a run makes lies on the Answer laptop, and the Data laptop gets a copy of the files when it needs them. The Data laptop keeps a small budget of 50 US dollars for single test questions and small test runs of its own code, and makes nothing to keep. Sessions A and B keep their code and their tests | The lead's decision: nothing that costs money is done twice, and the Answer laptop is the stronger machine while the Data laptop hangs under load. Under the plan before, the mini library would have been embedded on each laptop. The lead first had the Data laptop's budget closed and then set it to 50, so that small tests there are not blocked | Decided |
| D-61 | 30 Nov | **Session X runs on the Answer laptop**, as one more tab beside `C`, `D` and `Brain`, on the branch `answer`, from 30 November. It replaces the third tab on the Data laptop in D-46. The lead tab starts it with `PHASE-START`. Its files and its label `to-x` are unchanged | The lead's decision: the Data laptop hangs under load, the Answer laptop is the stronger machine, and session C's stream, which the page shows, is built there | Decided |
| D-62 | 30 Nov | **After the daily cap, an exact match still gets its approved answer.** When the cap is reached, a question whose text equals an approved question's text is answered with that approved answer. No embedding call and no model call is made for it. A question that is only similar gets the fixed reply, as before. The cap itself is unchanged | The lead's decision. An approved answer costs nothing to show, and the most asked questions still get their answer on a day when the cap is hit. A similar question would need a paid call to match | Decided |
| D-63 | 30 Nov | **The question sets are bought in steps.** First a comparison of 300 pilot passages with and without thinking, for cents. Then the sets for the mini library, about 5 US dollars, and its vectors. Then session B measures search on the mini library with and without the sets. The lead decides on the full run from those numbers | The lead's decision. The pilot cost twice its estimate, and the full run is now estimated at about 102 US dollars, above the limit of 95, or about 69 without thinking. The gain from the sets was measured only in C2, on a small corpus and with another embedding model (D-57) | Decided |
| D-64 | 30 Nov | **An exact match gets its approved answer before the first model call, on every day.** In normal mode too, a first question whose text equals an approved question's text is answered with that approved answer before the understand step runs. Code's own routes come first: small talk, a bare reference, a list. It is never used for a follow-up. The lookup uses the reply language that code reads from the question. When that finds nothing, the question takes the normal path and nothing is lost. The audit row and the ask-log record are written as for any answer | It is what D-62 already does after the cap, so the same words get the same approved answer on every day. A repeated question saves about 1.8 seconds and one model call. One thing changes: the model's route is no longer asked for those exact words, so the approved answer is shown even if the model would today call the same words out of scope or ask back. A person approved that answer for those words, and a person can retire it. Decided by the lead tab in phase mode on session C's question and told to the lead, who can reverse it | Decided |

## 4. Not building

- An AI-extracted knowledge graph or a graph database
- Open-ended agent loops
- LangChain, LlamaIndex or similar
- A cache of generated answers
- OpenSearch
- Anything in Rust
- IndicXlit and llm-guard, for the reasons in the code study

## 5. Experiment results

Each experiment in `BUILD_PLAN.md` section 5 gets one file in `docs/experiments`, written by the session that ran it. The file holds the setup compared, the numbers, and the words "Kept" or "Dropped". When a result changes a decision above, a new row is added to the log.

## 6. The plan at a glance

| Phase | Dates | Gate |
|---|---|---|
| 0 Setup | 24 to 25 Nov | Two laptops and four sessions ready, contracts frozen, gateway working |
| 1 Foundation and baseline | 26 to 30 Nov | First end-to-end answer on the full library, baseline numbers |
| 2 Knowledge layers | 1 to 5 Dec | Normal path complete, every layer kept or dropped by numbers |
| 3 Deep path and hardening | 6 to 10 Dec | Feature complete, targets measured |
| 4 Fix, freeze, demo | 11 to 15 Dec | Frozen and rehearsed |
| Demo | 16 Dec | |

The full plan is in `BUILD_PLAN.md`, the design is in `ARCHITECTURE.md`, and the working model is in `WORKFLOW.md`.
