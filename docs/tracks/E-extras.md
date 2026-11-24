# Session X. Extra packages

| | |
|---|---|
| Laptop | Data by default, from Tuesday 1 December |
| Tab name and branch | `X`, on the branch `data` |
| Commit messages start with | `X` and the task ID, as in `X1.2 answer view: ...` |
| Same folder | Sessions A and B, in the tabs `A` and `B`. Reach them by message |
| Other laptop | Sessions C and D. Reach them by an issue with the label `to-c` or `to-d` |

**Why this session exists.** Four core sessions carry the four tracks. The first plan also held work for an added developer: the web chat page, the review screen, the page of numbers and a few smaller packages. All of it is still in scope. Session X is a fifth session that takes it, so nothing is dropped and the core sessions are not slowed. It is a third tab in the Data laptop's folder.

**When it runs.** The tab `X` is opened when one of the two core sessions on its laptop is waiting: on a batch job, on the scholars, or on the other laptop. Its tasks are small and stand alone. If a third developer joins, X is the first thing to hand over. They follow `SETUP.md`, run `uv run poe laptop extra` on their own laptop, and take this file. Their branch is `extra`.

**You own:** `web`. It has its own tools: run `npm` commands inside `web`, and tell the other tabs before `npm install`.

**In other sessions' folders:** tasks X3.1, X5.1 and X6.1 add files to a folder that belongs to session A or D, and X7.1 adds a shared file in `docs`. Do them only when that session has asked, by message or on an issue with the label `to-x`. Say so in the commit, because the hook refuses it otherwise: `uv run poe save "X5.1 for A: profiles for three works" <the files>`. Files in session D's folders also need the lead's approval of the pull request, because D runs on the other laptop.

**You consume:** from session D, through `main`: the event list in ARCHITECTURE 6.5, the recorded stream `tests/fixtures/stream_invented.jsonl`, the review API and the `ops` tables. From session A, in the same folder: the dictionary parser.

Tick a task's box when its "done when" line is true, and save the track file with the task's last commit.

## Tasks

- [ ] **X0.0 Session ready.** In the tab named `X`, on the branch `data`: `uv run poe doctor` passes, a session in this folder has answered your HELLO, and you tick this box and save it with `uv run poe save "X0.0 session ready"`. *Done when:* the box is ticked on `main`, after the laptop's first pull request.

### The web chat page (1 to 8 December)

- [ ] **X1.1 Skeleton and a fake stream.** TypeScript, React and Vite in `web`. A small fake server that replays the recorded stream as server-sent events. Ask session D, on an issue, for a CI step that builds the page. *Done when:* `npm run dev` shows a question box, and the replayed answer arrives sentence by sentence.
- [ ] **X1.2 The answer view.** Progress lines while waiting. Each checked sentence as it arrives. The references panel. The approved mark. The not-found reply. *Done when:* every event in ARCHITECTURE 6.5 is handled and tested against the recorded stream.
- [ ] **X1.3 Questions and reports.** The clarifying question with its choices. Follow-up questions in one conversation. The "detailed answer" button. The "report this answer" button.
- [ ] **X1.4 Languages and phones.** Hindi and English interface from one translations file. A layout that works on a screen 360 pixels wide. The privacy line: questions are stored to improve the service, so do not enter personal details.
- [ ] **X1.5 Live on the server.** With session D: the built page is served on the server and talks to the real API. *Done when:* a question typed on a phone gets a streamed answer with references.

### The review screen and the numbers (8 to 10 December)

- [ ] **X2.1 Review screen.** On session D's review API, behind the admin login: list draft answers and reported answers, read a draft with its sources, approve it, retire it.
- [ ] **X4.1 Page of numbers.** From an endpoint session D provides over the `ops` tables: cost per day, time per stage, share of declines, most asked questions.

### Smaller packages, each only when its owner asks

- [ ] **X3.1 Red-team questions.** About 150 attack questions in Hindi, English and Roman Hindi, in session D's set format: prompt leaks, instructions hidden in questions, off-library requests, cost attacks. Session D runs them.
- [ ] **X5.1 Dictionary parser profiles.** The works after the first five, with session A's parser. *Done when:* for each accepted profile, a human has checked 300 sampled entries and at least 95% are right.
- [ ] **X6.1 Sanskrit question set.** 100 questions whose answer is only in a Sanskrit work, drafted for the scholars to check, in session D's set format.
- [ ] **X7.1 Committee guide.** A draft of how to ask, how to approve an answer and how to report one. Session D finishes it.

## Starting the web page

```text
npm create vite@latest web -- --template react-ts
```

The `web` folder already holds a README. When the tool says the folder is not empty, choose to ignore the existing files and continue. The page holds no key and no business rule. Everything it shows comes from the API.

## Kickoff prompt

Paste this at the start of every new conversation in the tab named `X`. Close the old conversation first, then name the new one with `/rename X`.

```text
You are session X, Extra packages. You run in the Claude Code tab named X on the
Data laptop. Sessions A and B work in this same folder at the same time, in the tabs named
A and B.

1. Read CLAUDE.md, docs/WORKFLOW.md, docs/ARCHITECTURE.md sections 6.4, 6.5 and 11,
   and docs/tracks/E-extras.md.
2. Run "uv run poe doctor" and "uv run poe status". The laptop must be data and the
   branch must be data. If not, stop and tell me. Files listed under another session
   are that session's work in progress. Leave them alone.
3. List the sessions you can message. Tell me the name you answer to, which must be X,
   and find the sessions named A and B in this same folder. If a name is wrong or one is
   missing, tell me (SETUP.md part 6 has the fix) and carry on. Message them only when
   docs/WORKFLOW.md section 6 says so. A HELLO is sent only in the task "Session ready".
4. Run "gh issue list --label to-x --state open" and tell me what the issues ask.
5. Take the task in docs/tracks/E-extras.md that I name, or the first unticked web task if
   I name none, and follow the task loop in docs/WORKFLOW.md section 4. Show me your plan
   and wait for my yes.
```
