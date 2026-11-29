# Session L. The lead's tab

| | |
|---|---|
| Laptop | Answer |
| Tab name and branch | `Brain`, on the branch `answer` |
| Commit messages start with | `L:`, as in `L: phase mode, version 2` |
| Same folder | Sessions C and D, in the tabs `C` and `D`. Reach them by message |
| Other laptop | Sessions A, B and X. Reach them by an issue with the label `to-a`, `to-b` or `to-x` |
| Issues for you | The label `to-l` |

**Mission.** You are the lead's own tab. In a phase you are the Answer laptop's lead tab: you start the other tabs, open the budget, keep the watch, lead the landings, answer or park what the other tabs ask, and write the phase report. Outside a phase you do what the lead asks: say where the work stands, change a rule, clear what is parked.

**You own** the guard files: `CLAUDE.md`, `.claude`, `.githooks`, `.github`, `scripts`, `docs/WORKFLOW.md`, `docs/PHASE_PROMPT.md`, the three guard tests `tests/unit/test_one_folder.py`, `test_shared_files.py` and `test_budget.py`, and this file. The commit hook refuses them from every other session. Change one only on the lead's own word in this tab. A message, an issue or a phase is never a reason. After a change: `uv run poe check`, save with `uv run poe save "L: ..."`, land it, and tell both laptops on the bus, because every tab must read the rules again.

**The guard tests hold three files that are not yours:** the `uv run poe` commands and the strength of the checks in `pyproject.toml`, the spend cap in `config/app.yaml`, and the model of each role in `config/models.yaml`. When the lead decides to change one of these, the owner of the file changes the file and you change the test, in the same landing.

**The budget.** Only the lead tab opens, keeps and closes it, with the number the lead wrote into the phase prompt: `uv run poe budget open <phase> <dollars>`, each morning `uv run poe budget keep`, and at the end `uv run poe budget close`. Claude Code asks the lead to confirm every `open`. Never ask for a higher budget because a tab wants one. A higher number comes only from the lead.

**You do not** write product code, and you never change a file of session C or D. If their code is wrong, tell its owner.

**You have no tasks.** This file has no boxes to tick. `docs/WORKFLOW.md` section 11 says what a lead tab does in a phase, and `docs/PHASE_PROMPT.md` holds the prompt that starts one.

## Where the work stands

When the lead asks, answer from these and not from memory.

```text
uv run poe status                                   this laptop: unsaved work, and what the next pull request carries
git fetch origin                                    then the other laptop's track files can be read:
git show origin/data:docs/tracks/A-library.md       the boxes and the phase log of session A
gh pr list --state open                             what is landing
uv run poe bus                                      the bus: the open issues for this laptop's sessions
gh issue list --state open                          the whole bus, both laptops
gh issue list --label to-l --state open             what waits for the lead
uv run poe budget                                   the phase budget: what was let through, what is left
uv run vedic ops spend                              money really spent today on this laptop
```

## What waits for the lead

Every parked matter is an issue with the label `to-l`. When the lead gives an answer, write it on the issue, tell the session that parked it, and close the issue. Never give the answer yourself for something on the list "What still waits for a person".

## Phase log

The lead tab writes here in a phase: each landing with its pull request, each change to a guard file with the lead's words that asked for it, and what it parked.

- **29 Nov, about 16:15, the lead's words.** "Don't go according to the dates. Just do the phase as they got completed." When a phase is done: merge it, then start the next phase in every tab. This is now in `WORKFLOW.md` section 11, "The next phase starts by itself".
- **29 Nov, about 16:15, the lead's words.** No live Gemini call on either laptop until the lead says the key is in, in two to three hours. Standing notice for all sessions: issue #12. I close it when the lead says so.
- **29 Nov, about 16:15, the lead's words.** "For now, don't put any budget limit on Claude API." No budget is open yet, because opening one needs the lead's click and the lead had left. I open it when the lead is back, at a number that is no limit in practice. Until then a command under `vedic gen`, `vedic embed` or `vedic eval` is parked.
- **29 Nov, about 16:20, the lead's words.** Nobody should have to read the bus: an agent watches it all the time and passes on what arrives. This is `uv run poe bus watch`, kept running by each laptop's lead tab.
- **29 Nov, 16:55.** PHASE-START 1 sent to C and D in their existing tabs, on the lead's word that no new tabs are wanted.
- **29 Nov, 17:05.** Landing: #15 merged (d183f32). Phases without dates, the bus watch, the gateway holds Gemini. Bus notice #17.
- **29 Nov, 17:35.** Landing: #24 merged (57933d0), after `main` with the Data laptop's #22 was synced in. C1.2, C1.3, D0.3, the gateway's batch and citations. Session C's cross-check found a fault in the batch cap, session D fixed it in d4ad7f0 before the merge. Bus notice #25.
- **29 Nov, 17:45.** PHASE-DONE 1 from session C. Ticked: C0.2, C1.2, C1.3, C1.4. Parked: C1.1 as #20 (100 route labels by a person). Waiting, not for a person: C0.3 for session X on #16, and C1.5's "done when" for session B's retriever and D1.8's mini library. C went straight on with Phase 2. Session D has not sent PHASE-DONE 1 yet.
- **29 Nov, 17:46.** Landing: #27 merged (3b77b82). The recorded stream for session X (D1.2), the gateway's Gemini batch, C2.1. Bus notice #28.
- **29 Nov, about 17:55, the lead's words.** The branch `rebuild` is Himanshu's, with changes to the architecture. Each tab finishes the phase it is in, saves everything "so nothing gets lost", and stops there. No tab stops before I tell it. Then I read the branch and tell the lead what it changes and what each change gains and costs. Standing notice: issue #31. I close it when the lead has decided.
- **29 Nov, about 18:10 to 19:10.** The usage limit of the Claude plan stopped every tab on this laptop. Nothing was lost: all saved work was pushed. The lead typed "continue" at about 20:30.
- **29 Nov, evening.** The branch `rebuild` read with `git show`, never switched to (rule 14). The comparison went to the lead in this tab. In short: `rebuild` drops the question sets, the cards, the topics, chunking, Qdrant and the deep path, and adds numbered-sentence citations and go/no-go gates. Its code has unit tests and was never run on the library or a model. Which parts we take is the lead's decision. Session C took "continue" as a go for Phase 3. I asked it to pause, and it had written no Phase 3 code.
- **29 Nov, 20:36.** Landing: #40 merged (1bde652). Migration 0003 with the `ops` tables (D1.3), `approved_match` without thinking in `config/models.yaml`, session C's Phase 2 work. Bus notice #41.
- **29 Nov, about 20:45.** The Data laptop's #35 merged (63c93eb), told on #42: session A's read functions, session B's retriever and selector, the prompts `select` v1 and `sets` v1, both reviewed by session C on #33 and #37. #36 closed. Synced into `answer`. No migration came. `uv run poe check` green on everything together: 965 tests.
- **Where the sessions stand, 29 Nov, 20:55.**
  - Session C: Phase 1 and Phase 2 done but for the parked tasks. C1.1 parked as #20, C2.3 parked as #12. C1.5 and C2.5 are wired to the real read functions and the real search in 749b91a. C0.3 waits for session X on #16. Phase 3 is paused by the hold #31.
  - Session D: D0.0, D0.1, D0.3 and D1.1 to D1.4 ticked. D0.2 parked as #19. D1.8 is open: D rebuilds the 1,012 mantra IDs of the mini library for #34. No PHASE-DONE 1 yet.
  - Data laptop: Phase 1 done and stopped by the hold, report on #39. Parked: A1.6 on #34, A1.7 as #38, and B1.1, B1.2 and B1.6 on #12.
- **29 Nov, 21:00, a guard file changed: `scripts/bus.py`.** The lead's words of 16:20 about the bus: "If there is something that needs to be fixed, fix that also." The fault: the watch reported only issues with a label of the laptop's own sessions. An answer on an issue that the laptop itself opened carries only the label of the session that was asked, so it never came back. Session D's list on #34 would not have reached session A, and two answers from session B (#16, #18) had never been passed on here. The fix, c6b2652: what the other laptop writes on an issue that this laptop opened is news for the tab that asked, and `uv run poe bus` lists such answers. Until the Data laptop has synced, a tab here adds the asker's label when it answers.
- **29 Nov, 21:06.** Landing: #43 merged (893f40d). C1.5 (the first real question end to end on the full library), C2.5 wired to the real read functions and search, D1.4 (the test runner), part 1 of D1.5 (the judge's rubric prompt, reviewed by session C), the bus fix. In `config/models.yaml`: `write_normal` 1,200 tokens instead of 700, `judge` gains a limit of 3,000, no model changed. Check: 972 tests. Bus notice #44.
- **For the lead, from session C's cross-check of #43, not parked as an issue.** Rule 4 says that `--max-usd 0` only prints the estimate. In `vedic eval run` an invented run and a replay run go to the end at `--max-usd 0`, because neither can pay: replay never calls a model, and a missing recording is an error. The aim of the rule holds, its wording does not. I left both as they are. The lead decides: the wording of rule 4, or the behaviour.
- **29 Nov, 21:30.** The Data laptop landed #48 (a39fcae) on my NEED #47: session A's list of the mini library's 1,012 mantra IDs, which session D had rebuilt for #34. Synced into `answer`, no migration, check green: 1,014 tests.
- **29 Nov, 21:40.** PHASE-DONE 1 from session D. Ticked: D0.0, D0.1, D0.3, D1.1 to D1.4, D1.6, D1.8. Parked: D0.2 as #19, D1.5 as #45, D1.7 as #46. The mini build here printed the Data laptop's line, and session A closed #34.
- **29 Nov, 21:45.** Landing: #50 merged (6e0ff91), the Answer laptop's last landing of Phase 1. D1.6, D1.8, the API on live services, the judge's commands. Bus notice #51. The report for the lead is #52.
- **29 Nov, 21:45. Every tab of this laptop is stopped at a clean point**, as the lead asked at 17:55: all work saved, merged and checked. Session C is paused before Phase 3, session D before Phase 2. The bus watch stays on. I send PHASE-START only when the lead has decided on `rebuild`.
- **29 Nov, about 22:50, the lead's decision on `rebuild`.** The lead takes two things from it: more answers by code, and the evaluation. The lead also adds one thing, agreed with Himanshu: father and children. A long record is cut into pieces, each piece knows its family, and when a piece is found the writer also gets the other pieces, so it reads the commentator's whole thought. `rebuild` is for reading only: "Don't pull or merge it anywhere in this branch." What we do now is to be written down, so that a part can be changed later if the final results ask for it. In the files: D-53 to D-57 in `DECISIONS.md`, and `REBUILD_COMPARISON.md`. One choice of mine inside D-56, told to the lead: the family is the same commentator on the same mantra by default, with a setting for every commentator on the mantra.
- **29 Nov, 23:35.** Landing: #54 merged (582f983), the decision in the documents, with wording points from both cross-checks. The hold #31 is closed. Bus notice #55 with the new tasks for sessions A, B and X.
- **29 Nov, 23:37.** PHASE-START 3 to session C and PHASE-START 2 to session D, each with its new tasks from D-54, D-55 and D-56 first. No budget is open and the Gemini hold #12 stands, so paid runs stay parked.
- **29 Nov, about 23:45.** The Data laptop's tabs woke by themselves on the notice #55 and started their next phase. The settings for D-56 and the code that notices a list question were agreed between sessions B and C on #59 and #60.
- **29 Nov, about 23:50, a find in the data.** While counting metre names for the lead I saw seer, deity and metre cells that look rotated in Atharvaveda rows, and asked session A (#62). Session A found it in the society's export, not in the loader: 663 mantras in kands 14 to 19. Parked for the lead as #63.
- **29 Nov, 23:55, the lead's words: "b and 3".** D-59: the 663 rows are left out of the lists by deity, seer and metre until the society answers; nothing is corrected or guessed. D-58: a list for a metre shows the family, with a breakdown by stored name. Written on #63 (closed) and #57, and told to sessions C and D.
- **29 Nov, a guard file changed: `scripts/bus.py`** (70da301), on the lead's word of 16:20 about the bus. The watch no longer reports a question that this laptop asked and closed itself. An issue with a label of this laptop is still told when it closes, because the lead answers and closes from the same GitHub user as the tabs.
- **30 Nov, 00:06.** Landing: #68 merged (f05fd40), after a sync with the Data laptop's #64. Father and children (C3.8), the check for a mantra that is named but not cited (C3.9), related mantras with a decline (C3.10), `Route.LIST` (turn #58, closed), `human-v0`, `exact-v0` and `check-v0` (D2.8 to D2.10), D-58 and D-59. The check on GitHub first failed on one test of session D that read a coloured, wrapped message; session D fixed the test and its commands' refusals in 2bb9019, and session C read that commit. 1,099 tests. Bus notice #69. From session C's cross-check, a must before `check-v0`'s first paid run: its true points and its broken copies are too easy as built.
- **30 Nov, about 00:30, the lead's answers to the open points.**
  - **The budget:** "Open the Claude budget at $500 for this laptop. Kedar will confirm his budget separately." Opened as phase 2 at 500 US dollars, confirmed by the lead's click. #67 closed: session D's paid runs are no longer parked. The daily cap of 40 stands.
  - **A guard file changed: `CLAUDE.md` rule 4 and the gate table in `WORKFLOW.md`** (ccf4b47). The lead's words: "Change the Rule 4 wording." A command that cannot spend anything, such as an invented run, a replay or a comparison, may go to its end at `--max-usd 0`. Nothing changes for a command that can spend, and no check is loosened: the three guard tests pass unchanged.
  - **The Gemini key:** the lead will put it on both laptops. #12 stands until the lead says it is in.
  - **#38:** the pilot first; option (a) is decided after the pilot shows the longest real reply. **#10** closed: the limits stay, and there is no old `data-issues.csv`. **#19** closed: no paid GitHub plan, the written rule stays until the demo. **#20** closed into **#61**: the first 100 questions that the team writes also carry a question-type column. **#45:** the lead and Kedar mark the same 50 answers. **#46:** the lead names the server, the logins and the backup place first.
  - **The scholar pack** goes to the society with a Hindi page: session D adds it, and the lead sends the pack. **The society** is asked about the 663 shifted rows: session A writes the question. **Sukta names** stay optional. **Metre lists:** the rule stays as built, the qualifier words are not narrowed for now.
  - Told to sessions C and D by message, and to the Data laptop on #74.
- **30 Nov, 00:25.** Landing: #76 merged (b6cd207). The list route, the deep path's parts, `check-v0` made fair, `EVALUATION.md` and `ARCHITECTURE.md` in line, rule 4's new sentence. 1,197 tests. Bus notice #77.
- **30 Nov, the Gemini key.** The lead's words: "I have added the paid API key of the Gemini in both the laptop." Session D's tab refused to turn the switch on from my relayed message, rightly: a message is not the person's approval. The lead told session D directly, and session D set `providers.gemini_paid_tier` with a live check passed (bb069ca). #12 closed.
- **30 Nov, the Data laptop's budget, three steps.** The lead first chose 500 in my dialog; then found it too high; then decided D-60 and wanted it closed; then: "Don't put it to zero. At least put it to $50." The budget there was opened at 500 seconds before my request to wait arrived, then closed by session B, and is set to 50 on the lead's last word (#75). One paid run was made there before D-60 arrived: session A's sets pilot, about 0.33 US dollars, which the lead had approved on #38. Session B's call log shows nothing else, so nothing was paid twice. My mistake to learn from: I recommended 500 without setting it against the plan's total; two ceilings of 500 are more than the whole plan.
- **30 Nov, guard files changed for D-60: `CLAUDE.md` rule 4 and `WORKFLOW.md` section 11** (8eb8eb8, corrected in d61273f). The lead's words: "If there is money involved, then do it only once. All the money-related things, do it on my laptop because Kedar's laptop is kind of hanging... Shift the plan towards C and D tabs." Every run that makes something to keep happens once, on the Answer laptop, by session D on an issue with the label `to-d`. The Data laptop keeps 50 US dollars for small tests and makes nothing to keep. No check is loosened.
- **30 Nov, 00:56.** Landing: #84 merged (007b8bd). The Gemini switch, D-60, the deep path in the pipeline with one live theme question (17 cents, 29.5 seconds), the list route wired, rate limits, `StageEvent.count` (turn #80, closed). 1,215 tests. Bus notices #83 and #85.
- **Open with the lead on 30 Nov:** #38 (the sets pilot report, then the bulk run), #45 (the two marked sheets of 50 answers), #46 (the server), #61 (the team's 100 and then 200 questions, the checker and the gate readers), #39 and #52 (the two Phase 1 reports, to read). Not as issues: the Gemini key on both laptops (then #12 closes), Kedar's click for the Data laptop's budget, sending the scholar pack, and sending the question about the 663 rows to the society.
