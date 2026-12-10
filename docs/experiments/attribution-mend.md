# The attribution mend, measured (10 December 2026)

Session D's record of the measure of session C's attribution mend (73691e4, e020c6a), made on the lead's yes of 10 December, 17:47 IST, given in Brain's tab. The lead's rule for switching it on, typed in Brain's tab at about 22:11 IST: "If the model is giving a better answer than before, then switch it on the server." The judge of "better than before" is the set of marks below, written before any run (phase log 248397f). This file holds IDs, counts and paths only. No question text and no answer text.

## What the mend does

The writer often opens a commentator's part with a sentence that names the work and cites nothing, then cites in the next sentence. Code dropped the first sentence as uncited. The "he says" sentences after it were then dropped by the attribution check, because they pointed at nothing shown.

With `attribution` "mend", on the normal path:
- an uncited sentence that names exactly one work the writer read takes the citations of the next sentence. A name is a word of its title that is capitalised, has 4 or more letters, is outside a stoplist (Veda names, kinds of work, languages, titles of respect, common words), and is shared by no other read work;
- this happens only when that next sentence cites that work alone;
- the sentence then gets every check, its own support check included;
- "the same commentary" needs the same work only.

The deep path's code is unchanged. A name written in Devanagari names nothing, because the works table is in Roman letters.

## How it was measured

A paired run of regression360 on the full library, on one code state (C's e020c6a with D's 1f9a661 and 5d1459a):
- **Arm A,** `--attribution check`, today's path, with the gateway in record mode (`--record-to`).
- **Arm B,** `--attribution mend`, on arm A's recordings. A request arm A made is replayed free. Only calls the mend changes are paid. So both arms start from the same written answers.
- Both arms ran with `--left-out dense_question`, as the server is wired, and arm A with `--at-once 4`.

| Run | What | Started (IST) |
|---|---|---|
| `attr-mend-pilot-a`, `attr-mend-pilot-b` | 8 questions, 2 per language: the pairing works (arm B paid 1 call of 74) | 18:05 |
| `attr-mend-a` | arm A, 360 questions | 22:08 |
| `attr-mend-b` | arm B, 360 questions | 22:33 |
| `attr-mend-a28`, `attr-mend-b28` | the 28 changed answers replayed from the recordings, for the judge | 22:35 |

Answers that changed between the arms are counted in two kinds:
- **by the mend;**
- **noise:** a support check with no verdict in arm A that arm B asked again, a retry or an error, and 2 theme questions (q2019, q2068) whose deep path took arm B's path even when replayed with "check".

## The marks, set before the runs, and the result

| Mark | Result | Pass |
|---|---|---|
| 0 wrong references, both arms, every language | 0 and 0 | yes |
| 0 inexact quotes, both arms, every language | 0 and 0 | yes |
| No shown sentence that failed its support check | 0 shown and not supported, both arms | yes |
| Answers with nothing shown go down | 0 in both arms: this set cannot show it (C's 27 asks: 3 to 1) | not measurable here |
| Shown sentences per answer go up | 6.364 to 6.461. By the mend alone, +15 sentences in 8 answers | yes |
| Declined and partial do not go up, in any language | declined 30 to 30; partial 120 to 115 (1 of the 5 by the mend, 4 noise) | yes |
| The judge's fully-right share on the changed answers does not fall by more than 2 points | the mend's 22 answers: 14 to 18 fully right (17 counted strictly, see below); wrong 3 to 3, the same 3 answers | yes |
| Summary shown does not go down | no run had the summary on | not measured |

### By language (90 questions each)

| | en | hi | hi_roman | sa_quote |
|---|---|---|---|---|
| Shown per answer, A to B | 6.92 to 7.18 | 6.27 to 6.27 | 7.34 to 7.41 | 4.95 to 5.02 |
| Partial, A to B | 34 to 31 | 38 to 38 | 24 to 24 | 24 to 22 |
| Declined, A to B | 13 to 13 | 6 to 6 | 5 to 5 | 6 to 6 |
| Answers changed by the mend | 10 | 0 | 4 | 8 |
| Noise | 1 | 1 | 0 | 2 |
| Judge on the mend's answers: fully right, A to B | 7 to 9 | none | 1 to 3 | 6 to 6 |
| Judge: wrong, A to B | 1 to 1 | none | 0 to 0 | 2 to 2 |

### The mend's 22 answers

- 8 gained shown sentences, 15 in all. 14 show the same count. None shows fewer.
- 1 moved from partial to answered (q2046). None moved the other way.
- In the 14 with the same count, the borrowed sentence failed its own support check ("partly"). It is still dropped, now under "support" and not under "source" or "attribution".
- Over the 22: source drops −24 (about 24 borrows in 360 answers), attribution drops −9, support drops +18.
- The judge (judge/v1, one draw) moved 4 answers from partly to fully right:
  - 3 are the mend: q2022, q2026 and q3083, each showing more sentences.
  - The 4th, q3087, shows the same sentences in both arms, so that move is the judge's own variation.

On the general mix the mend is small. C's 27 asks were chosen from the kinds that lost sentences in the 70-user test, which set commentators side by side, so the effect there is concentrated: attribution drops 51 to 15 on 25 comparable asks (run1 "check" on the server, run2 "mend" on this laptop, not paired).

## Cost, real, from the call log

| Item | US dollars |
|---|---|
| Arm A (3,214 calls, no retry; 6 support checks cancelled, 11 truncated) | 18.88 |
| Arm B (35 calls: 31 support checks, 2 deep writes, 2 deep checks) | 0.12 |
| The pilots | about 0.11 |
| The judge, both batches of 28 | 0.41 |
| Session C's trial on this laptop | 0.85 |
| Total | about 20.37 |

The lead was told about 22 dollars real and 50.40 at most. The two arms ran on the lead's clicks in tab D.

## The CI gate

D replayed the gate with "mend" from its kept recordings, in replay mode, for free:
- no recording is missing, so no `--record` is needed and the switch costs nothing;
- one kept outcome changes: g05, where one sentence is now dropped by "support" in place of "attribution", the wording fix followed by its partly verdict;
- the default commit is followed by `vedic eval gate --update`.

## Where the files are

Outside Git, on the Answer laptop:
- `../vedic-local/reports/d/runs/attr-mend-*`: the runs, with traces, answers, and marks for the two runs of 28.
- `../vedic-local/reports/d/attr-mend/`: the comparison (`pair.md`, `changed.tsv`, the request IDs of both arms) and the set of the 28 changed questions.
- `../vedic-local/work/recordings-d/attr-mend-20261210/`: the pair's recordings.
- Session C's trials: `../vedic-local/reports/c/dropped/run1/` with `reading-run1.md` (27 asks on the server, "check", 10 December, 00:18 to 00:28 IST), and `../vedic-local/reports/c/dropped/run2/` with `reading-run2.md` (the same 27 asks with "mend" on this laptop, at e020c6a, 10 December, read beside run1).
- run1 and run2 are on different machines and different draws. So they are not a paired measure; the pair above is.
