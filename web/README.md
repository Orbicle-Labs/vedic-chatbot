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

To talk to session D's real API instead, start it (`uv run poe api`, port 8010) and run the page with `VEDIC_WEB_API=http://127.0.0.1:8010 npm run dev`.

The fake API replays the recorded streams in `../tests/fixtures`, which session D writes with `uv run python -m vedic.api.demo`. To see one ending, put its name as a word in the question, for example `show deep`, `clarify`, `list`, `declined_related`, `passages`, `error_after_sentences`. A question with no name replays the full answer. `summary` and `deep_summary` replay the full answer and the deep answer with a hand-made summary on top (X8.2, `fake/summary.ts`), until the server's summary is recorded. Their first stage event carries `summary_planned`, as the server's does when its summary switch is on, so the statements wait in the closed fold and the summary is typed first. `summary_late` is planned but no summary comes, and `summary_unplanned` sends a summary without the field. The word `busy` gives the API's 429, and `paused` its 503.

## Check it

```text
npm test             the stream reader, the event fold and the fake API, with Node alone
npm run test:view    the React view rendered to HTML for every recorded stream (needs the packages)
npm run build        type check, then the static files in web/dist
```

`test:view` needs no test framework. Vite, which the page has anyway, loads the `.tsx` components inside a `node --test` file, through `test/view/render.ts`, so the components and `react-dom/server` share one React.

`npm test` needs no package, because Node 24 runs TypeScript files as they are. So the code in `src/stream`, `src/strings.ts` and `fake` uses only Node's and the browser's own modules, imports with the `.ts` extension, and keeps to TypeScript that only erases types: no `enum`, no `namespace`.

## Serving it (X1.5, with session D's server)

`npm ci && npm run build` writes everything to `web/dist`:

| Path | What |
|---|---|
| `index.html` | The chat page |
| `admin.html` | The review screen and the page of numbers |
| `assets/` | Scripts, styles and the Devanagari font, with a hash in every file name |
| `fonts/` | The font's licence, the SIL Open Font License 1.1 |

What the server needs:

- **Static files** from `web/dist`. `index.html` and `admin.html` with `Cache-Control: no-cache`, and `assets/` with a long cache, because their names change with their content.
- **`/v1/*` and `/healthz` passed on to the API** on the same address. The page then needs no CORS, and it can read the `X-Session-ID` and `X-Request-ID` headers.
- **No buffering of the event stream.** `POST /v1/ask` answers `text/event-stream`, and each event must reach the visitor at once. In Caddy that means `flush_interval -1` on the route to `/v1/ask`. Compression must not hold the stream back either.
- **A strict content security policy is possible.** The built pages hold no inline script and no inline style: `default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:`. Add `frame-ancestors 'none'`: the page lives on its own address and is never shown inside another site (the lead, 4 Dec; ARCHITECTURE 15.6).
- **One font file is served with the pages** (#237, D-72): Noto Sans Devanagari, v2.007 of notofonts/devanagari, the unhinted variable TTF, 276 KB, under the SIL Open Font License 1.1.
  - It covers Devanagari, Devanagari Extended and the Vedic Extensions, so the mantras' accents and Vedic signs draw on a phone or a computer whose own fonts lack them.
  - `unicode-range` keeps it to those blocks, so every other letter keeps the device's own font.
  - It loads from `assets/` on the same address, so `default-src 'self'` already allows it, with no `font-src` of its own.
  - Compressing it on the server (gzip or zstd) takes it to about 117 KB.
  - Its licence travels with it in `fonts/`. It is a file, not a package.
- **The admin page holds no secret.** The API checks the token on every review and numbers call. Hiding `admin.html` as well is the server's choice.

## Where things are

| Path | What |
|---|---|
| `src/stream/events.ts` | The eleven events of `POST /v1/ask`, as `src/vedic/api/stream.py` sends them, the mantra line and the summary (X8.2) among them |
| `src/theme.css` | The look in one place (X8.1): colours, fonts, corners and shadows as tokens, light only. `test/theme.test.ts` holds every text pair to WCAG AA |
| `src/stream/reveal.ts`, `src/components/reveal.tsx` | Words one after another (X8.3): the arithmetic, and the card's hook. Off under `prefers-reduced-motion` and in the rendered tests |
| `src/fonts` | The Devanagari font the pages serve (its licence is in `public/fonts`), checked by `test/font.test.ts` |
| `src/stream/sse.ts` | Reads a server-sent event stream. `fetch` reads it, because an `EventSource` cannot send a POST |
| `src/stream/ask.ts` | Sends one question and hands each event on. A refusal (429, 503), a lost connection or a cut stream becomes one error event |
| `src/stream/answer.ts` | Folds the events into what the page shows: progress lines, sentences with their markers, parts, references, related mantras, lists, passages, the fixed text |
| `src/strings.ts` | The one translations file: every text of the interface in English and Hindi, by key. Stage lines, error and limit messages, labels |
| `src/i18n.tsx` | The interface language for the components: a context and the `useT` hook |
| `src/components` | The question box, the answer card (`docs/ANSWER_LAYOUT.md`) and the report form |
| `src/admin` | The admin page: the review screen (X2.1) and the page of numbers (X4.1), on the API agreed with D on #101 |
| `fake` | The fake API: the recorded streams, `/v1/report`, and the review and numbers endpoints with invented items |
| `test` | `*.test.ts`, run by Node. `test/view` renders the components through Vite |
| `test/fixtures` | `gate_streams.json`: session D's twenty gate questions as the page receives them, with the gate's kept outcomes. Made again by `uv run python web/test/fixtures/gate_streams.py` after D records the gate again (no paid call) |
