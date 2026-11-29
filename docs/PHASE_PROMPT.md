# The phase prompt

This is the only prompt you paste in normal work. `docs/WORKFLOW.md` section 11 has the rules behind it.

## What you paste, and where

| When | Laptop | Into the tab | What |
|---|---|---|---|
| To start a phase, and again each morning | Answer | `Brain` | The prompt below |
| To start a phase, and again each morning | Data | `B` | The prompt below |

Nothing else is pasted. The kickoff prompts in the track files are for manual mode only: one task, under your eye, with a yes at each step. Do not paste one in a phase.

## Before you paste

1. Start Docker Desktop.
2. Open the folder `vedic-chatbot` in VS Code. Close every old Claude Code tab of this project.
3. Open one new tab per session and name each with `/rename`: `Brain`, `C` and `D` on the Answer laptop, and `A` and `B` on the Data laptop, with `X` from 1 December.
4. Set every tab to Auto mode and to the same model. Never use the mode that skips permissions.
5. Paste the prompt into the lead tab. Type nothing into the other tabs. The lead tab starts them.

Then you can leave. The lead tab tells you when the phase has ended on its laptop. What waits for you in the meantime is listed by `gh issue list --label to-l --state open`. You can ask the tab `Brain` at any time where the work stands.

## The two lines you may change

- `PHASE: next` is the lowest phase in which a session on that laptop still has a task that is neither ticked nor parked for you. Write a number, as in `PHASE: 1`, to name the phase yourself. Open tasks from earlier phases are always done first.
- `BUDGET: 0` means no paid run without you: Claude Code asks a person before each one. `BUDGET: 25` is your yes for up to 25 US dollars of paid runs in this phase on this laptop. Code keeps the count and refuses a run that does not fit. A single run above 20 US dollars still asks a person, so the bulk runs of sets and cards wait for you whatever the budget says. The gateway's daily cap stays the hard stop. Pasting the prompt again for the same phase keeps the count. A higher number raises the budget.

## The prompt

```text
PHASE: next
BUDGET: 0

Run this phase on this laptop in phase mode. You are this laptop's lead tab for the phase.

1. Run "uv run poe doctor" and "uv run poe status". If the laptop or the branch is wrong, stop
   and tell me. If Postgres or Qdrant is down, run "uv run poe up" once and check again.
2. If nothing is unsaved, run "uv run poe sync", and then "uv run poe migrate" if it says a
   migration arrived. If something is unsaved, leave it: its owner saves it when it starts,
   and the first landing brings main in.
3. Now read these from disk, also if you read them before, because the rules may have changed:
   CLAUDE.md, docs/WORKFLOW.md with section 11 last, the phases and their gates in
   docs/BUILD_PLAN.md section 4, and the track file of every session on this laptop.
4. Work out the phase. "next" is the lowest phase in which a session on this laptop has a task
   that is neither ticked nor marked PARKED. Then run
   "uv run poe budget open <phase> <dollars>" with the number from the BUDGET line above.
5. Tell me in three lines: which session you are, which phase this is, and the budget.
6. List the sessions you can message. Send each other session of this laptop:
   "PHASE-START <number>. You are session <its letter>. The budget of this laptop is
   <dollars> US dollars, and the budget gate keeps the count. Read CLAUDE.md and
   docs/WORKFLOW.md section 11 from disk, then follow section 11."
7. Lead the phase as section 11 says: set the watch, read the bus, lead the landings, answer
   or park what the other tabs ask, and do your own tasks if your track file has tasks.
8. When every tab has sent PHASE-DONE and nothing here can move, do the last landing, close
   the budget, open the phase report issue, and tell me "PHASE <number> ENDED on this
   laptop" with what waits for me.

Do not ask me to approve a plan, a save, a sync, a pull request or a merge. Do not end your
turn with a question. What needs a person is parked as section 11 says, and the work goes on.
```

## If something does not start

| What you see | What to do |
|---|---|
| A tab did not start within five minutes | Type into it: `PHASE-START. You are session C.` with its own letter |
| A tab stands still and its dot is blue | A permission prompt is open in it. Click yes or no |
| The lead tab says a doctor line fails | Fix what it names. Most often Docker Desktop is not running |
| The first start on a laptop after the rules changed | Before you open the tabs, run `uv run poe sync` in a terminal. The tabs then start with the new rules and settings |
| The phase stopped overnight | The laptop slept or the Claude plan reached its limit. Paste the prompt again |
| You want to know what the paid runs cost | `uv run poe budget` shows what was let through. `uv run vedic ops spend` shows the real cost of today |
