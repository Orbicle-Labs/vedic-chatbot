# Experiments

One file per experiment, numbers only. The experiments and what decides each one are listed in `docs/PLAN.md`.

## File names

`A-query-forms.md`, `B-selector.md`, `C-read-budget.md`, then `D-...` for any later one. A baseline gets `baseline-<date>.md`.

## What each file holds

```text
# A. Are the Hindi and English query forms still needed with Gemini vectors?

Date, commit:
Library build (fingerprint) and question set:
Compared:        <setup> against <setup>

| Measure | Before | After | Questions won | Questions lost |
|---|---|---|---|---|

Cost and time:
Decision:        Kept, or Dropped
Why:
```

## Rules

- Numbers only. No library text and no question text from the society's sets.
- With 360 questions, a gap under 0.03 is noise. Always give the questions won and lost.
- A result that changes a decision also adds or updates a row in `docs/DECISIONS.md`.
