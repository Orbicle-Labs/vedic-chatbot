# A guide for the review committee

*Written by session X (task X7.1) and finished by session D with the project lead's answers of 4 December (D-71, #169).*

This guide is for the members of the review committee. It tells you how to ask the chatbot a question, how to read its answer, how to report an answer, and how to use the review screen to approve or retire answers. It also explains the page of numbers.

## 1. What the chatbot does

- It answers questions about the Vedas **only from the commentaries in the library** of vedicscriptures.in. It adds no outside knowledge and no opinion.
- Every answer comes with its **references**. The system builds each reference from the passage it used. The writing model never writes one.
- If no passage in the library supports an answer, it says so with a fixed reply: the answer was **not found in the library**. It does not guess.
- It answers **in the language of the question**: Hindi, English, or Hindi in Roman letters. The page's own buttons can be in English or Hindi, whatever language the question is in.
- An answer the committee has approved is served again, as approved, when someone asks the same thing. It carries the mark **"Approved by the review committee"**.

## 2. How to ask

- Open the chat page, at the address the project lead gives you. Type the question in the box and press **Ask**.
- Ask one thing at a time. You can name a mantra by its reference, a commentator, or a teaching. For example: "What do the commentaries say on Rigveda 1.1.1?" or "What does Swami Dayanand say about this mantra?"
- You can ask a **follow-up**, such as "and what about the next mantra?" The chatbot reads it with the questions before it in the same conversation.
- If the question could mean more than one thing, the chatbot asks you to **choose**. Tap the choice you meant.
- For a broad question, press **Detailed answer** under the answer. The question is then answered part by part, from more commentaries. It takes longer.
- While it works, the page shows what it is doing: "Understanding the question", "Searching the library", "Writing", "Checking".
- Questions are stored to improve the service. **Do not type personal details.**

## 3. How to read an answer

- When the question names a mantra, **"The mantra"** comes first, above the answer: its reference and its text as stored in the library. The text is shown with its accents, except for the Yajurveda, whose plain text is shown.
- **Numbers in brackets**, such as [1], follow each sentence. Tap one to see the **quoted text**: the exact words of the passage that the sentence rests on. The system shows a quote only after it has matched the stored passage word for word.
- **References** are listed under the answer, numbered as in the text.
- **Related mantras** may follow. Tap one to ask about it.
- A **partial answer** covers only part of the question; the library had nothing for the rest.
- A **list answer**, such as all the mantras of one metre, shows its first group open and the others closed.

## 4. How to report an answer

Every answer has a **Report this answer** button. Use it when an answer is wrong, unclear or offensive.

1. Press **Report this answer**.
2. Choose what is wrong: **It is wrong**, **It is unclear**, **It is offensive** or **Something else**.
3. Add a few words if you wish, up to 500 characters. Say which point is wrong and why. Write no personal details.
4. Press **Send report**. The page says: "Thank you. This answer is marked for review."

The answer, as it was shown, then appears under **Reported** on the review screen, with every report sent about it.

## 5. The review screen

### Opening it

1. Open the admin page, at the address the project lead gives you. It ends in `/admin.html`.
2. Paste your **admin token** into the box and press **Open**. Each member has a token of their own. The project lead hands it to you in person, never by e-mail or chat.
3. The token stays in that browser tab only. Closing the tab, or pressing **Close the session**, forgets it. Never send your token to anyone.
4. After 10 wrong tokens from one network address within 10 minutes, that address must wait 10 minutes, even with the right token. Anyone else who reaches the internet through the same address, such as an office network, waits too.

The page has two tabs, **Review** and **Numbers**, and a switch for English or Hindi.

### The four lists

| List | What is in it |
|---|---|
| **Drafts** | Answers the team prepared ahead, for questions many people are likely to ask. They wait for your decision. |
| **Reported** | Answers that visitors or members reported. Each stays here while a report about it is open. |
| **Approved** | Answers the committee approved. These are served to visitors. |
| **Retired** | Approved answers that were taken out of service. |

Each list shows the newest first. Press **Load more** to see older items. "Asked before answers were kept" marks a reported answer from the first weeks: only its question was stored, so there is nothing to read or approve. "not served" marks an approved answer that the service cannot serve as it was approved: see the next part.

### Reading an item

Choose an item to open it. You see, from top to bottom:

- the **question**, its status, when it was asked, its language and what the chatbot decided;
- **the answer**, drawn exactly as the visitor saw it, with its numbers in brackets, the mantra line above it if there was one, and a partial answer's notice;
- **Sources**: every passage the answer cites, whole as it is stored in the library, under its reference number. Read the answer against these;
- **Reports**: what kind of problem each report names, when it was sent, and its note;
- **History**: who approved or retired it, when, and with what note or reason.

If the visitor saw a fixed reply, such as "not found", the screen shows that reply. A fixed reply or a list has no written answer, so it cannot be approved.

An approved answer that the service cannot serve as it was approved says so on the item: "Not served to visitors: *the reason*. The service answers this question as if it had no approved answer." Retire it, and write in the reason what should replace it.

### Before you approve

An approved answer is served to **everyone** who asks the same thing, so approve only what you would sign. Check each point:

1. **Each sentence matches its sources.** Tap its numbers and read the quoted text and the whole passage under **Sources**. The passage must say what the sentence says.
2. **The right commentator.** Each view is given to the commentator and work it comes from.
3. **Nothing from outside.** No point is missing from the passages, and no opinion is added.
4. **Views kept apart.** Where commentators differ, each view is given on its own, not blended.
5. **It answers the question as asked,** not a nearby one.
6. **The language fits** the question.
7. **Nothing personal** is in the question, since the question is stored with the answer.

If any point fails, do not approve. Retire the item with a reason, or leave it for another member. One member's approval is enough: the answer is served at once. If you are unsure, leave the item for another member, or bring it to the next meeting.

### Approving

1. Open the item and write a note if you wish.
2. Press **Approve**. The screen says: "Approved. It is now served to visitors."

What happens next:

- The answer is served, exactly as approved, when a visitor asks the same question. A question worded differently is served the same answer only if the system judges it to ask the same thing: first by closeness of meaning, then by a strict check. Otherwise the visitor gets a newly written answer.
- Approving a **reported** answer stores it as a new approved answer and closes its reports. It moves from **Reported** to **Approved**.
- You cannot change the wording of an answer here. To correct one, retire it and write the correction in the reason. A developer then prepares a corrected draft from it, which appears under **Drafts** for the committee to approve.
- An answer that could not be served whole, exactly as it is shown, cannot be approved. The screen then says why (see **Messages you may see**).

### Retiring

1. Open the item and write the **reason**. A reason is required.
2. Press **Retire**.

What it does:

- A **draft** is never served.
- An **approved** answer stops being served at once and moves to **Retired**.
- A **reported** answer has its reports closed. If the visitor had been served an approved answer, that approved answer is retired too.

A retired answer cannot be approved again.

### Messages you may see

| Message | What to do |
|---|---|
| "The token was not accepted." | Check the token and paste it again. |
| "Too many wrong tokens from this address." | Wait ten minutes. |
| "This action does not fit the item as it is now." | Someone else acted on it first. Go back to the list and open it again. |
| "This item no longer exists." | Go back to the list. |
| "This answer cannot be approved: it could not be served to visitors as it is shown here (*the reason*)." | Do not approve it. Retire it with a reason, or leave it. |
| "The review store cannot be reached just now." | Try again later. If it lasts, tell the project lead. |

## 6. The page of numbers

Choose a window of 7, 14, 30 or 90 days. The page shows:

- **Three figures:** the questions asked, the cost in US dollars, and the share of questions the library could not answer (**Declined**).
- **Cost per day.** One column per day. Point at a column to see its date and amount, or move to the chart with the Tab key and read the days with the left and right arrow keys. Cost is counted once the day's records are loaded. Until then a day reads 0, and the page says "No cost is recorded for these days yet."
- **Per day:** for each day, the questions, the cost, and the share the library could not answer.
- **Time per stage**, in milliseconds: the median and the slowest tenth of questions (the 90th percentile), for each step from understanding the question to checking the answer.
- **Decisions:** how often the chatbot answered, gave a partial answer, declined, served an approved answer, asked the visitor to choose, or refused.
- **Most asked questions:** only questions asked at least 3 times are shown, so no single visitor's question appears here.

## 7. Good to know

- **Approved answers keep the service useful on busy days.** When the day's spending limit is reached, the chatbot serves only approved answers. Every other question gets a short reply: right now the service can give only answers the committee has approved, so please try again later. Approving the common questions first helps most.
- **Visitors' questions are private.** Do not copy them out of the review screen.
- **The review screen shows whole passages** from the library, for review only.
- **Empty boxes.** In some mantras a few signs show as empty boxes. They are signs stored in the library that the page's fonts cannot draw. This is known and is being studied.
- The Hindi of the chat page and of the review screen is still a draft.

## 8. Whom to ask

- **About the chatbot, a token, or anything on this page:** the project lead.
- **The committee meets** when the project lead calls it.
- **A Hindi version** of this guide exists. An AI model wrote it, and no person has read its Hindi yet. Ask the project lead for it. (For the lead: it is kept outside Git, in `vedic-local/reports/x/committee-guide/COMMITTEE_GUIDE.hi.md`.)
