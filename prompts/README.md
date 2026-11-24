# Prompts

One folder per prompt. Each folder has one owner, shown below. Session C reviews every change here, whoever writes it.

No prompt exists yet. This is the planned layout. Each session adds its prompts when it reaches the task that needs them, starting with C0.1.

```text
prompts/
  understand/v1.md      route and rewrite the question          (Haiku)           C
  understand/schema.json
  select/v1.md          keep the passages that answer           (Haiku)           B
  write_normal/v1.md    write from the selected passages        (Sonnet)          C
  support_check/v1.md   does the cited text support a sentence  (Haiku)           C
  plan_deep/v1.md       split a theme into sub-questions        (Sonnet)          C
  write_deep/v1.md      the longer theme answer                 (Sonnet)          C
  check_deep/v1.md      second-model check of a deep answer     (Opus)            C
  sets/v1.md            question-and-answer sets                (Haiku, batch)    A
  cards/v1.md           study cards and topic tags              (Sonnet, batch)   A
  topic_list/v1.md      draft the topic list                    (Opus)            A
  judge/v1.md           mark an answer against the rubric       (Opus)            D
```

Rules, also in `.claude/rules/prompts.md`:

- A version that has been used in a recorded test run is never edited. Add the next version.
- The fixed part comes first and the changing part last, so prompt caching works.
- No library text. Examples are invented.
- No secret. Treat every prompt as public.
- The model cites passages. It never writes a reference.
- A prompt change needs test numbers before and after.
