---
paths:
  - "migrations/**"
---

# Migrations

- Write `upgrade` and `downgrade` by hand. Do not use autogenerate.
- Number migrations in order (`0005_...`) and keep one head; `tests/unit/test_repo.py` fails on two.
- Every table goes in a schema: `lib` (the library as delivered), `kb` (what we build on it), `qa` (approved answers) or `ops` (logs, flags). Nothing goes in `public`.
- Never edit a migration that has reached `main`. Add a new one.
- Check the SQL without a database: `uv run alembic upgrade head --sql`.
- Ask the human before applying a migration to a shared or server database.
