---
paths:
  - "prompts/**"
---

# Prompts

- One folder per prompt: `prompts/<name>/v1.md`, then `v2.md`. Never edit a version that has been used in a recorded test run. Add the next version.
- A prompt that returns structured data keeps its output shape beside it as `schema.json`.
- Put the fixed part first and the changing part last, so prompt caching works.
- No library text in a prompt file. Examples must be invented.
- No secret and no private business rule in a prompt. Treat every prompt as public.
- Never tell the model to write a reference. It cites passages. Code renders the reference.
- A prompt change needs test numbers before and after in the laptop's pull request.
- Each prompt folder has one owner: `select` is session B's, `sets`, `cards` and `topic_list` are session A's, `judge` is session D's, and every other folder is session C's.
- Session C reviews every prompt change, whoever writes it. On the Answer laptop that happens in the cross-check. A prompt from the Data laptop needs the lead's approval of that laptop's pull request. To get the review earlier, open an issue with the label `to-c`.
