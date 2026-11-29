# Architecture

Version 1.1, 24 November 2026. Written for review by the two developers. Changes agreed at the review are recorded in `docs/DECISIONS.md`.

The design is the same as in version 1. Version 1.1 only names the sessions that build each part, for the two-laptop working model in `WORKFLOW.md`.

Version 1.2, 30 November 2026, by session C (task C3.12): sections 6, 7.4 and 8 follow the lead's decisions D-54, D-56, D-58 and D-59 and what the normal path does as built. That covers the list route by code, the writer reading each selected passage's record, the check that a sentence cites the mantra it names, related mantras with a decline, and the language and support checks as they run.

Related documents: `BUILD_PLAN.md` (which session builds what, and when), `WORKFLOW.md` (how the sessions work together), `DATA_SCOPE.md` (how much data), `EVALUATION.md` (how we measure), `DECISIONS.md` (what was decided and why).

## 1. What we are building

A chatbot for vedicscriptures.in. It answers questions from the site's own library and from nothing else. Every answer carries references. It replies in the language of the question.

An answer counts as right only when all four of these hold:

1. Every reference points to a real passage in the library.
2. Every quote is word for word.
3. The explanation says what those passages say, and nothing more.
4. An ordinary reader can follow it in their own language.

When the library cannot support an answer, the chatbot says so.

## 2. The principles behind every choice

1. **The library is the only source.** The models read the passages we hand them. They do not answer from memory.
2. **Code owns references and quotes.** A reference is rendered from a passage ID. A quote is copied from the stored passage. A model never types either.
3. **Decline before guessing.** A wrong answer costs more trust than "not found in the library".
4. **The mantra is the unit.** Commentaries hang from mantras. We find the right mantras first, then choose among their commentaries.
5. **Prepare before the question, think after it.** Strong models study the library once, offline. Hard questions get more time online.
6. **Search-only text is never shown.** Study cards, question-and-answer sets, topic tags and translations help us find passages. AI wrote them, so the user never sees them and no answer cites them.
7. **Every search layer is a switch.** A layer stays on only after it beats the baseline on our tests.
8. **We measure answers, not passages.**
9. **One gateway for every model call.** Cost, limits and versions are recorded in one place.
10. **Everything derived can be rebuilt.** Each derived item is keyed by a hash of its input, its prompt version and its model.
11. **Plain Python and few services.** Postgres, Qdrant, one API service and one web page.

## 3. The system at a glance

```mermaid
flowchart LR
  subgraph OFF["Building the library, offline"]
    X["Excel export"] --> ING["Ingest and clean"]
    ING --> PG[("Postgres")]
    PG --> KJ["Knowledge jobs: sets, cards, topics, dictionary"]
    KJ --> PG
    PG --> EMB["Embedding jobs"]
    EMB --> QD[("Qdrant")]
    PG --> KW["Keyword indexes"]
  end
  subgraph ON["Answering a question, online"]
    U["Visitor"] --> WEB["Web page"]
    WEB --> API["API service"]
    API --> PIPE["Answer pipeline"]
    PIPE --> PG
    PIPE --> QD
    PIPE --> KW
  end
  PIPE --> GW["Model gateway"]
  KJ --> GW
  EMB --> GW
  GW --> CL["Claude: Haiku, Sonnet, Opus"]
  GW --> GE["Gemini Embedding 2"]
```

| Part | What it does | Technology |
|---|---|---|
| Web page | Chat box, live progress, answer with references, report button | TypeScript, React, Vite |
| API service | Receives questions, streams answers, applies limits | Python 3.13, FastAPI |
| Answer pipeline | The stages in section 6 | Plain Python inside the API service |
| Postgres | System of record: library, knowledge, approved answers, logs | Postgres 17 |
| Qdrant | Vector search over passages, questions and cards | Qdrant, one node |
| Keyword indexes | Word search, exact mantra match | bm25s and rapidfuzz, in the service's memory |
| Model gateway | The only code that calls Claude or Gemini | `vedic.llm` |
| Batch jobs | Build everything in section 5 | `vedic` command line |
| Evaluation | Runs test sets against any pipeline setting | `vedic.evals` |

There is no GPU anywhere. Embeddings come from Gemini, and Claude Haiku does the reranking.

## 4. What is stored

### 4.1 Four schemas in Postgres

| Schema | Holds | Who writes | Chat service access |
|---|---|---|---|
| `lib` | The library as delivered, cleaned | Session A | Read only |
| `kb` | What we build on it | Session A | Read only |
| `qa` | Committee-approved answers | Review screen | Read only |
| `ops` | Audit rows, model calls, jobs, flags, spend | The service | Read and write |

The chat service connects with a database role that cannot change `lib`, `kb` or `qa`.

### 4.2 The library (`lib`)

| Table | One row is | Key columns |
|---|---|---|
| `mantras` | One mantra | `mantra_id`, Veda, reference parts, text plain and accented, pada text plain and accented, deity, seer, metre, `text_key`, `group_id` |
| `works` | One Excel file, which is one work by one author in one language | `work_id`, display title, display author, language, status, `twin_work_id`, `series_id` |
| `records` | One mantra in one work | `record_id`, `work_id`, `mantra_id`, occurrence, Excel row, cleaned text, flags |
| `sections` | One column of a record, such as word meanings or purport | `record_id`, column name, role, position in the record text |
| `passages` | One search-sized piece of a record | `passage_id`, `record_id`, `mantra_id`, `work_id`, language, sections covered, text |
| `data_issues` | One problem found in the export | type, work, Excel row, reference, status |
| `ingest_runs` | One load of an export | file hashes, counts, date |

A record is what we cite. A passage is what we search. Passages are about 500 characters, break at column and sentence boundaries, and carry no header in the searched text.

### 4.3 The knowledge base (`kb`)

| Table | What it is | Built by | Shown to users |
|---|---|---|---|
| `pada_words` | Every word of every mantra, from the pada text | Rules | Yes |
| `word_meanings` | Word, meaning, mantra and work, parsed from the word-meaning columns | Rules | Yes, it is commentary text |
| `topics` | The topic list, two or three levels, with Hindi, English and Roman labels | Opus drafts, scholars approve | Labels only |
| `mantra_topics` | Which mantra is about which topic, with strength and evidence | Study cards, subject lines, scholars | No |
| `cards` | One study card per mantra: gist in Hindi and English, teaching points, key terms | Sonnet | No |
| `qa_sets` | Question-and-answer sets: a point quoted from a passage, with a Hindi and an English question | Haiku | No |
| `translations` | Search-only Hindi and English copies of passages | Haiku | No. Built only if the test says keep |

### 4.4 Answers and operations

| Table | What it is |
|---|---|
| `qa.approved_answers` | An answer the committee approved, with its citations, version and approver |
| `ops.ask_log` | One row per question: the question, route, forms, passages found and selected, answer, checks, decision, time and cost per stage, model, prompt and index versions |
| `ops.llm_calls` | One row per model call: purpose, model, tokens, cost, time |
| `ops.feedback` | Reports from the "report this answer" button |
| `ops.jobs` | Batch jobs with status, counts and cost |
| `ops.flags` | The operating mode and other switches |
| `ops.spend_daily` | Spend per day and provider |

### 4.5 IDs

The export has no record IDs, so we make our own.

| ID | Form | Example |
|---|---|---|
| `mantra_id` | Veda and reference. A four-part Atharvaveda reference keeps a paryaya of 0 as the export writes it | `rig/1/1/1`, `sama/1245`, `yajur/40/1`, `atharva/8/10/4/15`, `atharva/1/16/0/3` |
| `work_id` | The Excel file name without extension, exactly as it is | |
| `record_id` | Work, mantra and occurrence. A row that names no single mantra has its Excel row instead, and no passages until it is resolved | `<work_id>\|rig/1/1/1\|1`, `<work_id>\|row/57\|1` |
| `passage_id` | Hash of the passage text and its record ID. The text alone would repeat: 15% of commentary cells recur elsewhere | 20 hex characters |

A fresh export is matched to the old one by work, mantra reference and occurrence.

### 4.6 Our own simple graph

The graph is ordinary tables and joins in Postgres. There is no graph database and no AI-extracted graph.

| Link | Between | Comes from | Used for |
|---|---|---|---|
| Same text | Mantra and mantra | Identical mantra text once accents are removed. 2,755 mantras share their text with another mantra, 1,986 of them with a mantra in another Veda | Showing both references, and counting either as right |
| Neighbours | Mantra and the next one in its hymn | Reference numbers | Context for the writer |
| Has commentary | Mantra and record | `Mantra Ref ID` | Mantra-first search |
| Written by | Record, work and author | File names, then the society's name list | References and filters |
| Twin work | A Sanskrit work and the same author's Hindi work | All nine Sanskrit works have one | Bringing the Sanskrit passage in with its Hindi partner |
| Series | Works that continue one another | The five Hindi Rigveda works that together cover 10,548 of 10,552 mantras | Treating them as one commentary |
| Covers | Work and mantra ranges | Which records exist | Saying "this commentator did not comment on this mantra" |
| About | Mantra and topic | Study cards, subject lines, scholars | Theme questions |
| Contains word | Mantra and word | Pada text | Word questions |
| Means | Word in a mantra and its meaning in a work | Word-meaning columns | Dictionary lookup |
| Deity, seer, metre | Mantra and value | Mantra tables | Facts and filters |

### 4.7 What each kind of text may be used for

| Text | Searched | Shown | Cited |
|---|---|---|---|
| Mantra text and pada text | Yes | Yes | Yes |
| Commentary passages | Yes | Yes | Yes |
| Word meanings parsed from commentary | Yes | Yes | Yes |
| Committee-approved answers | Yes | Yes | They carry their own citations |
| Topic labels | Yes | Yes, as headings | No |
| Study cards | Yes | No | No |
| Question-and-answer sets | Yes | No | No |
| Search-only translations | Yes | No | No |

## 5. Building the library

Every step is a command that can be run again safely. It skips items whose hash has not changed, records itself in `ops.jobs`, and runs on a small pilot before the bulk.

```mermaid
flowchart TD
  S1["1 Ingest and clean the Excel export"] --> S2["2 Records, sections, passages"]
  S2 --> S3["3 Structure: coverage, twins, series, same-text groups"]
  S2 --> S4["4 Pada word index and word-meaning dictionary"]
  S2 --> S5["5 Question-and-answer sets"]
  S2 --> S6["6 Topic list"]
  S6 --> S7["7 Study cards and topic tags"]
  S2 --> S8["8 Search-only translations, only if kept"]
  S5 --> S9["9 Embeddings"]
  S7 --> S9
  S8 --> S9
  S2 --> S9
  S9 --> S10["10 Load Qdrant, build keyword indexes, switch the alias"]
  S7 --> S11["11 Draft theme answers for the committee"]
```

| Step | Input | Output | Done by | Cost |
|---|---|---|---|---|
| 1 Ingest and clean | 155 Excel files | `mantras`, `works`, `records`, `data_issues` | Rules | None |
| 2 Records, sections, passages | Records | `sections`, `passages` | Rules | None |
| 3 Structure | Records and mantras | Coverage, twins, series, groups | Rules | None |
| 4 Words | Pada text, word-meaning columns | `pada_words`, `word_meanings` | Rules, one parser profile per work | None |
| 5 Sets | Passages | `qa_sets` | Haiku, Batch API | About $86 |
| 6 Topic list | Subject lines and a sample of mantras | `topics` | Opus drafts, scholars approve | A few dollars |
| 7 Cards and tags | All commentaries on a mantra | `cards`, `mantra_topics` | Sonnet, Batch API | About $130 to $160 |
| 8 Translations | Passages | `translations` | Haiku, Batch API | About $25 to $40, only if kept |
| 9 Embeddings | Passages, questions, cards | Vectors on disk | Gemini, batch | About $20 to $45 |
| 10 Indexes | Vectors and text | Qdrant collections, keyword index files | Code | None |
| 11 Theme drafts | Tagged mantras per topic | Draft answers for approval | Opus | About $40 to $80 |

Cost figures are estimates from the token counts in the audit, except step 5, which the C2 benchmark measured.

**How the sets are written.** Haiku first lists every distinct point a passage makes, each as an exact quote. It then writes one Hindi and one English question per point. Code keeps a set only if the quote is in the passage word for word and every name or term in the question appears in the passage or the mantra details. This is the society's basis: one set for every distinct point.

**How a card is written.** Sonnet reads the mantra and every Hindi, Sanskrit and English commentary on it. It returns a short gist in Hindi and in English, the teaching points, the key terms, and topics chosen from the approved list. Each teaching point must carry an exact quote and the passage it came from, and code checks those quotes.

**How the dictionary is built.** 67 works have a word-by-word meaning column. A parser profile per work turns patterns such as "(word) meaning" into entries. Each entry keeps its position in the passage, so it can be quoted and cited like any commentary.

## 6. Answering a question

```mermaid
flowchart TD
  Q["Question"] --> G["1 Guard"]
  G --> F{"2 Names or quotes a mantra?"}
  F -- yes --> LK["Exact lookup"]
  F -- no --> LI{"A list by a name?"}
  LI -- yes --> LS["List from the tables, by code"]
  LI -- no --> UN["3 Understand: route and rewrite"]
  UN --> AP{"4 Approved answer exists?"}
  AP -- yes --> SV["Serve the approved answer"]
  AP -- no --> RT{"5 Route"}
  RT -- unclear --> CQ["Ask one short question"]
  RT -- "word meaning" --> DI["Dictionary lookup"]
  RT -- specific --> NP["Normal path"]
  RT -- "broad theme" --> DP["Deep path"]
  RT -- "outside the library" --> NF["Fixed reply"]
  LK --> WC["Write, check, decide"]
  DI --> WC
  NP --> WC
  DP --> WC
  WC --> OUT["Answer with references, or not found"]
  SV --> OUT
  LS --> OUT
  OUT --> LG["Audit row"]
```

### 6.1 The stages every question passes

| Stage | What happens | Done by |
|---|---|---|
| 1 Guard | Length cap of 1,000 characters, rate limits, injection filter, NFC, operating mode | Code and a small local model |
| 2 Fast path | A reference such as "Rigveda 1.1.1" in any script, or pasted mantra text, goes straight to exact lookup. A question that names no mantra and asks for the mantras of a deity, a seer or a metre, or where a word occurs, goes to the list route (D-54) | Rules |
| 3 Understand | One call returns the route, the question rewritten to stand alone, a Devanagari Hindi form, an English form, Sanskrit terms in Devanagari, any mantra or commentator named, and a clarifying question if needed | Haiku |
| 4 Approved answer | The question is matched against approved answers by vector, then one strict check confirms it is the same question | Gemini and Haiku |
| 5 Route | Chooses one path from the table below | Code |

| Route | Example | Path |
|---|---|---|
| Reference | "Yajurveda 40.1" | Exact lookup, then write from that mantra's commentaries |
| Mantra quote | Pasted mantra text or a few of its words | Exact or fuzzy match on mantra and pada text |
| Word meaning | "What does this word mean in this mantra" | Dictionary |
| Specific | "Why is Agni called a priest" | Normal path |
| Theme | "What do the Vedas say about truth" | Deep path |
| Compare | "How do the commentators differ on this mantra" | All commentaries on the mantra, then write |
| Coverage | "Did this author comment on this mantra" | Answer from the coverage tables, no model |
| List | "Which mantras have Indra as their deity", "Where does this word occur" | Answer from the library's tables by code, no model: the count and the mantras, by stored name (D-54, D-58, D-59) |
| Clarify | "Tell me about Agni" | One short question with choices |
| Out of scope | Politics, medicine, law, chit-chat | Fixed reply |

### 6.2 The normal path

```mermaid
flowchart LR
  FM["Three question forms"] --> A1["Keyword arms"]
  FM --> A2["Vector arms: passages, sets, cards"]
  FM --> A3["Exact and dictionary arms"]
  A1 --> FU["Fuse at mantra level"]
  A2 --> FU
  A3 --> FU
  FU --> PL["Pool: commentaries of the top mantras, plus twins"]
  PL --> SE["Haiku keeps up to 8"]
  SE --> RD["Code adds each one's record"]
  RD --> WR["Sonnet writes with citations"]
  WR --> CK["Checks"]
  CK --> DE["Decide and render"]
```

| Stage | What happens | Done by | Time |
|---|---|---|---|
| Search | Every enabled arm runs on all three forms at the same moment | Gemini, keyword index, Postgres | 0.3 to 0.5 s |
| Fuse | Each hit is mapped to its mantra. Mantras are ranked by reciprocal rank fusion with k = 60 | Code | Under 0.1 s |
| Pool | For the top 12 mantras: the passages that were hit, then the twin work, then other commentaries, up to 80 passages | Code | Under 0.1 s |
| Select | Reads the question and the pool. Returns up to 8 passages and says whether they can answer | Haiku, low effort | About 1.5 s |
| Read | Father and children (D-56): code adds the other passages of each selected passage's record, nearest first, ring by ring across the selected passages, within 16,000 characters. A passage is never cut. `family.scope` (`record`, or `mantra` for every commentator on the mantra) and `family.max_chars` are in `config/pipeline.yaml` | Code | Milliseconds |
| Write | Writes from the passages read only, with citations | Sonnet | First sentence in 1 to 2 s |
| Check | See 8.3 | Code and Haiku | Runs beside the writing |
| Decide and render | Answer, partial answer or not found. References built from IDs | Code | Milliseconds |

Target: the first checked sentence appears within about 6 seconds.

### 6.3 The deep path

For broad theme questions. It is allowed up to 40 seconds, and the page shows what it is doing.

| Step | What happens | Done by | Limit |
|---|---|---|---|
| D0 Approved theme answer | If the committee approved an answer for this theme, serve it | Code | |
| D1 Plan | Splits the question into sub-questions and picks topics from a shortlist | Sonnet | One call, 5 sub-questions |
| D2 Collect | Runs the normal search for each sub-question and adds the mantras tagged with the chosen topics | Search | In parallel |
| D3 Choose mantras | Ranks by tag strength, number of works that agree and search rank | Code and Haiku | 20 mantras |
| D4 Read | Loads the whole commentaries of the chosen mantras | Code | 60,000 tokens |
| D5 Write | A longer answer grouped by sub-question, with commentators named | Sonnet | |
| D6 Check | Every sentence against the text it cites | Opus | |
| D7 Fill gaps | If the check finds a gap, one more search and a rewrite of that part | | Once |
| D8 Render | The answer, then the full list of related mantras with references | Code | |

This is the agentic part of the system. It is limited to one plan and one extra search. There are no open-ended loops.

A deep answer is shown after its check has finished. Before that the page shows progress lines.

### 6.4 What the user sees

- **Progress while waiting:** "Searching 20,380 mantras", "Reading 42 commentaries", "Writing", "Checking".
- **The answer:** the mantra with its reference, then what each commentator says, each with a named reference. When commentators differ, they are shown separately and not blended.
- **Quotes:** in the source language, followed by the explanation in the user's language.
- **An approved answer:** marked as approved by the committee.
- **Not found:** one fixed, polite reply in the user's language. When search found mantras near the question, up to five of them follow as related mantras, never as sources (D-54).
- **A list:** the count, then each stored name with its own count and its first mantras. A metre's family shows each stored name apart and never calls a variant the same metre (D-58). Lists by deity, seer and metre say that some Atharvaveda mantras are left out until their source is checked (D-59).
- **A report button** on every answer.

### 6.5 The stream

`POST /v1/ask` returns server-sent events. The page shows each one as it arrives.

| Event | Carries |
|---|---|
| `stage` | Stage name, start or done, a message key the page translates |
| `clarify` | A question and choices |
| `sentence` | One checked sentence with its citations |
| `list` | A list answer: the total, then each stored name with its count and first mantras |
| `references` | References built by code, and the related mantras |
| `done` | The decision, the request ID and the fixed text chosen by code |
| `error` | A safe message |

## 7. Search in detail

### 7.1 Arms

An arm is one way of searching. Each returns a ranked list of hits, and every hit names its mantra. Arms are switched on and weighted in `config/pipeline.yaml`.

| Arm | Searches | Method | Solves | Status |
|---|---|---|---|---|
| `exact_mantra` | Mantra text and pada text | Normalised match, then fuzzy match | Questions that quote the mantra | Baseline |
| `kw_passage` | Passages | BM25, routed by script | Same-language word matches | Baseline, measured in C2 |
| `dense_passage` | Passages | Gemini vectors | Meaning matches | Baseline |
| `dense_question` | The questions of the sets | Gemini vectors | Cross-language questions, Sanskrit passages | Phase 2. C2 measured 0.47 to 0.61 with bge-m3 on a small corpus |
| `dense_card`, `kw_card` | Study cards | Gemini vectors and BM25 | Finding the right mantra among 20,380 instead of the right piece among 250,000 | Phase 2, not yet measured |
| `kw_roman` | A Roman-letter copy of Devanagari text | BM25 | Sanskrit terms typed in Roman letters | Phase 2, not yet measured |
| `dictionary` | Word meanings | Exact and fuzzy word match | Word questions | Phase 2 |
| `dense_translation` | Search-only translations | Gemini vectors | Cross-language questions | Tested in Phase 2, kept only if it adds to sets and cards |

### 7.2 Question forms

Every question is searched in three forms: as typed, in Devanagari Hindi, and in English. In C2 this was the largest single gain: Hindi typed in Roman letters went from 0.01 to 0.44. Known Roman schemes for Sanskrit (IAST, ITRANS, Harvard-Kyoto) are converted by rule before the model sees them.

### 7.3 Fusion at mantra level

For each mantra, and each arm, take the best rank of any hit on that mantra across the three forms. The mantra's score is the sum over arms of `weight / (60 + best rank)`. The top 12 mantras go forward. Weights start at 1 and are tuned on the scholars' question set.

Why mantra level: in C2 the right mantra was in the top 10 for 0.74 of questions, while the right passage was in the top 50 for only 0.62. Finding the mantra and then reading its commentaries uses that gap. This is our reading of the C2 numbers and is measured in Phase 2.

### 7.4 The pool

For the top mantras the pool takes, in order:

1. Passages that were hit directly.
2. The twin work's passage on the same mantra. This is how a Sanskrit passage comes in with its Hindi partner.
3. Other commentaries on the same mantra, the user's language first.
4. Commentaries on the same-text mantra in another Veda.

The pool stops at 80 passages. After the selector, the writer reads each selected passage's whole record within a limit (6.2, D-56).

### 7.5 The selector

Haiku reads the question and the pool and returns up to 8 passage IDs, a label for each (answers, supports or related), and whether the passages can answer the question. In C2 it reached 96% of what the candidate list allowed and beat both local rerankers.

### 7.6 Embeddings

- **Model:** Gemini Embedding 2. This was the lead's decision on 24 November. It has not been measured on our data. The first baseline run in Phase 1 gives its numbers next to the bge-m3 numbers from C2.
- **Stored once at full size.** Every vector is requested at 3,072 dimensions and archived on disk. Qdrant loads a shorter prefix, 1,536 by default, so the size can change without paying again.
- **Formats:** the query and document prefixes come from Google's current documentation. The questions arm compares a question with a question, so it uses the symmetric format.
- **Bulk work** goes through Google's batch interface at half price.
- **Fallback:** bge-m3 was measured in C2 and can sit behind the same interface. Switching means embedding again, not rewriting code.

### 7.7 Keyword search

- **Tokens:** NFC, lower case for Latin, split on spaces, punctuation and danda. Joiners are removed in the search key.
- **Routing:** a Devanagari form searches Hindi and Sanskrit text. A Latin form searches English text. Mixing them lowered scores in C2.
- **Hindi stemming:** the only reason OpenSearch did better alone. A light stemmer in our own tokenizer is tested in Phase 2.
- **Roman copy:** every Devanagari passage also gets a simplified Roman form, so "devrikama" can match the Devanagari word.

## 8. Writing and checking in detail

### 8.1 What the writer receives

- A fixed system prompt, cached: the rules, the answer layout, a short glossary.
- The selected passages and their records' other passages (D-56), as documents with citations switched on, each record's passages in their order. We split each passage into sentences ourselves, using the danda, and pass each sentence as one block. A citation therefore always points to whole sentences that we defined.
- The question, the user's language and the route.

Citations and a fixed JSON output cannot be used in the same call, so the writer returns text with citations and code turns it into sentences.

### 8.2 What the writer may do

- State only what the passages say.
- Quote in the source language, then explain in the user's language.
- Name the commentator for each point.
- Say plainly when the passages do not answer part of the question.

It may not give its own opinion, add outside knowledge, or write a reference.

### 8.3 The checks

| Check | Rule | Done by | On failure |
|---|---|---|---|
| Source | Every cited passage was among the passages the writer read | Code | Sentence dropped |
| Exact quote | Every cited text is found word for word in its stored passage | Code | Sentence dropped |
| Has a source | A sentence that makes a claim carries a citation | Code | Sentence dropped |
| Names what it cites | A mantra the sentence names is the mantra of a cited passage, or is named in a cited text; a hymn counts when one of its mantras is cited (D-54) | Code | Sentence dropped |
| Language | At least half the letters outside quotes are in the reply's script, or the sentence is a word-for-word quote of its cited text | Code | Sentence dropped. Sentences are shown as they pass, so there is no rewrite (C2.6) |
| Support | The cited text supports the sentence. `partly` is dropped too | Haiku on the normal path, Opus on the deep path | Sentence dropped. On the normal path a check that takes over 4 seconds leaves the sentence shown as not checked (D-57) |

On the normal path a sentence is released to the page when its checks pass, so checking runs beside the writing. The code checks run first, and a sentence that code drops is not sent to the support check. A measuring run can switch the support check off with `normal.support_check` in `config/pipeline.yaml`. The ask log counts the dropped sentences by check.

### 8.4 The decision

| Situation | Result |
|---|---|
| The selector says the pool cannot answer | Not found, with up to five related mantras from the pool |
| No sentence survives the checks | Not found, with the selected passages' mantras as related |
| More than half the sentences were dropped | Partial answer, marked as partial |
| The writer says it cannot answer a part, and something survived | Partial answer, marked as partial |
| Otherwise | Answer |

The model does not make this decision alone. These are rules in code.

### 8.5 References

Code builds each reference from the mantra ID and the work ID: the Veda and number, and the work's display title and author from the `works` table. Display names stay as the file names give them until the society sends its name list.

## 9. The model gateway

`vedic.llm` is the only package that imports the Anthropic or Google libraries. Every call goes through it and gets:

- The model for the job, from `config/models.yaml`. Code asks for a role such as `select` or `write_normal`, never for a model.
- The prompt, from `prompts/<name>/v<N>.md`, with its version recorded.
- A time limit and retries with back-off.
- A row in `ops.llm_calls` with tokens and cost.
- A check against the daily spend cap.
- Prompt caching for the fixed part of each prompt.
- A recorded mode for tests, so unit tests never make a paid call.

| Job | Model |
|---|---|
| Understand, select, support check, approved-answer match | Claude Haiku 5.5 |
| Write, plan the deep path, write study cards | Claude Sonnet 5.5 |
| Check deep answers, draft the topic list and theme answers, judge test runs | Claude Opus 5.5 |
| Write question-and-answer sets | Claude Haiku 5.5, Batch API |
| Embeddings | Gemini Embedding 2 |
| Injection filter | Llama Prompt Guard 2 (86M), on the server's CPU |

## 10. Evaluation is part of the system

`vedic.evals` runs any test set against any pipeline setting and stores a trace for every question. A layer is switched on only with numbers in the pull request. The main number is the share of questions answered fully right, judged against the scholars' marks. See `EVALUATION.md`.

## 11. Security and enterprise controls

| Control | How |
|---|---|
| Audit trail | One `ask_log` row per question with everything needed to replay it |
| Operating modes | `normal`, `approved_only`, `passages_only`, `off`, set in `ops.flags` and read on every request |
| Limits | 1,000 characters per question, rate limits per address and session, a daily spend cap in the gateway and at the provider |
| Injection filter | On every question, and on AI-written sets and cards before they are indexed |
| Prompts | Hold no secret and no business rule that must stay private |
| Database | The chat service has a read-only role for the library |
| Logs | Addresses are hashed. Question text is kept for the question log, with a set retention |
| Report button | Marks the answer for review |
| Versions | Model, prompt, pipeline and index versions are recorded with every answer |
| Red-team pack | Attack questions in Hindi, English and Roman Hindi, run before the demo |
| Keys | Outside the repo, one per person and per environment, in a workspace with a spend limit |

## 12. Environments and deployment

| Environment | Holds | Used for |
|---|---|---|
| Laptop | Postgres and Qdrant in Docker with the mini library: the 1,012 mantras of the C2 test corpus. The two sessions on a laptop share them | Daily coding and unit tests |
| Shared server | The full library, the indexes, and from Phase 2 the running service | Full-size tests, nightly evaluation, the demo |

```mermaid
flowchart LR
  V["Visitor"] --> CD["Caddy, HTTPS"]
  CD --> WB["Web page, static files"]
  CD --> AP["API service"]
  AP --> PG[("Postgres")]
  AP --> QD[("Qdrant")]
  AP --> EX["Claude and Gemini"]
  BK["Nightly backup"] --> PG
  BK --> QD
```

- **One server in India:** 8 virtual CPUs, 32 GB of memory, 200 GB of SSD, Ubuntu, Docker Compose. No GPU.
- **The library is built once** on the server. Laptops reach it through an SSH tunnel. Each laptop also builds its own mini library from the Excel files.
- **No database port is open to the internet.**
- **Backups:** a nightly Postgres dump and Qdrant snapshot.

Index size, by our arithmetic and not yet measured: about 250,000 passage vectors, 2.5 million question vectors and 40,000 card vectors. At 1,536 dimensions that is about 17 GB on disk and about 5 GB in memory with 8-bit quantization.

## 13. When something fails

| Failure | What the service does |
|---|---|
| Gemini is unreachable | Searches with keyword and exact arms only, and records it in the audit row |
| Claude is unreachable | Replies that the service is busy. In `passages_only` mode it shows the top passages without written text |
| Qdrant is down | Keyword and exact arms only |
| Postgres is down | Service unavailable |
| The daily spend cap is reached | Switches to `approved_only` |
| The injection filter fires | Fixed refusal |
| A stage runs past its time limit | The pipeline stops and replies that it could not finish |

## 14. What we are not building

- An AI-extracted knowledge graph, or a graph database
- Open-ended agent loops
- LangChain, LlamaIndex or a similar framework
- A cache of generated answers. Only committee-approved answers are reused
- OpenSearch
- Anything in Rust
- A trained bge-m3. That comes after the prototype
- Books and OCR, until the society sends the books
- Search in the Gujarati, Marathi, Bengali, Tamil, Urdu, Hinglish and Nepali works. They are stored, not searched
- User accounts

## 15. Points to settle at the review

1. **Vector size.** 1,536 is the default. Experiment E1 compares 768, 1,536 and 3,072 on the mini library. The size can change later without paying again, because every vector is archived at full size.
2. **Reply script for Roman Hindi.** Default: reply in the script the user typed.
3. **Deep path trigger.** Default: the router decides, and the page also has a "detailed answer" button.
4. **Not found.** Default: a plain reply, with no list of near misses.
5. **Follow-up questions.** Default: the last three turns are used to make a question stand alone.
6. **Where the page lives.** Its own address, or inside the society's site.
7. **Server provider and size.**
