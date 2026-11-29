# Our design and the branch `rebuild`

This page records what we do now, what the branch `rebuild` does, what the lead took from it and what the lead left. It is the reference for a later change: if the final results ask for one, this page says what the other way was and when to look again.

The lead decided on 29 November 2026. The rows are decisions D-53 to D-57 in `DECISIONS.md`.

## The decision in short

- **Our design stays.** The work goes on in our own branches.
- **`rebuild` is for reading only.** It is a second design of the whole system, written by Himanshu Sharma on 29 November (last commit fbb9649). Nothing is pulled or merged from it, and no laptop switches to it.
- **Three ideas are taken from it and built in our own code:** more answers by code (D-54), evaluation by questions that people write (D-55), and father-and-children reading (D-56).
- **The rest is left, each part with the point where we look again** (D-57).

The idea behind `rebuild`: keep the guarantees, build the smallest pipeline that can answer well, and add a layer only when a number asks for it.

## Side by side

| # | Topic | What we do now | What `rebuild` does | Decision | Look again when |
|---|---|---|---|---|---|
| 1 | Layers built before any question | Question sets, study cards, a topic list, a dictionary and search-only translations, all written by AI and never shown | None for the demo. Each has a written trigger | Ours stays | The Phase 2 numbers: each layer is kept or dropped by its own experiment |
| 2 | Unit of search | Passages of about 500 characters. A short record is one passage. Hits are grouped by mantra | One vector for each whole record, and one keyword document for each mantra | Ours stays, with father-and-children reading added (D-56) | The numbers for the family setting are in |
| 3 | What the writer reads | Up to 8 passages that the selector picked | All commentary on 4 mantras (6 for a broad question), up to 12,000 tokens | Changed by D-56: the whole record of each picked passage, within a limit | The same numbers |
| 4 | Vector store | Qdrant | pgvector inside Postgres | Ours stays | After the demo |
| 5 | How the writer cites | Claude's citation feature. Code checks every quote word for word | The writer ends each point with sentence numbers. Code builds the quote | Ours stays | The writer must move to another provider |
| 6 | Theme questions | The deep path: a planner, wide reading, a deep writer and an Opus check, up to 40 seconds | The normal pipeline with 6 mantras, headed "Selected mantras on this theme" | Ours stays | `themes50` shows no gain from the deep path |
| 7 | Models | Haiku, Sonnet and Opus | Haiku and Sonnet. Sonnet also checks and judges | Ours stays | An evaluation run shows another model better |
| 8 | Answers by code, with no model | The reference path today. Mantra quote and word meaning are designed and wait for session A's dictionary | Also lists by deity, seer and metre, where a word occurs, related mantras with a decline, and a point that names a mantra it does not cite is dropped | **Taken** (D-54) | |
| 9 | Evaluation | 360 questions written by AI from the passages. The scholars' sets when they arrive | Questions written by people, a held-out part, a test of the support check, every gate on the full library, people read 40 answers at the gate | **Taken** (D-55) | |
| 10 | When a sentence is shown | When its checks pass. If the support check takes over 4 seconds, it is shown unchecked | Only after its support check | Ours stays | Timing numbers exist |
| 11 | Page and server | A React page by session X. The API keeps the last three turns of a session | A plain HTML page served by the API. The page keeps the history | Ours stays | |
| 12 | Loading the export | A work copied into several folders is read once. Unclear rows are held back | The same | No difference | |
| 13 | Way of working | Two laptops, four sessions, files owned by path, hooks, the bus | One branch, one developer | Ours stays | |

## Father and children (D-56)

The lead agreed this with Himanshu. It joins the two designs: we search small pieces, and the writer reads the commentator's whole thought.

- **Father:** a record, which is one work's commentary on one mantra. **Children:** the passages cut from it. A short record has one child.
- Every passage knows its record, its mantra and its place in the record.
- Search and the selector work on passages, as before.
- After the selector has picked, code adds the other passages of the same record, in order, before the writer reads. A limit on the writer's reading keeps time and cost down.
- A setting widens the family from the record to every commentator on the mantra. Both are measured before one is kept.
- Every shown sentence still passes the exact-quote check and the support check, whichever passage it came from.
- No vectors existed when this was decided, so nothing has to be embedded again.

## Numbers behind the comparison

From our own work:

- C2, bge-m3: the right mantra was in the top 10 for 0.74 of the questions on the test corpus, and for 0.50 to 0.52 on the full library.
- C2: the question sets as a search arm, 0.47 to 0.61 on a small corpus.
- Citations (C1.2): 116 citations on 40 real passages, and all 116 quotes equal the stored text.
- The first real question on the full library, 29 November. The first run was cut off at the writer's limit of 700 tokens: 5 of 9 sentences shown, marked partial. After the limit was raised to 1,200: 8 sentences written and all 8 shown, each exact and supported. The first sentence came after 8.8 seconds, above the target of 6.
- Search with the keyword and exact arms only, on the mini library, 29 November: 0.497. This is a floor: no vectors, no question forms and no question sets yet.

From `rebuild`'s own profile of the export:

- A record has a median of 529 characters. 1 in 100 is over 2,888.
- All searched commentary on one mantra: a median of 4,275 characters, 1 in 100 over 14,093, the largest 51,118.
- A keyword test on the 360 questions: one document per record 0.32, one per mantra 0.38. On Sanskrit quotes: 0.76 and 0.96.

Cost, as each plan estimates it. One figure has a first measurement: the first run of our first real question cost about $0.016 in all, as our plan had estimated.

| | Ours | `rebuild` |
|---|---|---|
| Build, Anthropic | $500 to $620 | $130 to $170 |
| Build, Google | $50 to $80 | $5 to $12 |
| One normal question | About $0.016 | About $0.07 |
| One theme question | $0.10 to $0.18 | About $0.13 |

The two build totals are not like for like. About $260 to $330 of ours pays for the layers that `rebuild` does not build: the question sets, the cards and topics, and the theme drafts. The rest of ours, questions, judging and experiments, is $235 to $295 against its $130 to $170. The rerun of our first real question, which showed 8 of 8 sentences, cost $0.0137 in all.

## How far each was on 29 November

- **Ours:** the full library is loaded on both laptops, the mini library is the same on both, a real question is answered end to end, and 1,014 unit tests pass.
- **`rebuild`:** about 6,000 lines and 112 tests, written in a day. Its plan says none of it has run on the export or called a model.
