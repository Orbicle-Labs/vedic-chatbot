---
paths:
  - "tests/**"
---

# Tests

- Put a test in the folder of the package it tests: `tests/unit/library/`, `tests/unit/llm/`, `tests/unit/answer/` and so on.
- Invented text only. Never paste a mantra, a commentary passage or a real question into a test or a fixture.
- A test that reads `vedic-local` or the database carries `@pytest.mark.data`.
- A test that calls a model carries `@pytest.mark.paid`. Unit tests use `ScriptedProvider` from `vedic.llm.providers.scripted`.
- Test names say what must be true, for example `test_a_point_citing_an_unknown_sentence_is_dropped`.
- A bug fix comes with a test that fails without the fix.
