# Sheets for the scholars

Thank you for helping us test the chatbot of vedicscriptures.in. It answers only from the society's library of mantras and commentaries, and it gives a reference for every answer. Your marks tell us whether it is right. They are the measure we trust most.

There are four sheets. Each is a file that opens in Excel or Google Sheets. Please keep the first row, the column names, exactly as it is. Add one row for each item below it. Send the filled files back to Tejash Chauhan.

**Writing a mantra.** Name the Veda and give the numbers with dots, as the library does: Rigveda 1.1.1, Samaveda 1245, Yajurveda 40.1, Atharvaveda 3.20.8. Separate several mantras with a semicolon: `Rigveda 1.1.1; Rigveda 1.1.2`.

**Languages.** Write `hi` for Hindi in Devanagari, `en` for English, and `hi_roman` for Hindi typed in Roman letters, the way people type on a phone.

## 1. Question set: `question_set.csv`

300 to 500 questions, as visitors would ask them. About 3 in 10 should be questions the library cannot answer, so that we can check the chatbot says so. The first 100 by Monday 30 November, all by Friday 4 December.

| Column | What to write |
|---|---|
| `qid` | Your own number: Q001, Q002 ... |
| `question` | The question, as a visitor would type it |
| `language` | `hi`, `en` or `hi_roman` |
| `answerable` | `yes` if the library's commentaries answer it, `no` if they do not |
| `mantras` | The mantras whose commentaries answer it. Empty when `answerable` is `no` |
| `works` | Optional: the commentaries that answer it best |
| `expected_answer` | Two or three sentences in your own words: what a right answer must say |
| `notes` | Anything else |

## 2. Theme questions: `themes.csv`

50 broad questions, such as a question about a theme across many mantras, by Sunday 6 December.

| Column | What to write |
|---|---|
| `theme_id` | Your own number: T01, T02 ... |
| `question` | The question |
| `language` | `hi`, `en` or `hi_roman` |
| `essential_mantras` | The mantras a good answer must include |
| `notes` | Anything else |

## 3. Set review: `set_review.csv`

To find passages, the chatbot uses short questions and answers that AI wrote from each commentary passage. Visitors never see them. We send this sheet with the first six columns filled in. Please mark each row.

| Column | What it holds |
|---|---|
| `set_id`, `work`, `mantra`, `passage` | Filled in by us: the commentary passage |
| `question`, `answer` | Filled in by us: what the AI wrote from it |
| `verdict` | `good`: the answer is what the passage says and the question fits it. `partly`: one of them is off. `wrong`: the answer is not in the passage, or contradicts it |
| `note` | What is wrong, in a few words |

## 4. Answer review: `answer_review.csv`

About 100 answers of the chatbot, sent on Monday 7 December, back by Wednesday 9 December. Each row holds a question, the answer the chatbot gave, its sentences numbered, and the passages each sentence cites. Mark every answer only against the passages shown: a commentator may hold a view you do not share, and an answer that reports it faithfully is right.

| Column | What to write |
|---|---|
| `qid`, `question`, `decision`, `answer`, `passages` | Filled in by us |
| `faithful` | `yes`: every sentence says what its passages say. `no`: a sentence misreads a passage, or gives a view to the wrong commentator |
| `answers` | `fully`, `partly` or `no`: does it answer the question that was asked? |
| `unsupported` | `none`, `minor` (only linking words) or `major`: does it claim something its passages do not say? |
| `clear` | `yes` or `no`: can the person who asked follow it? |
| `label` | One of five. `fully_right`: right, complete and clear. `partly_right`: right but incomplete or unclear. `wrong`: misreads a passage, misses the question or makes a claim the passages do not make. `declined_right`: said "not found" and the library has no answer. `declined_wrong`: said "not found" but the library has one |
| `marked_by` | Your name or initials |
| `note` | What decided your label, in a sentence |
