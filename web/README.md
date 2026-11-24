# Web chat page

Session X builds this in tasks X1.1 to X1.5 of `docs/tracks/E-extras.md`, then the review screen (X2.1) and the page of numbers (X4.1). TypeScript, React and Vite.

Create the project from this folder's parent:

```text
npm create vite@latest web -- --template react-ts
```

This folder already holds this README. When the tool says the folder is not empty, choose to ignore the existing files and continue.

What the page does:

- Sends the question to `POST /v1/ask` and reads the event stream described in `docs/ARCHITECTURE.md` section 6.5.
- Shows progress lines while the answer is being prepared.
- Shows each checked sentence as it arrives, with its references in a side panel.
- Marks an approved answer as approved by the committee.
- Has a "detailed answer" button and a "report this answer" button.
- Works in Hindi and English, and on a phone.
- Carries a short privacy line: questions are stored to improve the service, so do not enter personal details.

Until the API streams real answers, the page is built against a small fake server that replays `tests/fixtures/stream_invented.jsonl`, a recorded stream made from invented text. Session D provides that file in task D1.2.

The page holds no key and no business rule. Everything it shows comes from the API.
