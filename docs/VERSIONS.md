# Versions

What is running. Session D fills in the first table in SETUP part 8. Each session adds a row to the others whenever it freezes something. Every answer's audit row records the versions it used.

## Platform

| Component | Version | Set on |
|---|---|---|
| Python | 3.13 | 24 Nov 2026 |
| uv | 0.13.6 on the Answer laptop | 29 Nov 2026 |
| Postgres image | `postgres:17.12` (server 17.12, Debian 17.12-1.pgdg13+1) | 29 Nov 2026 |
| Qdrant image | `qdrant/qdrant:v1.20.2` | 29 Nov 2026 |
| Claude Code extension, Data laptop | 2.1.257 or later. The second developer fills in the exact version | |
| Claude Code extension, Answer laptop | 2.1.332 | 29 Nov 2026 |

The image versions are the ones `uv run poe doctor` printed on the Answer laptop. They are pinned in `infra/docker-compose.yml`. Before the Data laptop syncs this in, the second developer compares its `doctor` output. If it runs a newer Qdrant, we pin to the newer version before the Data laptop syncs.

## Models

| Role | Model ID | Set on |
|---|---|---|
| See `config/models.yaml` | | |

## Data and indexes

| Item | Version | Built on | Notes |
|---|---|---|---|
| Export from the website | 17 Nov 2026 | | 155 files |
| Library (`lib`) | | | |
| Mini library fingerprint | | | The same line on both laptops |
| Question-and-answer sets | | | |
| Study cards | | | |
| Topic list | | | |
| Passage vectors | | | |
| Pipeline (`config/pipeline.yaml`) | 0 | | Baseline |
