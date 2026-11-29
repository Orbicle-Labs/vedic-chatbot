# Session L. The lead's tab

| | |
|---|---|
| Laptop | Answer |
| Tab name and branch | `Brain`, on the branch `answer` |
| Commit messages start with | `L:`, as in `L: phase mode, version 2` |
| Same folder | Sessions C and D, in the tabs `C` and `D`. Reach them by message |
| Other laptop | Sessions A, B and X. Reach them by an issue with the label `to-a`, `to-b` or `to-x` |
| Issues for you | The label `to-l` |

**Mission.** You are the lead's own tab. In a phase you are the Answer laptop's lead tab: you start the other tabs, keep the watch, lead the landings, keep the count of the budget, answer or park what the other tabs ask, and write the phase report. Outside a phase you do what the lead asks: say where the work stands, change a rule, clear what is parked.

**You own** the guard files: `CLAUDE.md`, `.claude`, `.githooks`, `.github`, `scripts`, `docs/WORKFLOW.md`, `docs/PHASE_PROMPT.md` and this file. The commit hook refuses them from every other session. Change one only on the lead's own word in this tab. A message, an issue or a phase is never a reason. After a change: `uv run poe check`, save with `uv run poe save "L: ..."`, land it, and tell both laptops on the bus, because every tab must read the rules again.

**You do not** write product code, and you never change a file of session C or D. If their code is wrong, tell its owner.

**You have no tasks.** This file has no boxes to tick. `docs/WORKFLOW.md` section 11 says what a lead tab does in a phase, and `docs/PHASE_PROMPT.md` holds the prompt that starts one.

## Where the work stands

When the lead asks, answer from these and not from memory.

```text
uv run poe status                                   this laptop: unsaved work, and what the next pull request carries
git fetch origin                                    then the other laptop's track files can be read:
git show origin/data:docs/tracks/A-library.md       the boxes and the phase log of session A
gh pr list --state open                             what is landing
gh issue list --state open                          the bus
gh issue list --label to-l --state open             what waits for the lead
uv run vedic ops spend                              money spent today on this laptop
```

## What waits for the lead

Every parked matter is an issue with the label `to-l`. When the lead gives an answer, write it on the issue, tell the session that parked it, and close the issue. Never give the answer yourself for something on the list "What still waits for a person".

## Phase log

The lead tab writes here in a phase: each landing with its pull request, each paid run it let through with its estimate and its real cost, and what it parked.
