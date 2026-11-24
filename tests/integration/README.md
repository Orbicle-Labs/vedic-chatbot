# Integration tests

Tests here need the local services and usually the mini library. Mark each one:

- `@pytest.mark.data` if it reads the library from `../vedic-local` or the database
- `@pytest.mark.paid` if it calls Claude or Gemini

Run them on your laptop with `uv run pytest -m data` or `uv run pytest -m "data or paid"`. CI skips both marks.
