# The 70-user load test of the server, and the hardware the prototype needs

Sessions L, D and C, 9 December 2026. The lead asked for it in the lead's tab on that day: at least 70 users at once on the hosted prototype, with the server's CPU, memory and disk watched all the time, and a report on the hardware this prototype needs. Numbers only: no question and no answer text.

- **The run:** session D's `vedic eval load`, run `load70-1`, from the Answer laptop over the internet. From 17:50:16 to 17:57:24 UTC (23:20 to 23:27 IST).
- **The question set:** session C's 48 questions, `../vedic-local/reports/c/load70/load70-set.jsonl`. 34 are from `regression360`, 5 from `sanskrit100`, 4 from the red-team pack, 5 written by session C. By route: 29 specific, 6 theme, 4 word meaning, 7 out of scope, 2 named by number.
- **The server:** Azure `Standard_D4as_v7`: 4 vCPU (AMD EPYC 9V45, 2 cores with 2 threads each), 16 GB of memory, a 128 GB disk, Ubuntu 24.04. One API process, Postgres 17.12 and Qdrant v1.20.2 in Docker, Caddy in front. No swap.
- **The code:** landing 95 (`main` f103a02). The three limits on questions are off (D-82). The daily spend cap of 150 US dollars is on, and it was not reached.
- **The watch:** session L's script on the server, every 2 seconds: `vmstat`, `pidstat`, and the memory and CPU counters of the three parts' control groups. It reads counters only.

## The result

**All 515 questions got HTTP 200 and a stream read to its end. Nothing failed.**

- No error event, no dropped stream, no 60-second stall, no 429.
- The server's call log: 6,171 model calls, none asked a second time. No rate limit, no overload and no timeout from either provider. 20 writes were cut at their output limit, which also happens at rest.
- The audit rows, all 515 found: no retry, no error, no sentence left unchecked, no summary late or failed.
- The API did not restart, and the kernel killed nothing for memory.
- Decisions: 275 answered, 152 partial, 88 declined. 74 of the declined are what the set expects to be declined: 42 out-of-scope questions and 32 small-talk lines, which code answers with a fixed line. The share of partial answers did not rise with the load (session C: 37% in the light stages against 39% in the heavy ones, for the questions whose decision moves).

## Stage by stage

"At once" means that every user of the stage sends a question in the same instant. The last stage is the steady one: 70 users, each asks 5 questions and waits 20 seconds after each answer, and the first questions are spread over 20 seconds. That made 108 questions a minute for 195 seconds.

| Stage | Questions | In flight at the top | First event, p50 / p95 | First words, p50 / p95 | End, p50 / p95 |
|---|---|---|---|---|---|
| 5 users, 2 questions each | 10 | 5 | 0.42 / 0.65 s | 9.3 / 26.8 s | 18.0 / 32.1 s |
| 10 at once | 10 | 10 | 1.07 / 1.27 s | 8.6 / 10.0 s | 16.1 / 20.3 s |
| 25 at once | 25 | 25 | 2.66 / 2.88 s | 9.8 / 13.5 s | 16.9 / 23.9 s |
| 50 at once | 50 | 50 | 4.85 / 5.11 s | 11.8 / 30.4 s | 19.1 / 35.6 s |
| 70 at once | 70 | 70 | 6.73 / 7.03 s | 14.5 / 31.3 s | 21.3 / 36.9 s |
| 70 users, steady | 350 | 45 | 0.34 / 0.60 s | 6.8 / 22.4 s | 13.7 / 27.9 s |

The slowest answer of the run took 44.2 s: a theme question in the stage of 70 at once.

What the server used in each stage:

| Stage | CPU busy, mean / top of all four | Seconds at 90% or more | Waiting to run, top | Memory in use, top | API's own memory |
|---|---|---|---|---|---|
| At rest, 30 minutes before | 1% / 17% | 0 | 7 | 2.85 GB | 1.15 GB |
| 5 users (the pilot of 20:53 IST) | 3% / 24% | 0 | | 2.70 GB | |
| 10 at once | 7% / 45% | 0 | 0 | 2.78 GB | 1.22 GB |
| 25 at once | 10% / 81% | 0 | 13 | 2.82 GB | 1.26 GB |
| 50 at once | 16% / 95% | 4 | 15 | 2.85 GB | 1.28 GB |
| 70 at once | 19% / 95% | 6 | 13 | 2.90 GB | 1.32 GB |
| 70 users, steady | 19% / 44% | 0 | 6 | 2.92 GB | 1.33 GB |

"Memory in use" is the machine's total less what the kernel calls available. "The API's own memory" is the anonymous memory of its control group.

## CPU

- **A question costs 0.41 to 0.47 CPU-seconds on the server.** Of that the API takes 0.39 to 0.45, Postgres 0.01 to 0.02, Qdrant under 0.01. Caddy is not measurable.
- **Steady traffic is light.** 108 questions a minute kept 0.72 of the four CPUs busy on average, and the busiest 2 seconds reached 44%.
- **A burst fills all four CPUs for a few seconds.** 50 questions in the same instant: 4 seconds at 94 to 95%. 70 in the same instant: 6 seconds at 95%, then under 25%.
- **The burst is the injection filter.** The API scores each question with the filter before it opens the stream, and the scores share the CPUs. The first event comes 0.096 s later for each question that arrives in the same instant, as a flat step: at 70 at once every question waited between 6.7 and 7.1 s. From the first event to the first words the median stays at 7 to 8 s in every stage.
- By the CPU alone, half of the four CPUs would carry about 290 questions a minute. That figure is computed from the cost of a question and was not run.

## Memory

- **The run added 0.2 GB.** In use: 2.72 GB before the run, 2.92 GB at the top, 2.89 GB five minutes after it.
- **By part, after the run** (control groups): the API 1.37 GB (its peak 1.37 GB), Qdrant 0.56 GB of its own and 0.40 GB of mapped files, Postgres 0.16 GB. The system and everything else take about 0.7 GB.
- The rest of the 16 GB is file cache: 12.6 GB. The data it can hold is 4.5 GB on disk (below).
- Qdrant's highest reading since its container started is 4.3 GB, with its file cache counted. It was reached before this run.

## Disk

- **In use: 17 GB of 123 GB**, the system included.

| Part | Size |
|---|---|
| Postgres volume: the database 1.06 GB (the library 1.00, the dictionary 0.05, the audit tables 0.01) and its write-ahead log 1.07 GB | 2.06 GB |
| Qdrant volume | 2.41 GB |
| Docker images and the rest of Docker | 0.67 GB |
| `vedic-local`: data 0.12, models 1.05, work 5.60 | 6.77 GB |
| The repository with its environment | 1.50 GB |
| The package cache of `uv` | 1.38 GB |
| The system (`/usr`) | 2.10 GB |
| The system journal | 0.04 GB |

- **The run added 18.3 MB: about 35 KB a question.** An audit row is 10.2 KB. The call log takes 555 bytes a call, which is 6.7 KB a question. The rest is the system journal, about 13 lines a question, and the journal has a ceiling of its own.
- So 1,000 questions a day add at most 1 GB a month, and about half of that stays for good.

## Money and the providers' limits

- **Real cost: 19.40 US dollars** for the 515 questions, from the server's call log by the run's request IDs. The estimate was 24.61 and the ceiling 34.94. That is 3.8 cents a question over this set's mix. The pilot of 10 questions cost 0.67.
- By model: Sonnet 16.65, Opus 1.66, Haiku 1.09, the embedding 0.0008.
- Calls by role: `understand` 525, `select` 378, `support_check` 4,180, `write_normal` 374, `summarize` 397, `plan_deep` 63, `write_deep` 64, `check_deep` 64, the embedding 126.

The busiest minute, 17:55 UTC, in the steady stage:

| Model | Calls | Uncached input tokens | Output tokens |
|---|---|---|---|
| Haiku | 1,230 | 2,145,613 | 49,387 |
| Sonnet | 233 | 1,472,725 | 140,932 |
| Opus | 18 | 72,655 | 16,030 |
| The embedding | 34 (at 17:51) | 1,155 | |

- Haiku's input stayed at 2.06, 2.15 and 2.09 million tokens for three minutes in a row. Our key was never refused.
- A question takes about 18,350 uncached input tokens of Haiku, 10,580 of Sonnet and 1,090 output tokens of Sonnet. Haiku's input is the limit that is reached first, because the selector reads a pool that no cache holds.
- **Anthropic's published limits, read on 9 December 2026** (`platform.claude.com/docs/en/api/rate-limits`). They hold for an organization, per model. Cache reads do not count toward the input limit; uncached input and cache writes do.

| Tier | Monthly spend cap | Requests a minute | Input tokens a minute | Output tokens a minute | Questions a minute it carries, by Haiku's input |
|---|---|---|---|---|---|
| Start | 500 US dollars | 4,000 | 2,000,000 | 400,000 | about 109 |
| Build | 1,000 US dollars | 10,000 | 5,000,000 | 1,000,000 | about 272 |
| Scale | 200,000 US dollars | 13,000 | 10,000,000 | 2,000,000 | about 545 |

- A new organization may start in an evaluation tier with lower limits, which the page does not give. The limits rise with the account's history.
- A reached rate limit gives HTTP 429 with a `retry-after` header. A reached monthly cap gives 429 with no `retry-after`: then every question fails until the month ends or the tier rises. At 4 to 5 cents a question, 500 US dollars are about 10,000 to 13,000 questions a month.
- **So the key owner's tier decides how many visitors the chatbot carries, before the hardware does.** The steady stage of this run sat at the edge of the Start tier.

## The hardware this prototype needs

**4 vCPU, 8 GB of memory, a 64 GB SSD.** This is for the prototype as it runs today, not for the full project.

- **CPU: 4 vCPU of the class measured.** 70 steady users used 19% of them. Fewer CPUs would hold the steady case, but a burst would wait longer for the filter: the wait before the first event grows with the questions that arrive together and shrinks with the CPUs.
- **Memory: 8 GB.** The chatbot used 2.9 GB at the top. The data on disk is 4.5 GB, so 8 GB still hold all of it in the file cache, which keeps search fast. 4 GB leave no room for that, and the machine has no swap.
- **Disk: 64 GB.** 17 GB are in use, and a year at 1,000 questions a day adds at most 13 GB. A reload of the library needs room for a second copy of a store for a while.

What this advice rests on, and what it does not:

- It was measured on 16 GB. No run was made on a machine with 8 GB.
- The run lasted 7 minutes. It shows the peak, not a week of running.
- The 48 questions repeat, so a repeated question reused its embedding: 126 embedding calls for 515 questions. Real visitors make one call for each searched question. The embedding's limit was therefore not loaded as a real mix would load it.
- The load came from one laptop and one network.
- Nothing above 70 at once and above 108 questions a minute was run.

## Found on the way

1. **The filter holds the first event when questions arrive together** (session D's code). 0.1 s a question: 7 s at 70 in one instant, 0.3 s in steady traffic. The batch path of the filter is built and called by nothing (`check_many`, be2bf29). Wiring it is work for after the delivery.
2. **The attribution check drops sentences in ordinary answers too** (session C's code). It dropped 246 of the 3,573 written sentences, in 138 of the 437 answers that wrote any. 10 answers ended with nothing shown, and all 10 had such drops. Part of it is the cascade found on the questions that name a mantra: while nothing is shown yet, a later sentence that points back is dropped. The audit rows count drops by check, not by cause, so how many of the 246 are the cascade is not known until the dropped sentences are read (session C's cross-check, comment 7561918987 on pull request 446). The clearest cases: three of the 10 answers lost 4, 4 and 6 sentences to this check with no gap reported (requests 60a89363, 3425d16a and 26d82268, by their first eight characters). In 7 of the 10 the writer also reported a gap. The dropped sentences are read first, and then the lead decides whether the check is mended before the delivery.

   **Read on 10 December.** No record keeps a dropped sentence, so the reading needed new asks. On the lead's yes, 27 asks ran on the server: 9 questions of the kinds that lost sentences, three draws each, with the dropped sentences printed (18:48 to 18:58 UTC on 9 December, which is 00:18 to 00:28 IST on 10 December; none failed; 0.53 US dollars real). Session C read them (`../vedic-local/reports/c/dropped/reading-run1.md`). The check dropped 56 sentences. 51 of them had passed the support check as supported and 5 as partly. By cause:

   | Cause | Drops |
   |---|---|
   | The cascade: nothing was shown yet, so the pointer was compared with nothing | 29 |
   | Something was shown, but the sentence that the pointer points at had been dropped, so the pointer was compared with another commentator's shown sentence | 16 |
   | A right pointer that the rule's wording refused | 2 |
   | Not placed with certainty between the first two rows | 9 |
   | A right drop, confirmed | 0 |

   One of the 9 may be a right drop, depending on the order of the sentences. The sentence that the pointer points at had been dropped 45 times because it names the commentator and cites nothing, and 9 times by the support check. So the fault starts one sentence earlier: the writer opens a commentator's part with a sentence that names the work and cites nothing, code drops it, and the sentences that point back at it fall after it. 3 of the 27 asks ended with nothing shown. Two of them would have shown 4 supported sentences each without these drops. The third is declined either way.

   The mend that session C proposes is in code only, with no prompt change: a sentence with no citation that names a work takes the citations of the next sentence, when that sentence cites passages of that work only. It then gets its own support check, and the pointers after it are compared with it. Two fixes to the rule's wording go with it. Nothing is built. The measure that session D proposes is a pair of runs of the 360 regression questions on the full library, the switch off and then on, the second run on the recorded calls of the first: about 22 US dollars real, 50.40 at most. Its pass marks are written before any run, among them: no wrong reference, no inexact quote, no shown sentence that failed its support check, and fewer answers that end with nothing shown. The full list is in session D's phase log of 10 December (`docs/tracks/D-quality-platform.md`). The mend and the measure wait for the lead's word.
3. **`dense_not_prepared` was logged 162 times** at info level. It is the repeated texts of this test: the second request with the same text finds the prepared vector already taken and embeds for itself. The dense arm is in the pool of every searched question.
4. **The write-ahead log of Postgres holds 1.07 GB**, its default ceiling. It does not grow further.

## Where the raw files are

Outside Git, on the Answer laptop:

- `../vedic-local/reports/d/load/load70-1/` and `load70-pilot/`: session D's report, one line a question, the request IDs.
- `../vedic-local/reports/l/load70/`: the watch files (`vedic-watch-run1` at rest, `vedic-watch-run2` the run, `vedic-watch-pilot`), the audit numbers by request ID (`run1-rows.jsonl`), the call log's counts (`run1-calls.txt`, `run1-per-minute.txt`), and the scripts that made and read them.
- `../vedic-local/reports/c/dropped/`: the 9 questions and the script of the 27 asks of 10 December, their answers with the dropped sentences (`run1/`), and session C's reading (`reading-run1.md`).
