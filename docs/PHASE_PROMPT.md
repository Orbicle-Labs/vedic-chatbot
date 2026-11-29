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
6. If you wrote a budget above 0, stay for about two minutes. The lead tab asks you once to confirm the budget: click yes. It asks only for a new phase or a new number.

Then you can leave. The lead tab tells you when the phase has ended on its laptop. What waits for you in the meantime is listed by `gh issue list --label to-l --state open`. You can ask the tab `Brain` at any time where the work stands.

## The two lines you may change

- `PHASE: next` is the lowest phase in which a session on that laptop still has a task that is neither ticked nor parked for you. Write a number, as in `PHASE: 1`, to name the phase yourself. Open tasks from earlier phases are always done first. You name only the first phase: when it is done, the lead tab lands it and starts the next one by itself, whatever the dates in the plan say.
- `BUDGET: 25` is your yes for up to 25 US dollars of paid runs on this laptop, counted from your click and across the phases that follow. Code keeps the count and refuses a run that does not fit. Write the same number each morning: the count goes on. A new number is confirmed with one click.
- `BUDGET: 0` means no paid run without you. It also closes a budget that was open. Claude Code then asks a person before each paid run, and the sessions park those runs.

Whatever the budget says, three things still ask a person: one run above 20 US dollars, more than the 2 dollar pilot of `vedic gen sets`, and more than the 5 dollar pilot of `vedic gen cards`. So the bulk runs of sets and cards wait for you. The gateway's daily cap stays the hard stop.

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
3. Read the track file of every session on this laptop and work out the phase. "next" is the
   lowest phase in which one of them has a task that is neither ticked nor marked PARKED.
4. The budget. Run "uv run poe budget" and then exactly one of these:
   - BUDGET above is 0: run "uv run poe budget close" if a budget is open.
   - A budget is open at the number above: run "uv run poe budget keep".
   - Otherwise: run "uv run poe budget open <phase> <dollars>". Claude Code asks me to
     confirm that command, and I am still here for that one click.
5. Now read these from disk, also if you read them before, because the rules may have changed:
   CLAUDE.md, docs/WORKFLOW.md with section 11 last, and the phases and their gates in
   docs/BUILD_PLAN.md section 4.
6. Tell me in three lines: which session you are, which phase this is, and what
   "uv run poe budget" shows.
7. List the sessions you can message. Send each other session of this laptop:
   "PHASE-START <number>. You are session <its letter>. The budget of this laptop is
   <dollars> US dollars, and the budget gate keeps the count. Read CLAUDE.md and
   docs/WORKFLOW.md section 11 from disk, then follow section 11."
8. Lead the phase as section 11 says: keep "uv run poe bus watch" running in the background
   and pass on what arrives, lead the landings, answer or park what the other tabs ask, and
   do your own tasks if your track file has tasks.
9. When every tab has sent PHASE-DONE, land, open the phase report issue, tell me
   "PHASE <number> ENDED on this laptop" in one line, and start the next phase at once: run
   "uv run poe budget keep" and send PHASE-START with the next number. Do not wait for me and
   do not go by the dates in the plan. Stop only when no task on this laptop can move. Then
   close the budget and tell me what waits for me.

After step 4, do not ask me to approve a plan, a save, a sync, a pull request or a merge, and
do not end your turn with a question. What needs a person is parked as section 11 says, and
the work goes on.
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
| Every command that names `vedic` is refused with a hook error | The budget gate cannot start. Run `uv run poe budget` in a terminal and fix what it names. Claude Code must be version 2.1.295 or later |
