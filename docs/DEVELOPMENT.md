# Development

Setup, daily commands, coding standards and the common changes: a migration, a prompt, a model switch, a new provider.

## Setup

1. **Workspace.** Put the repo beside two folders that never enter Git:

   ```text
   <workspace>/vedic-chatbot/    this repo
   <workspace>/vedic-local/      data/ (the Excel export), work/, reports/
   <workspace>/vedic-secrets/    .env with the keys
   ```

   If they live elsewhere, set `VEDIC_HOME` to the folder that holds `vedic-local` and `vedic-secrets`. `VEDIC_ENV_FILE` points at a different keys file.

2. **Keys.** Copy `.env.example` to `vedic-secrets/.env` and fill in `VEDIC_ANTHROPIC_API_KEY`, `VEDIC_GEMINI_API_KEY` and `VEDIC_PG_PASSWORD`. Never commit, print or paste them. Do not set `ANTHROPIC_API_KEY` in your shell.

3. **Tools.** [uv](https://docs.astral.sh/uv/) and Docker (Docker Desktop, or colima on macOS). Then:

   ```text
   uv sync
   uv run poe doctor
   uv run poe up
   uv run poe migrate
   uv run vedic lib build
   uv run vedic index build
   ```

   `docs/PLAN.md` ("First run on real data") lists the next steps and what each costs.

## Daily commands

| Command | What it does |
|---|---|
| `uv run poe check` | Format check, lint, strict types, unit tests, repo guard. Must pass before a commit |
| `uv run poe fmt` | Format and auto-fix lint |
| `uv run poe test` | Unit tests only |
| `uv run poe doctor` | Python, keys (set or empty, never the value), data folder, Postgres, pgvector, migrations |
| `uv run poe up` / `uv run poe down` | Local Postgres with pgvector in Docker; data stays in a named volume |
| `uv run poe migrate` | Apply migrations |
| `uv run poe api` | The API on `http://127.0.0.1:8000`, reloading on change |
| `uv run vedic --help` | Every command: `lib`, `index`, `embed`, `ask`, `eval`, `llm`, `infra` |
| `uv run vedic ask "..." --trace` | One question in the terminal, then what each stage did |
| `uv run vedic eval exact` / `search` / `run` | exact-v0, search recall, answer runs (see EVALUATION.md) |
| `uv run pytest -m data` | Tests that need the built library (never in CI) |
| `uv run pytest -m paid` | Tests that call a model (never in CI; ask before running) |

## Coding standards

- **Python 3.13, typed everywhere.** `mypy --strict` passes. `ruff` formats and lints (line length 100).
- **Plain functions and small modules.** A pipeline stage is a function that takes frozen values and returns new ones. No clever abstractions, no framework.
- **Typed boundaries.** Pydantic models for config files and for values between stages (`vedic.contracts`); frozen dataclasses for internal rows. Unknown fields are rejected.
- **Configuration, not constants.** Model IDs and prices in `config/models.yaml`; search and read sizes in `config/pipeline.yaml`; service limits in `config/app.yaml`; the export's columns in `config/library.yaml`. Prompts in `prompts/`.
- **Errors.** Batch jobs fail loudly and name the input that failed. The API returns a safe message and logs the error. Callers catch `vedic.llm` errors, never a provider SDK's.
- **Logging.** `vedic.core.log.get_logger`; fields, not formatted strings. No library text above debug level, never a key, never a raw IP address.
- **Files.** Open with `encoding="utf-8"`. Use `pathlib`. Paths may contain spaces; the team works on macOS, Linux and Windows.
- **Tests.** In `tests/unit/<package>/`, named for what must be true (`test_a_point_citing_an_unknown_sentence_is_dropped`). Invented text only. Mark tests that need the library `@pytest.mark.data` and tests that call a model `@pytest.mark.paid`. Use `ScriptedProvider` from `vedic.llm.providers.scripted` to test anything that calls the gateway.

## Git

- Work on a branch; open a pull request to `main`. CI runs `uv run poe check`.
- Commit files by name. Never `git add -A`, `git add .`, `--amend` on shared history, force pushes or `--no-verify`.
- A pull request that changes search, prompts or `config/pipeline.yaml` carries evaluation numbers before and after.
- `scripts/guard_repo.py` (part of `check`) rejects data files, env files, files over 1 MB, anything that looks like a key, and files with more than 3,000 Indic letters outside `evals/sets/` and `legacy/c2/`.

## Common changes

### A database migration

Migrations are written by hand in `migrations/versions/`, numbered in order, with `upgrade` and `downgrade`. Every table lives in a schema: `lib` (the library as delivered), `kb` (what we build on it), `qa` (approved answers) or `ops` (logs, flags). Never edit a migration that has reached `main`; add a new one. Print the SQL without a database: `uv run alembic upgrade head --sql`.

### A prompt

Add `prompts/<role>/v<N+1>.md` (and `schema.json` for a structured reply) instead of editing a version that a recorded evaluation used. Put the fixed part first and the changing part last, so prompt caching works. No library text in a prompt: examples are invented. Never ask a model to write a reference or a quote.

### Switching a role to another model

1. Add the model under `models:` in `config/models.yaml` with its prices.
2. Point the role at it (`roles: write: { model: <name>, ... }`).
3. `uv run vedic llm ping` proves the key and model id work (a fraction of a cent).
4. `uv run vedic eval run --set human-v0 --part dev` and compare with the stored baseline in `evals/history.csv`.

A new embedding model also needs one embedding run (`vedic embed run`); its vectors sit beside the old ones under their own `model` value, so switching back is free.

### A new provider (for example OpenAI)

1. Add `src/vedic/llm/providers/openai.py` with a class that has `generate` and `stream` (and `embed` if needed) with the shapes in `providers/base.py`. Use the official SDK; map `effort` to the provider's own setting.
2. Register a builder in `src/vedic/llm/providers/__init__.py` and a key field in `vedic.core.config.Settings`.
3. Add the provider under `providers:` in `config/models.yaml`.
4. Add unit tests with a fake client, as `tests/unit/llm/test_adapters.py` does for Anthropic.

No other module changes: only `src/vedic/llm` may import a provider SDK, and a test enforces it.

### A new export of the library

Put it in `vedic-local/data/` and run `uv run vedic lib build`. A new column header stops the build and names the header: add it to `config/library.yaml` under the right role. Run `uv run vedic lib check` and compare the counts with `docs/DATA.md`. Records whose text did not change keep their vectors.
