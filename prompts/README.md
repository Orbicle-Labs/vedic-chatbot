# Prompts

One folder per role, versioned: `prompts/<role>/v<N>.md`, with `schema.json` beside the roles that return structured data. The gateway logs the prompt id (`write/v1`) with every call.

| Role | Model (config/models.yaml) | Returns |
|---|---|---|
| `plan` | Haiku | JSON: language, standalone question, Hindi and English forms, queries, flags |
| `select` | Haiku | JSON: which candidate mantras to keep, and whether they can answer |
| `write` | Sonnet | Plain text: `ANSWER` or `NO_SUPPORT`, then one point per line ending with sentence ids |
| `verify` | Sonnet | JSON: whether the cited sentences support the point |
| `judge` | Sonnet, batch | JSON: one of the five answer labels, with a short reason |

Rules:

- A version used in a recorded evaluation run is never edited. Add the next version.
- The fixed part first, the changing part last, so prompt caching works.
- No library text. Examples are invented.
- No secret. Treat every prompt as public.
- The model cites sentence ids. It never writes a reference, a quote or a commentator's name; code adds those.
- A prompt change carries evaluation numbers before and after in its pull request.
