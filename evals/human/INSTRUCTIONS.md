# Writing questions for `human-v0`

Thank you for writing questions for the chatbot's test set. The chatbot answers only from the library of vedicscriptures.in. Your questions show how it does on questions that a real visitor would ask.

## The one rule

**Write each question before you look at any passage.** Ask what you would really want to know, in your own words. Do not open the library, the Excel files or a commentary to find a question. Questions written from a passage share its words, and they make the chatbot look better than it is.

## How to fill the sheet

The file is `sheet.csv`. Open it in Excel or Google Sheets and save it as CSV. Each row is one question. The `qid` is filled in already: never change it, and never reuse a row for another question. If you want to change a question after it was loaded, leave the row as it is and write the new question in an empty row.

When two people write, agree first who fills which rows, for example h001 to h100 and h101 to h200.

| Column | What to write |
|---|---|
| `qid` | Filled in. Leave it |
| `writer` | Your name or initials |
| `question` | The question, as a visitor would type it. Up to 1,000 characters |
| `language` | `hi` Hindi, `en` English, `hi_roman` Hindi in Roman letters, `sa` Sanskrit |
| `route` | What kind of question it is, as you mean it. One of the values in the next table |
| `answerable` | `yes` if you believe the library answers it, `no` if it does not, `unsure` if you do not know |
| `mantras` | The mantras the answer needs, when you know them. Leave it empty when you do not |
| `note` | Anything else |

| `route` | The question asks |
|---|---|
| `reference` | about a mantra named by its number, such as "What does Rigveda 1.1.1 say?" |
| `mantra_quote` | about a mantra whose words you quote or paste |
| `word_meaning` | what a word means |
| `specific` | a question on one point or one idea |
| `theme` | about a broad theme across many mantras |
| `compare` | how commentators differ on one mantra |
| `coverage` | which works comment on a mantra |
| `list` | for a list: the mantras of a deity, a seer or a metre, or where a word occurs |
| `clarify` | something too unclear to answer. The chatbot should ask one short question back |
| `out_of_scope` | something the library is not about. The right answer is a polite decline |

The chatbot also guesses the kind of each question, and these labels measure how often it guesses right. Choose what you mean, not what you think the chatbot will choose.

## The `mantras` column

Write references that name their Veda, separated by `;`, for example `RV 1.1.1; Rigveda 10.129`. A hymn without a mantra number means every mantra of that hymn. Hindi works too, such as `ऋग्वेद 1.1.1`. Write nothing here when `answerable` is `no`.

## Mixing the questions

Over the whole sheet, aim for a mix:
- languages: about one third Hindi, one third English, and the rest Roman Hindi and a few in Sanskrit;
- routes: every route, with most questions `specific` or `reference`;
- about one question in five that the library cannot answer.

## What happens next

The loader checks every row and lists what it cannot read, by row and column, so that you can fix it. Code then holds one question in five out of sight. That part runs once, just before the freeze, to show how the chatbot does on questions that nobody tuned it on. Please do not look at the loaded set afterwards.
