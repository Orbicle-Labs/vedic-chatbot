---
paths:
  - "tests/**"
---

# Tests

- Put a test in the folder of the area it tests: `tests/unit/library/`, `tests/unit/search/`, `tests/unit/answer/`, `tests/unit/llm/` and so on. The folder decides which session owns the test, and `uv run poe mine <letter>` runs only your own folders.
- Invented text only. Never paste a mantra, a commentary passage, a study card or a set into a test or a fixture.
- A test that reads `../vedic-local` or the database carries `@pytest.mark.data`.
- A test that calls Claude or Gemini carries `@pytest.mark.paid`. Unit tests use the gateway's recorded mode.
- Test names say what must be true, for example `test_a_quote_that_is_not_in_the_passage_is_dropped`.
- A bug that reached `main` gets a test that fails without the fix.
