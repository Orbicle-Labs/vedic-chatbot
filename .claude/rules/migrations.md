---
paths:
  - "migrations/**"
---

# Migrations

- Take the migration turn first. `gh issue list --label migration --state open` must show nothing. Then sync, so that you start from the newest `main`, and open an issue with the label `migration` that names your task.
- Session A writes the migrations for `lib` and `kb`. Session D writes them for `ops` and `qa`.
- A migration is a shared file. Save it by name, in a commit of its own, one migration per commit. Name it for what it changes.
- Ask for the laptop's pull request soon after, because the other laptop waits for the turn. Close the issue when the migration is on `main`.
- Write `upgrade` and `downgrade` by hand. Do not use autogenerate.
- Every table goes in a schema: `lib`, `kb`, `qa` or `ops`. Nothing goes in `public`.
- Never drop or rename a column that another session reads without that session's agreement, by message or on an issue.
- Never edit a migration that is already on `main`. Add a new one.
- Check the SQL without a database: `uv run poe sql`. Every `alembic` command typed by hand asks a person first.
- The tabs on a laptop share one database. Send the other tab a HEADS-UP before you apply a migration. To try a risky one first, set `VEDIC_PG_DB=vedic_scratch` for that command.
