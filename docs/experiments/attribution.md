# Why the support check passed answers the judge marks wrong

Session C, 30 November 2026, task C4.2. It was written before any change, as the lead's tab asked. IDs and counts only: the answers quote the library, so they stay in `../vedic-local`.

## The run

Session D's `regression360` run on mini, 20261129-190838-regression360: 80 questions, of which the Opus judge marked 67.

| Label | Answers |
|---|---|
| fully right | 36 |
| partly right | 11 |
| wrong | 20 |
| declined wrongly | 13 |

All 20 wrong answers have `faithful: no`, and 7 have `unsupported: major`. Every one of their shown sentences had passed session C's support check. The judge's marks are indicative until the developers' marks on #45 are counted.

## The cause: a sentence that points back to the wrong commentator

The judge's reason names the same fault in **19 of the 20**:

> q1002, q1003, q1015, q1016, q1017, q1018, q1022, q1025, q1031, q1033, q1043, q1047, q1049, q1052, q1055, q1059, q1072, q1077, q1079

- A sentence reports its own cited passage correctly. But it opens with a word that points back instead of naming its source:
  - Hindi: "वे", "उनके अनुसार", "वहाँ", "यह भाष्य", "उसी प्रसंग में";
  - English: "he", "there", "this commentary", "in the same context".
- Read in order, the sentence then gives its view to the commentator, or the mantra, named in the sentence before. Its citation points at another work, or at another mantra of the same work.

The twentieth, **q1007**, is a different fault: a sentence says one passage says "the same" as another, which it does not.

**Why the support check passes them:** it judges one sentence alone against its own cited text and title. "He also says X" with a cited text that says X is supported. The fault lies only in the order of the sentences, which the check does not see.

## How common the pointing words are

| | Shown sentences | Open with a pointing word | And cite another work or mantra than the sentence before |
|---|---|---|---|
| Whole run | 402 | 125 | 41 |
| Wrong answers | 119 | 50 | 25, in 19 of the 20 answers |
| Partly right | 59 | 22 | 9, in 6 of 11 |
| Fully right | 224 | 53 | 7, in 5 of 36 |

Most pointing words are harmless: they continue the same commentator. The fault comes only with a change of source.

## Would a check by code have caught them?

The rule tried: **drop a sentence that opens with a pointing word when it cites a (work, mantra) that the sentence before did not.** A pointing word must end there, so the "वे" at the start of "वेद" does not count.

- **Wrong answers:** it catches all 19 that have this fault (25 sentences). After the drop, each answer keeps its other sentences, which the judge found correct.
- **Fully right answers:** it would also drop 7 sentences in 5 of 36. Some of these may be the same fault that the judge let pass, and that has not been checked. At worst 5 good answers lose a sentence each, and none becomes wrong.
- **Caveat:** the list of pointing words was completed while reading these misses, so the rule fits this run. It needs a fresh run to confirm.

A rule that a sentence must name its own commentator would need the commentators' names in the reply's script. The works table holds the names of the files, in Roman letters, so the rule cannot be checked well by code today.

## A second fault found on the way

**Nine shown "sentences" are only an abbreviation**: "पं." (Pandit) or "डॉ." (Doctor), in q1015, q1019 (2), q1027 (2), q1048 (3) and q1051. The sentence cutter takes the full stop of an abbreviation for the end of a sentence. The abbreviation is shown alone, and the next sentence loses it from its name.

## The changes this supports, in order

1. **The writers name a source in every sentence that changes source** (`write_normal` and `write_deep`, new versions). They begin the sentence with the commentator's or work's name, as the title gives it. A pointing word may only continue the same source.
2. **A code check as the safety net**: the rule above, as `attribution` in the ask log's drops. A model's promise is not a guarantee, so the check stays even when the prompt holds.
3. **The sentence cutter keeps abbreviations together**: a full stop after a Devanagari letter, or after a known short title such as Dr or Pt, does not end a sentence.

Each is measured before and after. The 20 wrong and 20 fully right answers are asked again, and D's judge marks them.

## Decided: the code check is the default (D-65)

**On 30 November the lead chose the code check, `attribution` `check`, as the service's default** ("use the rule", on #116). It is recorded as D-65 in `docs/DECISIONS.md`.

**What supported it:** D's judged runs of the 80 Hindi questions with the dense arm. With the check off, 0.5375 of the answers were fully right and 0.15 wrong. With the check, 0.7375 were fully right and 0.075 wrong (p 0.007).

**Changed since that measure** (C4.2, measured in D's next judged run):
- The check also catches a person pointed at after an opening phrase, when nothing before the pointing word names a work (q1005's form).
- A word that points at a person or a work ("he", "this translation") needs only the same work; one that points at a place ("there", "in the same context") still needs the same work on the same mantra.

**What stays for measured runs:** `off`, and `name_and_check`, whose writer prompts name every new source.

## Decided: the mend is the default (D-84)

**On 10 December `attribution` `mend` became the service's default**, by the lead's rule of about 22:11 IST through Brain: switch it on when it gives better answers than before. It is recorded as D-84 in `docs/DECISIONS.md`. `check` stays for measured runs.

**What the mend adds to the check** (73691e4, e020c6a): on the normal path, an uncited sentence that names one work the writer read takes the next sentence's citations, when that sentence cites that work only; it then gets every check, its own support check included. "The same commentary" needs only the same work. A name is a capitalised title word of 4 or more letters, outside a stoplist, and held by no other work read in that answer. Devanagari answers are not covered.

**What supported it:** D's paired regression360 runs on the full library, 360 questions in each arm, A with `check` and B with `mend`, on one set of recordings. The hard rules held in every language group in both arms: 0 wrong references, 0 inexact quotes, 0 shown sentences that were not supported. The mend changed 22 answers (en 10, hi 0, hi_roman 4, sa_quote 8). 8 gained shown sentences, 15 more in all; 14 showed the same; none showed fewer; 1 partial answer became answered. D's judge on those 22: fully right 14 before and 17 after, counted strictly (18 by the judge's own count), wrong 3 before and 3 after. Real cost: arm A 18.88 US dollars, arm B 0.12, the judge 0.41.

**Found and not built** (C's phase log of 10 Dec, `docs/AFTER_PROTOTYPE.md`): twin works through `twin_work_id`, a title made only of stoplist words, "In his <work>, <name>", and Devanagari names.
