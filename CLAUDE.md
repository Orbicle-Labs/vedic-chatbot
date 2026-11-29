# Vedic chatbot: rules for Claude Code

Read `docs/PLAN.md` (what we are building and the current milestone) and `docs/ARCHITECTURE.md` (how it fits together) before changing code. `docs/DEVELOPMENT.md` has the commands and coding standards.

## What this project is

A chatbot for vedicscriptures.in that answers only from the society's library of mantras and commentaries, cites the exact words behind every point, and replies in the visitor's language. Demo to the society's committee on 16 December 2026.

## Rules with no exceptions

1. **No library text in Git.** No Excel file, no mantra or commentary text, no translation, vector or report that quotes text. It all lives in `vedic-local/`. This covers tests, fixtures, prompts, comments, commit messages and pull requests. Tests use invented text.
2. **No keys in the repo.** Keys live only in `vedic-secrets/.env`. Never open, print, copy or log that file or its values. Never create a variable named `ANTHROPIC_API_KEY`; the app reads `VEDIC_ANTHROPIC_API_KEY` and `VEDIC_GEMINI_API_KEY`. Check keys with `uv run poe doctor`, which prints no value.
3. **One gateway.** Only `src/vedic/llm` imports a provider SDK (`anthropic`, `google.genai`, `openai`). Everything else asks the gateway for a role. Model IDs appear only in `config/models.yaml`.
4. **Ask before spending.** Before any run that may cost more than 1 US dollar, print the item count, the token estimate and the cost estimate, then stop and wait for a yes from the human. Pilot before bulk. Use the batch interface for bulk work.
5. **Code writes references, quotes and links.** A model cites sentence ids. Code turns them into the commentator, the exact stored text and the reference. A model never types one.
6. **Decline by rule.** If no point survives the checks, the reply is the fixed decline text with related mantras. Code makes that decision.
7. **NFC everywhere.** Stored text is NFC. Search keys are separate fields made by `vedic.core.text`.
8. **Derived items are keyed by a hash** of their input, prompt version and model, so a rerun neither duplicates nor pays twice.
9. **Every question writes one `ops.ask_log` row, and every model call one `ops.llm_calls` row.**
10. **No new framework or service** without a row in `docs/DECISIONS.md`. No LangChain, LlamaIndex, agent framework, graph database or separate vector database.
11. **Add a pipeline layer only when its trigger in `docs/PLAN.md` has fired**, with the numbers in the pull request.
12. **Git:** work on a branch, commit files by name, never `git add -A` or `git add .`, never force push, never push to `main`, never skip hooks. `main` changes only through a reviewed pull request.

## How to work

- One milestone at a time, in the order of `docs/PLAN.md`. Stop at each gate and show the numbers.
- Write tests with the code. A task is done when `uv run poe check` passes. Tests that need the library carry `@pytest.mark.data`; tests that call a model carry `@pytest.mark.paid`. Neither runs in CI.
- Prompts are files: `prompts/<name>/v<N>.md`, with `schema.json` beside structured ones. A version used in a recorded evaluation is never edited; add the next one.
- Numbers from experiments go in `docs/experiments/`, never library text.
- When a fact about an SDK, a model or a price matters, check the current documentation, not memory.
- When unsure about what the data means, about scripture, or about anything that spends money: ask the human.

## Commands

| Command | What it does |
|---|---|
| `uv run poe check` | Format check, lint, types, unit tests, repo guard |
| `uv run poe fmt` | Format and fix lint |
| `uv run poe doctor` | Check keys (without printing them), data and database |
| `uv run poe up` / `down` | Start or stop local Postgres with pgvector |
| `uv run poe migrate` | Apply database migrations |
| `uv run poe api` | Start the API on port 8000 |
| `uv run vedic lib build` / `check` | Load the export; print the library counts |
| `uv run vedic llm roles` | Which model does which job, with prices |
| `uv run pytest -m data` | Tests that need the built library |
