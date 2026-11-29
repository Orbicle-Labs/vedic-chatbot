# Vedic chatbot

Question answering for [vedicscriptures.in](https://vedicscriptures.in), built only on the society's library of mantras and commentaries. Every point in an answer names its commentator, shows the exact words it rests on and links to the mantra. When the library does not support an answer, the bot says so and lists related mantras.

## How it works, in one paragraph

A question is first checked by code for things it can answer exactly (a mantra reference, pasted mantra text, a deity or seer list, a word). Otherwise a small model plans the search (the question in Hindi and English, up to three queries), keyword and vector search find candidate mantras, a small model keeps the few that can answer, and Claude Sonnet writes short points that cite numbered sentences of those mantras' commentary. Code checks every citation, a second call checks that each point is supported, and only then does the point stream to the visitor with its quote, commentator and reference, all built by code. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documents

| Document | Read it for |
|---|---|
| [docs/PLAN.md](docs/PLAN.md) | Milestones to the 16 December demo, gates, costs, risks |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The pipeline, the data model, the event stream, how it scales |
| [docs/DATA.md](docs/DATA.md) | What the export holds and how it is loaded |
| [docs/EVALUATION.md](docs/EVALUATION.md) | How we measure search and answers |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why each main choice was made |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Setup, commands, coding standards, how to switch a model |
| [CLAUDE.md](CLAUDE.md) | Rules for Claude Code sessions in this repo |

## Quick start

```text
# 1. Workspace: this repo sits beside vedic-local (data) and vedic-secrets (keys).
#    If they live elsewhere, set VEDIC_HOME to the folder that holds them.
# 2. Keys: copy .env.example to vedic-secrets/.env and fill it in.

uv sync                    # Python 3.13 and the packages
uv run poe doctor          # checks keys (without printing them), data and database
uv run poe up              # local Postgres with pgvector, in Docker
uv run poe migrate         # create the tables
uv run vedic lib build     # load the Excel export (no model cost)
uv run vedic lib check     # print the library counts
uv run vedic index build   # keyword indexes and lookups (no model cost)
uv run vedic embed run     # vectors for search (paid: prints the cost and asks first)
uv run vedic ask "..."     # one question in the terminal
uv run poe api             # the API and the chat page on http://127.0.0.1:8000
uv run poe check           # format, lint, types, unit tests, repo guard
```

## Layout

```text
config/        models, pipeline, app and library settings (YAML, reviewed like code)
docs/          plan, architecture, data, evaluation, decisions, development
evals/sets/    question sets that hold no library text
infra/         Docker Compose for local services
migrations/    database migrations, written by hand
prompts/       one folder per prompt, versioned
scripts/       the repo guard (keeps data and keys out of Git)
src/vedic/     the application (see docs/ARCHITECTURE.md for the packages)
tests/         unit tests on invented text; data and paid tests are marked
web/           the chat page
legacy/c2/     benchmark code that parts of the loader and prompts were ported from
```
