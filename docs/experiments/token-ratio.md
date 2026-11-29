# Characters per token in the library's text

Session C, 30 November 2026, for the deep path's reading limit (task C3.2). It also bears on the D-56 family limit.

## What was measured

Three samples of searched passages from the mini library, one per language, about 12,000 characters each. Each sample went through one Haiku call (`support_check`) as the cited text. The tokens of a call with a one-letter text were taken away, so the count is the sample's own. The cost was under one cent.

| Language | Characters | Tokens | Characters per token |
|---|---|---|---|
| Hindi (Devanagari) | 12,307 | 9,167 | 1.34 |
| Sanskrit (Devanagari) | 12,099 | 10,103 | 1.20 |
| English | 12,076 | 4,357 | 2.77 |

Haiku and Sonnet of the Claude 5 family use the same tokenizer, so the numbers hold for the writer too. They come from one sample each, so they are a working figure and not a law.

## What follows

- **Devanagari costs about twice as many tokens as English** for the same number of characters.
- **D-56's `family.max_chars: 16000` is about 12,000 to 13,000 tokens of Hindi or Sanskrit**, and about 6,000 of English. At Sonnet's input price that is about $0.04 a question at most in Hindi. The live check of C3.8 read 15 passages for $0.022 for the whole writer call.
- **The deep path's `deep.max_read_tokens: 60000`** is about 72,000 characters of Sanskrit or 80,000 of Hindi.
- **Session C's code estimates tokens** as Devanagari characters divided by 1.2 plus other characters divided by 2.7. The divisors are on the safe side, Sanskrit's and a little under English's, so an estimate is never below the real count.

To measure again: session C keeps the script outside Git, because it reads library text. It needs the library in Postgres and three Haiku calls.
