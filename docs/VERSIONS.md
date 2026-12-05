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
| Library (`lib`) | 1 | 4 Dec 2026, ingest runs 44 and 45 on 21d03bb, the Answer laptop | The export of 17 November: 107 works, 20,380 mantras, 208,521 records, 453,782 sections, 1,653 data issues. `full library: 379,156 passages, fingerprint bff5ef10f579af5a9f9e`. The second run changed nothing. Frozen by the backup by hand 20261204-112055; its restore check passed (A3.4, #323). The dictionary in `kb` is not part of it |
| Mini library fingerprint | `mini library: 14,778 passages, fingerprint 86abb505d06e63d262b7` | 4 Dec 2026 | The same line on both laptops: the Answer laptop's build, and the Data laptop's count from the Excel files with the code on `main` (#323) |
| Question-and-answer sets | | | |
| Study cards | | | |
| Topic list | | | |
| Word-meaning dictionary (`kb.word_meanings`) | 1 | 4 Dec 2026, the cut of b9ddf68 on `main` at f4f11f3, rebuilt by the lead tab on the Answer laptop after its sync 0a3e6f5 | 12 profiles, 846,845 entries in the table, counted by the lead tab (#341). A's count from the Excel files gives 847,130: the 285 more are in 29 cells of records that name no single mantra (harisharan-rig 191, harisharan-yajur 78, harisharan-atharva 16), which the dictionary leaves out because every entry needs a mantra. Accepted on #105 (comment 7412318800, A2.2): each profile's sample of 300 is at least 95 % right, marked by the lead tab under D-70 until a scholar reads the sheets. The known faults, each with its size, are written there |
| Passage vectors | | | |
| Pipeline (`config/pipeline.yaml`) | 1 | 5 Dec 2026, B2.8 on the Data laptop | Arms on: exact 2.0, keyword 0.25, Roman 1.0, dense 2.0 (E8), the sets' `dense_question` 2.0 (E2, #284; `questions_mini` loaded through the injection filter at 0.7 on 5 Dec, 148,202 texts, 1 of 74,102 sets left out). Off: the card arms (E3), translations (E7), the dictionary arm, E8b's keyword floor (#363). Top 12 mantras, a pool of 80 with twins (E4, one per hit), the question as typed for the dense arms, select prompt 1 (v3 measured and not kept, #363). Each run records the file's hash as `pipeline_version` |
