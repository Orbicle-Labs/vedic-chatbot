# Answer layout

Task C0.3. One page on how each kind of reply looks on the chat page, and which part of the `Answer` contract and the stream (ARCHITECTURE 6.4 and 6.5) carries it. Session C owns what an answer holds. Session X owns how the page draws it. Examples are invented: `<...>` marks where library text goes, and none is written here.

## Rules every reply keeps

- **References are built by code** from `mantra_id` and `work_id` (ARCHITECTURE 8.5). A model never writes one.
- **A quote is shown only after code has found it word for word** in the stored passage. It is shown in the source language, and the explanation follows in the user's language.
- **Study cards, sets, topic tags and translations never appear.** Only commentary passages and mantra text are shown or cited.
- **The reply is in the user's language and script.** Roman Hindi gets Roman Hindi, with quotes in Devanagari (BUILD_PLAN 9).
- **Every answer has a report button**, which carries the `request_id`.
- **Fixed replies** (not found, out of scope, blocked, error) are fixed texts per language, chosen by code. The page shows them as given.

## 1. A normal answer (`decision: answered` or `partial`)

```text
┌──────────────────────────────────────────────────────────────┐
│ Rigveda 1.1.1                                   ← reference  │
│ <mantra text in Devanagari>                                  │
├──────────────────────────────────────────────────────────────┤
│ <Commentator A> explains that <point in the user's           │
│ language> [1]. "<quote in the source language>" [1]          │
│ <Commentator B> reads it differently: <point> [2]            │
│                                                              │
│ (partial only) Part of your question is not answered by the  │
│ commentaries in the library.                                 │
├──────────────────────────────────────────────────────────────┤
│ References                                                   │
│ [1] Rigveda 1.1.1 · <work title>, <author>                   │
│ [2] Rigveda 1.1.1 · <work title>, <author>                   │
├──────────────────────────────────────────────────────────────┤
│ Related mantras: Rigveda 1.1.2 · Yajurveda 40.1      [Report]│
└──────────────────────────────────────────────────────────────┘
```

| Part | Comes from | Event |
|---|---|---|
| Mantra line at the top | The mantra of the first reference, with its text from the `mantras` table | `references` |
| Body | `Answer.sentences`, in order. Each one is released when its checks pass | `sentence`, one per sentence |
| Marker `[n]` after a sentence | One per reference that the sentence's citations point to | `sentence` and `references` |
| The quote | The `cited_text` of a citation, after the exact-quote check | `sentence` |
| References list | `Answer.references`, numbered in the order of first use | `references` |
| Partial line | A fixed text, shown when `decision` is `partial` | `done` |
| Related mantras | `Answer.related_mantra_ids`, as references built by code | `references` |

Where the commentators differ, each is shown on its own lines and named, never blended into one (C2.2).

## 2. A deep answer (route `theme`)

- **While it works** (up to 40 seconds), the page shows progress lines from `stage` events. The message keys are listed in C3.5, for example "Searching 20,380 mantras", "Reading 42 commentaries", "Writing", "Checking".
- **The answer is shown whole**, after the second-model check (C3.4). It is not streamed sentence by sentence.
- **Layout:**
  - a short opening of one to three sentences;
  - one section per sub-question, each with a heading in the user's language and its sentences, with commentators named and markers as in a normal answer;
  - the references;
  - then **"All related mantras"**: the full list from `related_mantra_ids`, each as a reference built by code (C3.6).

## 3. An approved answer (`decision: approved`)

- The same layout as a normal or deep answer, with a mark at the top: **"Approved by the review committee"**.
- `approved_answer_id` names the stored answer.
- The text and references are the stored, approved ones. They are not written again.

## 4. Not found (`decision: declined`)

- **One fixed, polite sentence** in the user's language, for example: "The commentaries in the library do not answer this question."
- No near misses, no guesses and no references (ARCHITECTURE 15.4).
- Code decides it by the table in ARCHITECTURE 8.4. A model never decides it alone.

## 5. The other replies

| Reply | Decision | What the page shows |
|---|---|---|
| Clarify | `clarify` | `Answer.clarify`: one short question, and two to four choices as buttons. A choice is sent back as the next question |
| Out of scope | `declined`, route `out_of_scope` | A fixed text: the chatbot answers only from the Vedic library |
| Blocked | `blocked` | A fixed safe text. Nothing about why |
| Error | `error` event | A fixed safe text with a retry button. The `request_id` for the report |

## Open points for the review

1. **Linking a marker to its reference.** A sentence's citation carries a `passage_id`, and `Reference` carries `mantra_id` and `work_id`. The page cannot tell which reference a citation belongs to. Proposal: add `passage_ids: list[str]` to `Reference`, filled by code. It is a contract change, and needs the written OK of sessions D and X. Until then, the `references` event can carry the map beside the list.
2. **The text of the mantra line**, and how a `mantra_id` is shown as a reference. Asked of session A on #9, because it is a question about what the data means.
3. **The fixed texts in every language** the chatbot replies in. They are drafted in C1.3 and C2.7. The society checks the Hindi.
