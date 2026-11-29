# Team

Two developers. Session D filled this in on 29 November 2026 (SETUP part 7). The GitHub users are the authors of the two laptops' first pull requests, #1 and #2.

## The two developers

| Role | Name | GitHub user | Laptop | Branch | Sessions |
|---|---|---|---|---|---|
| Lead | Tejash Chauhan | `Tejash16` | Answer | `answer` | C and D, and the lead's own tab L |
| Second developer | Kedar | `WISEMEN-Games` | Data | `data` | A and B, and X from 1 December |

## The sessions

Each session is a Claude Code tab in the laptop's one folder, named with its letter. The lead's tab is named `Brain`.

| Session | Track | Laptop | Tab name | Commit messages start with | Label for issues | Ready |
|---|---|---|---|---|---|---|
| A | Library and knowledge | Data | `A` | `A1.2 ...` | `to-a` | 25 Nov, #2 |
| B | Search | Data | `B` | `B1.3 ...` | `to-b` | 25 Nov, #2 |
| C | Answer | Answer | `C` | `C1.2 ...` | `to-c` | 25 Nov, #1 |
| D | Quality and platform | Answer | `D` | `D0.1 ...` | `to-d` | 25 Nov, #1 |
| X | Extra packages | Data | `X` | `X1.1 ...` | `to-x` | |
| L | The lead's tab | Answer | `Brain` | `L: ...` | `to-l` | 29 Nov |

A session is ready when its "Session ready" task is ticked on `main`. Session L has no such task. It writes no product code: it owns the guard files, and in a phase it leads the Answer laptop.

## Who leads a phase

| Laptop | Lead tab | What you paste into it |
|---|---|---|
| Answer | `Brain` | The prompt in `PHASE_PROMPT.md` |
| Data | `B` | The same prompt |

## Who to ask

| About | Ask |
|---|---|
| Tables, IDs, what a column means | Session A |
| Why a passage was or was not found | Session B |
| Why an answer was written, dropped or declined | Session C |
| Keys, cost, the server, test numbers | Session D |
| The web page, the review screen | Session X |
| A rule, a hook, a setting, CI, where the work stands | Session L, the lead's tab |
| A change to the contracts | Every session it affects. The lead, if one of them objects |
| Scope, the society, the scholars, bulk paid runs, a higher budget | The lead |

In the same folder, ask by message. On the other laptop, ask with an issue that carries the session's label. What only the lead can answer is parked as an issue with the label `to-l`.
