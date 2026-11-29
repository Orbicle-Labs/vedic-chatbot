# Integration tests

Tests that need local services or the built library. Mark each one:

- `@pytest.mark.data` if it reads `vedic-local` or the database
- `@pytest.mark.paid` if it calls a model

Run them on your machine with `uv run pytest -m data` (and `-m paid` only after a yes on the cost). CI skips both.
