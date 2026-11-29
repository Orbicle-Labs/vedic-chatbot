# Chat page

A single page in plain HTML, CSS and JavaScript, served by the API at `/`. No build step.

It sends the question to `POST /v1/ask` and reads the server-sent events described in `docs/ARCHITECTURE.md` ("The event stream"):

- `stage` events become progress lines;
- `mantras` shows the mantra cards found;
- `point` events add checked points, each with its commentator, and a quote and reference that open on a click;
- `related` lists related mantras; `done` ends the answer (or shows the decline or clarify text); `error` shows a safe message.

The page holds no key and no business rule. Everything it shows comes from the API. To move it to a framework later, keep the same event list.
