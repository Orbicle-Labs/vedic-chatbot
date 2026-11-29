---
paths:
  - "prompts/**"
---

# Prompts

- One folder per role: `prompts/<role>/v1.md`, then `v2.md`. Never edit a version used in a recorded evaluation run; add the next version.
- A prompt that returns structured data keeps its output shape beside it as `schema.json`.
- Put the fixed part first and the changing part last, so prompt caching works.
- No library text in a prompt file. Examples are invented.
- No secret and no private business rule. Treat every prompt as public.
- Never ask the model to write a reference, a quote or a commentator's name. It cites sentence ids; code renders the rest.
- A prompt change needs evaluation numbers before and after in its pull request.
