# Time to the first sentence on the normal path

Session C, 30 November 2026, task C4.1. The target is 6 seconds at the median (`BUILD_PLAN.md` section 1).

> **Measured without the dense arm.** The pipeline measured here searched with keywords only. Session C's `build_services` never asked for the dense arm until c31f036 (#144), and session D's run cited below had the same fault. Search itself took 0.07 s, and a dense search adds one Gemini embedding per question form, so the search stage will be slower. The pool, and with it the selector's input, will also differ. The ten questions are measured again on mini after D's reruns with the dense arm, and the numbers are added here.

## What was measured

Ten single questions on the full library, live, with the deep path off so every question took the normal path. There were four in English, three in Hindi in Devanagari, one in Roman Hindi and two more in English. The times are from the question to each stage's end, taken from the pipeline's events; the writer's first sentence was timed before its support check. All the calls together cost under 30 cents.

| Stage | What runs | Median | Lowest | Highest |
|---|---|---|---|---|
| Understand | Haiku, the route and the question's forms | 1.73 s | 1.43 s | 1.97 s |
| Search | session B's keyword and exact arms | 0.07 s | 0.05 s | 0.11 s |
| Select | Haiku, reads the pool of up to 80 passages | 1.76 s | 1.33 s | 3.31 s |
| Write, to the first sentence | Sonnet, no thinking | 1.81 s | 1.63 s | 2.13 s |
| Support check, until it is shown | Haiku, per sentence | 1.49 s | 1.17 s | 3.15 s |
| **First sentence shown** | | **6.96 s** | 6.35 s | 8.64 s |

Session D's `regression360` run on mini (20261129-190838-regression360) agrees: 42 specific questions, first sentence at a median of 7.97 s, and 9.49 s at the 90th percentile. Its select stage reached 3.4 s.

## What each stage leaves

- **Understand: nothing worth taking.**
  - The step does not think: 0 thinking tokens on all ten questions, and turning thinking off gave the same time (1.64 s against 1.65 s, same routes).
  - Its time goes on about 145 tokens of output, mostly the question in three forms. A prompt v3 that leaves out a form repeating the question saved 23 tokens and 0.15 s at the median. But on one Devanagari question it also left out the English form that search needs. Rejected: a lost form costs answers, and 0.15 s is small.
- **Search: nothing to take** (0.07 s).
- **Select: the one stage with room, and it is session B's.**
  - Its input is the pool of up to 80 passages, so its time follows the pool's size.
  - Its long tail (3.3 to 3.4 s) is partly thinking. B agreed on #81 to turn thinking off for `select`, which is set in D's `config/models.yaml`, and that cuts the tail.
  - A smaller pool (40 passages) would cut the median too. Whether it loses picks is for B to measure: C2 found the selector reached 96% of what the pool allowed.
- **Write: nothing worth taking.** The first sentence comes about 1.8 s after writing starts, whether the writer reads 5 passages or 38. So reading less (D-56) would not make it come sooner.
- **Support check: kept, because it is a guarantee.** A sentence is shown only once its check passes, or after 4 seconds (D-57). The gap is longest when the first written sentence is dropped and the next one is shown instead. Shortening it would trade a check for speed.

## What follows

- **No change in session C's steps is supported by these numbers.** Every stage C owns is either at its floor or a guarantee.
- **The changes that are supported, both session B's:**
  1. `select` without thinking (#81): it cuts the long tail.
  2. A measure of `pool.max_passages` at 40 against 80, for selector time and picks.
- **With four model calls in a row, about 7 seconds is the floor of this design today.** Meeting 6 s at the median needs a faster selector, or a lead's decision to accept about 7 s while the page shows its progress lines (C3.5).

To measure again: session C keeps the script outside Git. It needs the full library, the keyword index and ten single questions.
