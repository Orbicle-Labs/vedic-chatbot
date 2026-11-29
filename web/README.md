# Web chat page

Session X builds this in tasks X1.1 to X1.5 of `docs/tracks/E-extras.md`, then the review screen (X2.1) and the page of numbers (X4.1). TypeScript, React and Vite.

The page holds no key and no business rule. Everything it shows comes from the API.

## Run it

Node 24 or newer. Run every command inside `web`.

```text
npm install          once, and after package.json changes (in a phase a person runs it)
npm run fake         the fake API on http://127.0.0.1:5180
npm run dev          the page on http://127.0.0.1:5173, talking to the fake API
```

The admin page, with the review screen and the page of numbers, is `http://127.0.0.1:5173/admin.html`. The fake API's admin token is `fake-admin-token`. The real tokens live only in the keys file outside the repo (#101). The admin page is its own build entry, so none of its code ships with the chat page.

To talk to session D's real API instead, start it (`uv run poe api`) and run the page with `VEDIC_WEB_API=http://127.0.0.1:8000 npm run dev`.

The fake API replays the recorded streams in `../tests/fixtures`, which session D writes with `uv run python -m vedic.api.demo`. To see one ending, put its name as a word in the question, for example `show deep`, `clarify`, `list`, `declined_related`, `passages`, `error_after_sentences`. A question with no name replays the full answer. The word `busy` gives the API's 429, and `paused` its 503.

## Check it

```text
npm test             the stream reader, the event fold and the fake API, with Node alone
npm run test:view    the React view rendered to HTML for every recorded stream (needs the packages)
npm run build        type check, then the static files in web/dist
```

`test:view` needs no test framework. Vite, which the page has anyway, loads the `.tsx` components inside a `node --test` file, through `test/view/render.ts`, so the components and `react-dom/server` share one React.

`npm test` needs no package, because Node 24 runs TypeScript files as they are. So the code in `src/stream`, `src/strings.ts` and `fake` uses only Node's and the browser's own modules, imports with the `.ts` extension, and keeps to TypeScript that only erases types: no `enum`, no `namespace`.

## Where things are

| Path | What |
|---|---|
| `src/stream/events.ts` | The nine events of `POST /v1/ask`, as `src/vedic/api/stream.py` sends them |
| `src/stream/sse.ts` | Reads a server-sent event stream. `fetch` reads it, because an `EventSource` cannot send a POST |
| `src/stream/ask.ts` | Sends one question and hands each event on. A refusal (429, 503), a lost connection or a cut stream becomes one error event |
| `src/stream/answer.ts` | Folds the events into what the page shows: progress lines, sentences with their markers, parts, references, related mantras, lists, passages, the fixed text |
| `src/strings.ts` | The one translations file: every text of the interface in English and Hindi, by key. Stage lines, error and limit messages, labels |
| `src/i18n.tsx` | The interface language for the components: a context and the `useT` hook |
| `src/components` | The question box, the answer card (`docs/ANSWER_LAYOUT.md`) and the report form |
| `src/admin` | The admin page: the review screen (X2.1) and the page of numbers (X4.1), on the API agreed with D on #101 |
| `fake` | The fake API: the recorded streams, `/v1/report`, and the review and numbers endpoints with invented items |
| `test` | `*.test.ts`, run by Node. `test/view` renders the components through Vite |
