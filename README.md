# Vedic chatbot

A question-answering chatbot for vedicscriptures.in. It answers only from the site's library of mantras and commentaries, gives a reference for every answer, and replies in the user's language.

Prototype, 24 November to 16 December 2026. Private repo. The library data is never in this repo.

Two developers build it. Each runs two Claude Code sessions at the same time, as tabs in one folder. Each laptop has one folder and one branch.

## Start here

| If you want to | Read |
|---|---|
| Set up a laptop and its two tabs | `SETUP.md` |
| Know how the sessions work together, and where every change goes | `docs/WORKFLOW.md` |
| Understand the design | `docs/ARCHITECTURE.md` |
| See which session builds what, and when | `docs/BUILD_PLAN.md` |
| Find a session's tasks and its kickoff prompt | `docs/tracks/` |
| Know the rules Claude Code follows | `CLAUDE.md` |
| Know what was decided and why | `docs/DECISIONS.md` |
| Know how much data is in the prototype | `docs/DATA_SCOPE.md` |
| Know how we measure | `docs/EVALUATION.md` |

## The folders on a laptop

```text
C:\vedic\
  vedic-chatbot\     the one checkout. Every tab on this laptop works here
  vedic-local\       data. Never in Git
  vedic-secrets\     keys. Never in Git
```

| Laptop | Tabs | Branch |
|---|---|---|
| Data | `A` Library and knowledge, `B` Search, later `X` Extra packages | `data` |
| Answer | `C` Answer, `D` Quality and platform | `answer` |

## Daily commands

```text
uv run poe status              whose changes are waiting, and what the next pull request will carry
uv run poe mine a              check session A's own files
uv run poe save "A1.2 ..."     commit session A's files, and only those, then push
uv run poe review b            session B's commits since main, for the cross-check
uv run poe sync                bring main in. Every tab must have saved
uv run poe check               format, lint, types, tests and the repo guard, on everything
uv run poe doctor              check this machine and this folder

uv run poe up                  start local Postgres and Qdrant
uv run poe migrate             apply database migrations
uv run poe laptop data         name the laptop, once: data or answer
```

## Six rules

1. No library text and no key ever enters this repo.
2. Every model call goes through `vedic.llm`.
3. A reference is built by code, and a quote is shown only after an exact match.
4. Each session edits and saves only its own files. The folder is shared.
5. Each laptop works on one branch, and nothing sweeps or rewrites the folder.
6. `main` changes only through a merged pull request.
