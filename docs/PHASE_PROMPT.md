# The phase prompt

Paste the text below into one tab on each laptop to start a phase. It is the same for every phase. `docs/WORKFLOW.md` section 11 has the rules.

```text
PHASE: next

Run this phase on this laptop in phase mode. docs/WORKFLOW.md section 11 has the rules. You are this laptop's lead tab for the phase.

1. Read CLAUDE.md, docs/WORKFLOW.md with section 11 last, your own track file, and in docs/BUILD_PLAN.md section 4 the tasks and the gate of the phase.
2. Your tab name is your session letter. Tell me which session you are. Run "uv run poe doctor" and "uv run poe status". If a doctor line fails, or the laptop or the branch is wrong, stop and tell me.
3. "PHASE: next" means the lowest phase in which a session on this laptop still has an unticked task. If the first line names a number, use that number. Tell me the phase.
4. If nothing is unsaved, run "uv run poe sync".
5. List the sessions you can message. Send every other session in this folder: "PHASE-START <number>. You are session <its letter>. Follow docs/WORKFLOW.md section 11."
6. Work through your own tasks as section 11 says, and lead this laptop's landings.
7. When every tab has sent PHASE-DONE, do the last landing, open the phase report issue, and tell me: "PHASE <number> ENDED on this laptop."
```
