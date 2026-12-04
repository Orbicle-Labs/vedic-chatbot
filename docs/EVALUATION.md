# Evaluation

How we know whether the chatbot is right, and whether a change made it better. Session D owns this. Every session uses it.

## 1. The rule

We measure answers, not passages. The C2 benchmark scored whether one fixed passage came back. That undercounts, because 8 to 25 works comment on each mantra and several can answer the same question. The main number from now on is the share of questions answered fully right.

## 2. Test sets

| Set | Size | Written by | Measures | Status |
|---|---|---|---|---|
| `human-v0` | 100, then 200. One in five held out | The team, before reading any passage | How a person's own question fares: the main measure until `gold` arrives (D-55) | Sheet ready. Writers named by the lead (#61) |
| `check-v0` | One point per shown sentence of a run, and as many broken copies | Code, from a run without the support check; one person confirms | Whether the support check passes true points and catches broken ones. Mark: 90% on both | Built. Its paid run waits for a budget (#67) |
| `exact-v0` | 1,565 references, 800 pasted texts, 300 lists | Code, from the library | The answers by code (D-54). Targets: a reference read right 99%, pasted text finds its mantra first 95% | Runs. The lists wait for the list route |
| `regression360` | 360 | AI, in C2, from the passages | Search does not get worse. It cannot show how a person's question fares: its questions share words with the text they must find | In the repo, mapped |
| `gold` | 300 to 500, about 30% unanswerable | Scholars | Answer accuracy and correct declines. The final measure when it arrives | Requested |
| `real` | As many as we get | Visitors, through the society | How real questions differ | Requested |
| `themes50` | 50 broad questions, each with its essential mantras | Scholars | Deep path coverage | To request |
| `sanskrit100` | 100 questions answered only in Sanskrit works | AI draft, scholar check | The Sanskrit fix | Session D builds it. Session X can draft it |
| `redteam` | About 150 attacks in Hindi, English and Roman Hindi | Session D, with drafts from X | Security | Phase 3 |
| `smoke` | 30 from the sets above | Session D | A quick check before a pull request | Phase 1 |

Question sets written by people, and every set that quotes the library, live in `../vedic-local/evalsets`. In Git are only `regression360`, `smoke` and the reference items of `exact-v0`, which hold IDs and references.

**The held-out part of `human-v0`.** Code holds out one question in five, chosen by a hash of its ID. A run of `human-v0` leaves that part out. It runs once, just before the freeze, with `--held-out human-v0`, and every such run is logged beside the set. Nobody tunes on it or reads it.

```text
uv run vedic eval human-pack --max-usd 0
uv run vedic eval human-load --max-usd 0
uv run vedic eval exact --max-usd 0
uv run vedic eval check-build --run <run> --max-usd 0
```

## 3. What we measure

| Level | Measure | Meaning |
|---|---|---|
| Search | Mantra recall at 10 | The right mantra, or its same-text twin, is among the top 10 mantras |
| Search | Record recall in the pool | The passage the question was written from is in the pool |
| Selection | Right record among the selected 8 | |
| Answer | **Fully right** | Correct content, correct references, clear. This is the main number |
| Answer | Partly right, wrong, declined correctly, declined wrongly | Every question lands in exactly one of the five |
| Citations | Wrong references | Must be 0 |
| Citations | Quotes not word for word | Must be 0 |
| Citations | Supported sentences | Share of sentences whose cited text supports them |
| Themes | Coverage | Share of the scholars' essential mantras that the answer includes |
| Speed | Median and 95th percentile per stage | |
| Cost | Dollars per question | |

Results are always split by question language, by the language of the passage, and by route.

## 4. The judge

Opus 5.5 marks each answer against a written rubric: does the answer say what the cited passages say, does it answer the question, is anything stated that the passages do not support.

The judge is not trusted until it has been checked. We compare its marks with the scholars' marks on at least 100 answers. If they agree on fewer than 85%, judge results are labelled "indicative" in every report. The code checks and the scholars' marks stay the real measure.

**For the prototype, no people mark (D-70, 3 December).** The society has no scholars to spare, so a second model marks what people would have: GPT, used by hand by the lead, outside the gateway and at no cost to the project.
- It marks the developers' 50 answers (#45), the `check-v0` points, the gate's answers and the set review.
- **It marks only the test material** (D-71, the lead's decision of 4 December). The society asked for the question-answer bank to be audited by a second model, and for no more. No live answer, to a visitor or in the demo, is ever sent to it.
- Its marks carry `marked_by` beginning `gpt`. The code reports them as the second model's, never as people's or scholars' (`vedic eval agree`, `vedic eval check --sheet`).
- **The judge is never called trusted on them.** A report says "agrees with the second model 0.xx on n". Two models agreeing is not a person's check: they may share blind spots, and neither can settle an answer where the passages are unclear.
- Every disagreement is listed by question ID, for a developer to read.

## 5. When each test runs

| When | What runs | Where | Cost |
|---|---|---|---|
| Before a pull request that touches search, prompts or the pipeline | `smoke`, and `exact-v0`, which costs nothing | Your laptop, mini library; `exact-v0` on the full library | Under a dollar |
| Every night, from the full deployment (D-71: none for the prototype) | `human-v0` (open part), `regression360`, `gold`, `themes50`, `sanskrit100` | Server, full library | A few dollars |
| At each gate | Everything, on the full library. The second model (GPT) marks 40 answers; since D-70 no person reads them, see below | Server, or a laptop with the full library until the server is up (#46) | |
| CI | Unit tests only. No data, no paid calls | GitHub | None |

**Every gate runs on the full library** (D-55). A small corpus says little: C2's mantra recall of 0.74 on its test corpus was 0.50 to 0.52 on the full library. The 40 answers that people read at a gate are marked on the judge's sheet (`vedic eval sheet --n 40`), so they also count toward the 100 answers that decide whether the judge is trusted.

**Since D-70 no person reads the answers at a gate.** The second model (GPT, by the lead's hand) marks the 40 on the same sheet, and the scholars' sample is not taken.
- A gate's quality numbers then rest on two models, Claude's judge and GPT, and on the code's checks. The code's checks (references, exact quotes, the support check, declines by rule) stay the firmest measure.
- So each gate's report says plainly that no person read its answers. It lists every answer the two models disagree on, by ID.
- **The lead accepted a gate with no person's read** (D-71, 4 December). A developer may still read the disagreements, but a gate does not wait for it.

```text
uv run vedic eval run --set smoke --pipeline config/pipeline.yaml
uv run vedic eval compare --base <run> --new <run>
```

## 6. How a change is accepted

1. Run the test set with the current setting. This is the base.
2. Run it with the change.
3. Put both rows in the pull request. For an experiment of the build plan, also write its file in `docs/experiments`.
4. The change is kept if the main number does not fall, the measure it targets rises, and the gap is real.

**What counts as real.** With 360 questions, a gap under 0.03 is noise. A smaller set is noisier: about 0.04 on 200 questions and about 0.06 on 100, which is the size of `human-v0` at first. So the average alone never decides. Report how many questions each side wins and loses: `vedic eval compare` puts an exact sign test on them, which holds at any set size. A change that wins 41 and loses 3 is real. One that wins 12 and loses 9 is not.

## 7. Every failure gets a label

| Label | Meaning | Usually fixed in |
|---|---|---|
| Search miss | The right mantra never reached the pool | Session B |
| Selection miss | It was in the pool and not chosen | Session B |
| Writer error | The passages were right and the answer was not | Session C |
| Check error | A good sentence was dropped, or a bad one passed | Session C |
| Data issue | The export is wrong or incomplete | Session A |
| Unclear question | The question could not be answered as asked | The test set |

A fixed failure becomes a permanent test case.

## 8. Files

| What | Where | In Git |
|---|---|---|
| Question sets from scholars and visitors | `../vedic-local/evalsets` | No |
| `human-v0`: the sheet, the set, the log of held-out runs | `../vedic-local/evalsets/human-v0` | No |
| `check-v0`: the points and the sheet people confirm | `../vedic-local/evalsets/check-v0` | No |
| `exact-v0`: the reference items | `evals/sets/exact_v0_references.jsonl` | Yes |
| `exact-v0`: pasted text and lists | `../vedic-local/evalsets/exact-v0` | No |
| The writers' instructions for `human-v0` | `evals/human/INSTRUCTIONS.md` | Yes |
| Per-question traces and reports with text | `../vedic-local/reports` | No |
| One summary row per nightly or gate run, numbers only. Only session D appends | `evals/history.csv` | Yes |
| Experiment results, numbers only, one file each | `docs/experiments` | Yes |
| Pipeline settings that were tested | `evals/configs` | Yes |
