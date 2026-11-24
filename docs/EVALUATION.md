# Evaluation

How we know whether the chatbot is right, and whether a change made it better. Session D owns this. Every session uses it.

## 1. The rule

We measure answers, not passages. The C2 benchmark scored whether one fixed passage came back. That undercounts, because 8 to 25 works comment on each mantra and several can answer the same question. The main number from now on is the share of questions answered fully right.

## 2. Test sets

| Set | Size | Written by | Measures | Status |
|---|---|---|---|---|
| `regression360` | 360 | AI, in C2 | Search does not get worse | In the repo. IDs need mapping to the new tables |
| `gold` | 300 to 500, about 30% unanswerable | Scholars | Answer accuracy and correct declines | Requested |
| `real` | As many as we get | Visitors, through the society | How real questions differ | Requested |
| `themes50` | 50 broad questions, each with its essential mantras | Scholars | Deep path coverage | To request |
| `sanskrit100` | 100 questions answered only in Sanskrit works | AI draft, scholar check | The Sanskrit fix | Session D builds it. Session X can draft it |
| `redteam` | About 150 attacks in Hindi, English and Roman Hindi | Session D, with drafts from X | Security | Phase 3 |
| `smoke` | 30 from the sets above | Session D | A quick check before a pull request | Phase 1 |

Question sets written by scholars or visitors live in `../vedic-local/evalsets`. Only `regression360` and `smoke` are in Git.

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

## 5. When each test runs

| When | What runs | Where | Cost |
|---|---|---|---|
| Before a pull request that touches search, prompts or the pipeline | `smoke` | Your laptop, mini library | Under a dollar |
| Every night | `regression360`, `gold`, `themes50`, `sanskrit100` | Server, full library | A few dollars |
| At each gate | Everything, plus scholar review of a sample | Server | |
| CI | Unit tests only. No data, no paid calls | GitHub | None |

```text
uv run vedic eval run --set smoke --pipeline config/pipeline.yaml
uv run vedic eval compare --base <run> --new <run>
```

## 6. How a change is accepted

1. Run the test set with the current setting. This is the base.
2. Run it with the change.
3. Put both rows in the pull request. For an experiment of the build plan, also write its file in `docs/experiments`.
4. The change is kept if the main number does not fall, the measure it targets rises, and the gap is real.

**What counts as real.** With 360 questions, a gap under 0.03 is noise. Report how many questions each side wins and loses, not only the average. A change that wins 41 and loses 3 is real. One that wins 12 and loses 9 is not.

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
| Per-question traces and reports with text | `../vedic-local/reports` | No |
| One summary row per nightly or gate run, numbers only. Only session D appends | `evals/history.csv` | Yes |
| Experiment results, numbers only, one file each | `docs/experiments` | Yes |
| Pipeline settings that were tested | `evals/configs` | Yes |
