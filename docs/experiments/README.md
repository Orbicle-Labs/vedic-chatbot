# Experiments

One file per experiment, written by the session that ran it. A separate file for each keeps two sessions from editing the same page. Files here are shared and need no second approval, so save yours by name.

The experiments and the rule that decides each one are in `BUILD_PLAN.md` section 5.

## File names

`baseline.md` for the first numbers (task B1.6). Then `E01-vector-size.md`, `E02-sets-full-library.md`, and so on, with the ID from the build plan.

## What each file holds

```text
# E03 Study cards with mantra-level fusion

Session, date, commit:
Library and question set:
Setup compared:          the best setup so far, against the same setup with this layer on

| Measure | Before | After | Questions won | Questions lost |
|---|---|---|---|---|

Cost and time:
Decision:                Kept, or Dropped
Why:
```

## Rules

- Numbers only. No library text and no question text from the scholars' sets.
- With 360 questions, a gap under 0.03 is noise. Always give the questions won and lost.
- A result that changes a decision also adds a row to `DECISIONS.md`, in a commit of its own.
