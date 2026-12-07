# Session A. Library and knowledge

| | |
|---|---|
| Laptop | Data |
| Tab name and branch | `A`, on the branch `data` |
| Commit messages start with | `A` and the task ID, as in `A1.2 ingest: ...` |
| Same folder | Session B, Search, in the tab `B`. Reach it by message |
| Other laptop | Sessions C and D. Reach them by an issue with the label `to-c` or `to-d` |

**Mission.** Turn the Excel export into clean, linked tables, then build the knowledge on top: word index, dictionary, topics, study cards and question-and-answer sets. Every other session reads what you build.

**You own:** `src/vedic/library`, `src/vedic/knowledge`, `src/vedic/db`, their test folders in `tests/unit` and `tests/integration`, `prompts/sets`, `prompts/cards`, `prompts/topic_list`, `config/tables.yaml` and `config/taxonomy`. You also write the migrations for `lib` and `kb`. A migration is a shared file, so take the turn and save it by name.

**You provide:** the `lib` and `kb` tables, and the query functions in `vedic.db` that B and C call. Nobody else writes SQL against your tables. B gets them at once, in the folder and the database you share. C and D get them when the Data laptop's pull request reaches `main`.

**You consume:** the gateway from session D, through `main`.

**Start from:** `legacy/c2/common` (loader, text rules, chunker, mantra groups), `legacy/c2/D` (set generation and filters), `legacy/c2/c2_config.yaml` (the column map for every work). Port, do not rewrite.

**In the shared folder:** you are the only writer of the schemas `lib` and `kb`. Send B a HEADS-UP before a re-ingest, a rebuild or a migration. B's files sit in this same folder. Read them when you need to, and never change them.

Tick a task's box when its "done when" line is true, and save the track file with the task's last commit.

## Phase 0. Setup (24 to 25 Nov)

- [x] **A0.0 Session ready.** In the tab named `A`, on the branch `data`: `uv run poe doctor` passes, session B has answered your HELLO, and you tick this box and save it with `uv run poe save "A0.0 session ready"`. *Done when:* the box is ticked on `main`, after the laptop's first pull request.
- [x] **A0.1 Port the loader and text rules.** Excel reading, filler cells, cleaning. Move the per-work column map into `config/tables.yaml`. *Done when:* the cleaning rules have unit tests on invented rows.
- [x] **A0.2 Port the chunker and the mantra key.** Change the size target from tokens to characters, about 500. *Done when:* the same input always gives the same passages and IDs.
- [x] **A0.3 Draft the `lib` schema** from ARCHITECTURE 4.2. Agree it with B by message, and bring it to the architecture review for C and D. *Done:* `src/vedic/db/lib_tables.py`, agreed with B, sent to C and D as issue #9.

## Phase 1. Foundation (26 to 30 Nov)

- [x] **A1.1 Schema.** Migrations and models for `mantras`, `works`, `records`, `sections`, `passages`, `data_issues`, `ingest_runs`. Take the migration turn first. *Done when:* `uv run poe migrate` builds them on an empty database.
- [x] **A1.2 Ingest.** `vedic lib ingest` loads all 155 files, every language. *Done when:* 20,380 mantras and 208,521 records are loaded, and a second run changes nothing.
- [x] **A1.3 Issues and the work list.** Occurrence numbers for repeated references. Flags for the unclear, missing and unreadable rows. Each work gets its language, status, twin and series. *Done when:* `data_issues` matches the 821 rows of `data-issues.csv`, the nine Sanskrit works each point to their Hindi twin, and the five Hindi Rigveda works form one series.
- [x] **A1.4 Passages.** `vedic lib passages` cuts records at column boundaries first, then at sentence ends. No header in the text. *Done when:* every passage is an exact substring of its record at the stored position, and a second run gives identical IDs.
- [x] **A1.5 Structure.** Same-text groups, coverage per work, neighbours. *Done when:* 2,755 mantras sit in a same-text group, as C2 found.
- [x] **A1.6 Mini and full builds.** `vedic lib build --scope mini` and `--scope full`, plus `vedic lib fingerprint`, which prints one line made from every passage ID. *Done when:* session D builds the mini library on the Answer laptop from merged code in under ten minutes, and its fingerprint equals yours.
- [ ] PARKED #38 **A1.7 Question-and-answer sets.** Port the C2 generator to the gateway's batch interface, as the command `vedic gen sets`. Pilot on 2,000 passages, give the lead the report, then run the bulk on the lead's yes. *Done when:* `kb.qa_sets` holds sets for every searched passage with its three check flags, and a second run skips finished passages.

## Phase 2. Knowledge layers (1 to 5 Dec)

- [x] **A2.0 Lists by code (D-54, #55).** `mantras_listed(kind, text, scope)` in `vedic.db.lib_read`: the mantras of a deity, a seer or a metre, with the name found in the question across spellings and scripts, and the mantras where a word occurs by its exact pada form. Shape agreed with C on #57 and with B. *Done when:* it is on `main` and session C has been told on a `to-c` issue.
- [x] **A2.1 Pada word index.** *Done when:* every mantra's words are in `pada_words` with a search key.
- [x] **A2.2 Word-meaning dictionary.** One parser profile per work, starting with the five largest. *Done when:* for each accepted profile, a human has checked 300 sampled entries and at least 95% are right. Works that cannot be parsed reliably are listed and skipped. Session X takes the profiles after the first five, as task X5.1.
- [x] **A2.3 Topic list version 1.** Opus drafts 300 to 500 topics in two or three levels from the subject lines. Export a sheet for the scholars and import their edits. *Done when:* the list is versioned in `config/taxonomy`.
- [ ] PARKED #139 **A2.4 Study cards.** The command `vedic gen cards`. Pilot on 500 mantras, the lead reads 20, then all 20,380. *Done when:* every teaching point's quote is found word for word in the passage it names, and every topic is in the list.
- [ ] PARKED #139 **A2.5 Topic tags.** *Done when:* `mantra_topics` is filled from cards and subject lines, with evidence passages.
- [x] **A2.6 Graph queries.** `commentaries_for`, `twin_passages`, `same_text_mantras`, `series_for`, `mantras_for_topics`, `coverage`. *Done when:* B and C use them with no SQL of their own.
- [x] **A2.7 Translation sample for test E7.** Hindi and English search-only copies of the mini library's passages.
- [x] **A2.8 Fresh export**, if the data owner sends one. Falls away: the society sends none, and the prototype is built with the data we have (D-70, #283 point 2; #112 closed).

## Phase 3. Deep path support and freeze (6 to 10 Dec)

- [ ] PARKED #402 **A3.1 Theme drafts.** With session C, run the deep path on the top 50 themes on the server and store the results as drafts for the committee. Agree the command and the day with C through an issue.
- [x] **A3.2 Data fixes** from the society's answers: names, the two author pairs, Yajurveda 25/47 and 25/48, the anthology rows. Also the items L saw in the society's file (#236), listed in the phase log. Since D-70 (#283 point 1) the society's rule stands in for its answers: what a source confirms is corrected, what cannot be corrected is not used. Under it: D-72's font glyphs, and the Atharvaveda block's details from Pt. Jaydev Sharma's bhashya.
- [x] **A3.3 Display names and the approved work list** applied. Falls away: the society answers no data question (D-70, #79 closed), so the display names and the work list stay as built.
- [x] **A3.4 Freeze the library as version 1.** Dump, snapshot, and a line in `docs/VERSIONS.md`. After A3.2.

## Paid runs

| Run | Limit |
|---|---|
| Sets pilot | $2 |
| Sets bulk | $95 |
| Topic list | $10 |
| Cards pilot | $5 |
| Cards bulk | $170 |
| Translation sample | $3 |

Every run prints its estimate first and waits for a yes. Send B a HEADS-UP before a paid run, because every tab on the laptop draws on one daily cap.

## Kickoff prompt

For manual mode only. In phase mode the lead tab's prompt from `docs/PHASE_PROMPT.md` replaces it. In manual mode, paste this at the start of every new conversation in the tab named `A`. Close the old conversation first, then name the new one with `/rename A`.

```text
You are session A, Library and knowledge. You run in the Claude Code tab named A on the
Data laptop. Session B (Search) works in this same folder at the same time, in the tab
named B.

1. Read CLAUDE.md, docs/WORKFLOW.md, docs/ARCHITECTURE.md sections 4 and 5,
   docs/DATA_SCOPE.md and docs/tracks/A-library.md.
2. Run "uv run poe doctor" and "uv run poe status". The laptop must be data and the
   branch must be data. If not, stop and tell me. Files listed under another session
   are that session's work in progress. Leave them alone.
3. List the sessions you can message. Tell me the name you answer to, which must be A,
   and find the session named B in this same folder. If a name is wrong or B is missing,
   tell me (SETUP.md part 6 has the fix) and carry on. Message B only when
   docs/WORKFLOW.md section 6 says so. A HELLO is sent only in the task "Session ready".
4. Run "gh issue list --label to-a --state open" and tell me what the issues ask.
5. Take the first unticked task in docs/tracks/A-library.md and follow the task loop in
   docs/WORKFLOW.md section 4. Read the legacy files the task names before you write
   anything. Show me your plan and wait for my yes.
```

## Phase log

### Phase 1

- **A1.1 plan.** Migration `0002_lib_tables.py`, written by hand from the A0.3 draft in `src/vedic/db/lib_tables.py`. Migration turn #21. Prove it on an empty scratch database (`VEDIC_PG_DB=vedic_scratch`), then apply it to the local `vedic` database after a HEADS-UP to B.
- **A1.1 result.** On an empty `vedic_scratch`, `uv run poe migrate` ran 0001 and 0002 and built the seven tables. `tests/integration/db/test_lib_migration.py` (marked `data`) passes there: the tables, columns, types, nullability and every constraint and index name match the module, the group link is deferred, the issue key treats empty parts as equal, and bad invented rows are refused. Saved as 62cae3c and applied to the local `vedic` database after B's answer; the tests pass there too. `uv run poe check` is green. The downgrade was not run: every `alembic` command typed by hand asks a person. It reached `main` in #26, and turn #21 is closed, with #9.
- **A1.2 plan.** `uv run vedic lib ingest` (`vedic.library.ingest`, `vedic.db.lib_write`): every row of every work becomes a record, in every language. A stored row that has not changed is left alone, its `ingest_run_id` too, so a second run writes nothing. Occurrence numbers and the three record flags come with it, because the record IDs need them. The issue rows, twins and series stay for A1.3.
- **A1.2 result.** Run 9 loaded 20,380 mantras, 107 works and 208,521 records in 416 seconds. Run 10 over the same export changed 0 rows in all three, in 208 seconds. Record flags: `no_single_mantra` 613 (515 + 95 + 3, as `DATA_SCOPE.md` says), `repeated_reference` 80 (the second and later rows of a repeated reference that names one mantra), `filler_only` 56. `tests/integration/library/test_ingest_data.py` (marked `data`) checks the counts and that run 10 changed nothing. For A1.3: `DATA_SCOPE.md` counts 116 filler-only rows and 205 rows of repeated references; the issue rows will follow C2's rules for those, which count differently from the record flags.
- **A1.3 plan.** Port C2's issue rules (`legacy/c2/C/data_issues.py`) into the ingest, with filler-only rows as a seventh kind. Twins and the series as explicit lines in `config/tables.yaml`, checked by the column map's model. Read functions for C (#30): `works_by_ids`, `mantras_by_ids`.
- **A1.3 result.** Run 43 wrote 877 issue rows: 515 unclear Veda, 95 missing, 3 unreadable, 205 repeated references, 1 cut cell, 2 Yajurveda rows (821, C2's count) and 56 filler-only rows. Every record with no mantra has its issue row. The nine Sanskrit works point to a Hindi twin; the five Hindi Rigveda works form the series `rigveda-hindi` and cover 10,548 mantras with text. `tests/integration/library/test_issues_data.py` checks all of it. Run 11 before it failed when the local Postgres restarted itself at 12:43 UTC (a server process exited with code 2; not memory, not disk); it rolled back, and is marked failed.
- **A1.4 plan.** The ingest also writes `lib.sections` (a column's place in the record text cannot be found again from the text). `uv run vedic lib passages` cuts each record that names one mantra and has text, with A0.2's cutter, and replaces a record's passages only when they changed. `passages_by_ids` for C (#30).
- **A1.4 result.** Ingest run 44 changed nothing in mantras, works, records, 453,782 sections and 877 issues. The first `vedic lib passages` cut 378,653 passages from 207,758 records, 300,822 of them searched; the second changed 0 records and removed 0 passages, so every ID stayed. `tests/integration/library/test_passages_db_data.py` checks that every passage is its record's text at the stored place, that only records with one mantra and text have passages, and that cutting again gives exactly the stored IDs.
- **A1.5 plan.** Same-text groups are `mantras.group_id`, set by the ingest. Read functions over the structure in `vedic.db.lib_read`: `same_text_mantras`, `neighbours` (same Veda and every reference part but the last), `works_for_mantra` (C2.5, #30) and `coverage_by_work`.
- **A1.5 result.** 2,755 mantras sit in a same-text group, as C2 found; 1,986 of them share their text with a mantra in another Veda. Every group is named by its first mantra in Veda order. 106 works comment on at least one mantra; the excluded test work comments on none. `tests/integration/library/test_structure_data.py` checks all of it.
- **A1.6 plan.** `vedic lib build --scope full|mini` (ingest, passages, fingerprint) and `vedic lib fingerprint --scope full|mini`. The mini list is `mini_library` in `config/tables.yaml`; the ingest marks `mantras.in_mini` from it, and a mini build stores only the records of those mantras in searched works. A mini fingerprint is the searched passages of the mini mantras, so a mini build and a full build print the same line.
- **A1.6 result, parked on #34.** The commands work: `vedic lib fingerprint --scope full` prints `full library: 378,653 passages, fingerprint 400e47a70f496f0de2ab`; a mini build refuses while the list is empty. The list of the 1,012 mantras is not on this laptop and C2's selection needs the bge-m3 tokenizer, which the project does not install, so it is asked of D on #34. The "done when" (D builds the mini library on the Answer laptop and its fingerprint equals ours) waits for that list.
- **A1.7 plan.** Port C2's generator and its checks (`legacy/c2/D/gen.py`, `filters.py`, `terms.py`, `dutil.py`) to the gateway's batch interface as `vedic gen sets`, with the `--max-usd` contract of rule 4. Prompt `prompts/sets/v1.md` (C2's text) and its `schema.json`. Each set carries `quote_ok`, `terms_ok` and `search_ok`.
- **A1.7 result, parked on #38.** The code is saved (bc14c0f) and tested in replay without a paid call. `--max-usd 0` on the real library: the 2,000-passage pilot is about 2.35 million tokens in and 0.85 million out, $0.33 at the batch price (worst case held by the gateway $8.52); every searched passage, 300,822, is $49.36 (worst case $1,280.90). Parked: the pilot (the budget is 0), the bulk run (the lead's yes after the pilot, and the daily-cap question in #38), the table `kb.qa_sets` (the migration turn is session D's, #32; sets are kept as JSON lines under `../vedic-local/work/knowledge/sets/` until then), and `search_ok` (#12). The prompt is up for session C's review on #37.
- **For B1.5 (B's NEED):** `searched_passages_for_mantras`, `searched_passages` (batches) and `mantras_for_lookup`, with scope `mini` or `full`, in `vedic.db.lib_read` (3e87af8).
- **A1.6 taken up again** (#34 answered; #31 holds only the next phase, and A1.6 is a phase 1 task). Session D rebuilt the 1,012 IDs from C2's order rule (`verse_order` in `legacy/c2/common/chunk.py`: a seeded hash rank within each Veda, the Vedas interleaved by share, the first 1,012). Session A recomputed the rule from our own tables: the eligible mantras, those with a Hindi, Sanskrit or English passage, are all 20,380, and the first 1,012 equal D's list in the same order. All 360 mantras of `evals/sets/regression360.jsonl` are inside, the last at position 1,011. By Veda: rig 524, atharva 297, yajur 98, sama 93.
- **A1.6 result.** `mini_library` in `config/tables.yaml` (4c041d2, saved by name), and `vedic.library.mini` with the rule, its unit tests and `tests/integration/library/test_mini_data.py` (d71d320). Both reached `main` in #48 (a39fcae).
  - A mini build from an empty `vedic_scratch` took 300 seconds and printed `mini library: 14,759 passages, fingerprint 3cdab736474766c0f165`. The scratch rows were removed afterwards.
  - The same build on the shared `vedic` database (run 45, 392 seconds) marked the 1,012 mantras, changed nothing else, and printed the same line. Run 46 changed nothing. The full fingerprint is unchanged: `full library: 378,653 passages, fingerprint 400e47a70f496f0de2ab`.
  - `test_ingest_data.py` still expected the three counts of A1.2 as the latest run's; the run counts gained sections and issues in A1.4, so it had been red since. It now expects exactly a full or a mini build's counts.
  - The box stays open: the "done when" needs session D's build on the Answer laptop (D1.8), from merged code, in under ten minutes and with the same line. Asked on #34.
- **A1.6 ticked.** Session D's D1.8 on #34: after the sync with a39fcae, `uv run vedic lib build --scope mini` took 85 seconds on the Answer laptop and printed exactly `mini library: 14,759 passages, fingerprint 3cdab736474766c0f165`.
  - D's database already held the full library. A build from an empty database was timed here: 300 seconds.
  - D's mini keyword indexes match B's numbers. #34 is closed.

### Phase 2

- **Start.** `PHASE-START 2` from B after #55 lifted the hold #31. The budget is 0. A1.7 stays parked on #38. The #37 change to `SetsOutput` is made in this phase, before the pilot.
- **A2.0 plan.** C proposed the shape on #57 and A took it; B asked for `typed`, the words of the question that matched. Pure rules in `vedic.library.lists`, the read and an in-memory index per process and scope in `vedic.db.lib_read`.
  - Names come from the deity, seer and metre cells, split at commas and semicolons.
  - Every name and every run of words in the question gets a loose key: Devanagari to IAST, diacritics and spaces dropped, common Roman spellings folded, the case ending cut. The longest key found in the question wins. A key under three letters matches only its exact Devanagari form.
  - A word is a pada form, split at the dandas, keyed without accents and the avagraha mark.
- **A2.0 first result.** `vedic.library.lists` and `mantras_listed`, with 23 unit tests on invented names. On the full library (`tests/integration/library/test_lists_data.py`): every stored name of every kind finds every mantra that carries it, except one deity name that is also a Hindi question word, and every one of 51,723 pada forms finds its mantras. Questions that name nobody find nothing. The index takes 4 to 8 seconds once per process (0.1 s for the mini library); a lookup takes a few milliseconds.
  - Found while testing: Hindi question words share a key with rare names, so `QUESTION_WORDS` stops them, and a name typed exactly in Devanagari ranks first.
  - Brackets inside a cell, seer names of up to nine words, and stray punctuation in pada forms are handled.
  - Answered #62 for L: the shifted seer, deity and metre cells of 663 Atharvaveda mantras are in the export, not in the loader. Parked as #63.
  - Reached `main` in #71 (6dd45f2).
- **A2.0 second result: D-58 and D-59.** The lead answered #63 (D-59) and the metre question on #57 (D-58). C's changed shape was agreed on #57.
  - `mantras_listed` returns `list[MantraListRow]`, empty when no name is found.
  - A main metre gives its family, one row per stored name: the main metre first, then the most mantras. A main metre is a key that holds no other metre key, by the lead's rule. On the full library: 40 main metres. The most common metre's family has 103 stored names. The lead keeps the rule for the qualifier words that also stand alone (#57, 30 Nov).
  - `vedic.library.shifted` finds the shifted mantras by code. A value belongs to the column it is most often in, if seen three times. A mantra is shifted when its deity cell holds a metre or its metre cell holds a seer. That gives exactly #62's 663 (kands 14 to 19: 88, 220, 42, 30, 282, 1).
  - The ingest records them as `data_issues` of kind `shifted_details`. The list index leaves out their seer, deity and metre cells, computed from the cells, so no rebuild is needed for the lists. No shifted mantra is in any name list.
  - #10 is closed: the paid limits stay, and A1.3's kind-by-kind match stands.
- **#37 closed.** `SetsOutput` carries a comment instead of a docstring, so the schema sent to the model has no `description` (62864e7).
- **#65 (D's exact-v0) answered.** The accented Yajurveda text is written in another spelling than the plain text in 1,819 of 1,976 mantras, and in another reading in 1,033. `mantra_key` stays, because the same-text groups rest on it. `LookupMantraRow` carries `text_accented` for B's exact index (87eb3e0).
- **#74 point 6.** The list of questions for the society is section 8 of `docs/DATA_SCOPE.md`, with the 663 rows (89c82bf). The lead is told on #79.
- **D-59 in the database.** The first ingest with 7ea4772's code failed and rolled back: the check on `data_issues.kind` did not allow the new kind. Migration 0004 (turn #82, 21ca034) adds it. It was tried on `vedic_scratch` and applied to the shared database after B's OK. Ingest run 60 then added exactly the 663 `shifted_details` rows and changed nothing else.
- **#78 (exact-v0 lists through C's route).** All of A's misses now pass (294da63):
  - a visarga typed as `h` inside a name of several words;
  - a name joined to "devata" typed in Roman;
  - a pada form asked without the visarga that the export writes as a colon;
  - Hindi question words that are also pada forms now rank last.
- **The sets pilot (A1.7).** The Data laptop's budget was open (#75), so A sent the pilot after the `--max-usd 0` estimate and a HEADS-UP to B: batch `msgbatch_01TnxwDCqSowtv7radSaDeRB`, 2,000 passages, $0.33 estimate, ceiling $1, 19:18 UTC.
  - Minutes later the lead's D-60 (#83) stopped every paid run on this laptop. The gateway cannot cancel a batch, so this one runs to its end once. Reported on #83.
  - A fetches it at `--max-usd 0`: a run with nothing to send now fetches and cannot spend.
  - From now on A1.7's bulk run and A2.4's cards go to session D by `to-d` issues, after the code has landed.
- **A1.7 pilot result (#38).** Fetched at `--max-usd 0`.
  - Real cost $0.6934; the estimate was $0.3296.
  - 2,000 of 2,000 replies ended normally; the longest was 4,021 characters.
  - 10,399 sets: quote check 0.990, term check 0.965, both 0.956.
  - The output assumption was 2.7 times too low and is corrected (b620a45).
  - The bulk estimate is now $102.54 for 298,822 passages, above the $95 limit.
  - Parked on #38 for the lead's yes and the `max_tokens` question. Then a `to-d` issue for session D, and a person copies the pilot's files to the Answer laptop so they are not paid for again.
  - The landing is parked on #86. Session A's run of D's `exact-build` rewrote D's references file with CRLF endings, and only a person may restore it. Session A does not run D's commands that write into the repo again.
- **A2.0 ticked.** On `main` in #94 (142b142), with D-58, D-59 and the #78 fixes. Migration 0004 is on `main`, and turn #82 is closed. Session C was told on #96.
- **The lead on #38 and #79 (30 Nov).**
  - The full sets run waits for the comparison without thinking (#92, session D).
  - The mini library's sets are approved at about $5 and go to session D after #92. The sets command's new `--scope mini` estimates 14,656 passages still to send, $5.03.
  - The Yajurveda accented-column question is row 2 of DATA_SCOPE section 8 (1264f95).
- **#91 (C):** `sentence_spans` keeps C2's rule. A change would move passage IDs, fingerprints and indexes on both laptops. C's writer handles titles itself.
- **D on #38:** the pilot's exact usage, read again at no cost. Largest reply 3,366 output tokens, thinking included; 95th percentile 2,304; 2,460,392 in all. `max_tokens` stays 8,000 until the lead decides after #92.
- **A2.1 result.** `kb.pada_words` holds every word of every mantra from its pada text, with its position, the form as stored and a search key (`search_key` of the form without accents and avagraha).
  - Migration 0005 (turn #98, 2eaf643) creates `pada_words`, `word_meanings` (A2.2) and `qa_sets` (A1.7). It was tried on `vedic_scratch`, where `tests/integration/db/test_kb_migration.py` compares the tables with `vedic.db.kb_tables`, and applied to the shared database after B's OK.
  - `vedic lib words`: 327,571 words of 20,375 mantras (5 have no pada text). A second run changed nothing.
  - `tests/integration/library/test_words_data.py` checks every mantra. `vedic lib build` now builds the words too, after the passages.
- **A2.2 result, parked on #105.** `vedic.knowledge.dictionary` parses word and meaning pairs by rules, one profile per work and column, in three formats: (word) = meaning, (word) meaning, and word-meaning with the meaning in another script.
  - `vedic lib meanings` built `kb.word_meanings` for the five largest word-meaning columns: 415,404 entries. Every meaning is the record's own text, by its place.
  - Share of words that are a pada form of their mantra: harisharan-rig 0.778, harisharan-atharva 0.624, dayalmuni-rig-gu 0.846, harisharan-yajur 0.766, dayanand-rig-hi 0.904.
  - `vedic lib meanings-sample` wrote five sheets of 300 entries to `../vedic-local/reports/a/dictionary/`. A person's marks wait for the lead (#105). X5.1 takes the next seven works (#103).
- **#99 (X):** runs of records with the same text, nearly all inside one hymn (1,065 records in Harisharan's Atharvaveda commentary, 482 in Jaydev Sharma's), and the rig/5/73 deity cells (stored as the export has them). The facts are on #99, parked for the lead on #104 as possible rows 3 and 4 of the society list.
- **Rule 1, found by B on #106.** The docstring of `vedic.knowledge.dictionary` quoted the opening words of a mantra in its format examples, and A's own dictionary test held a phrase from a commentary cell. Both are now invented syllables (00abfc1, ef87c23). The earlier commit stays in the history, which no session rewrites.
- **A2.3 plan and code (1bf356c).** The command `vedic gen topics` sends one Opus call (role `topic_list`) with a sample of the subject lines: the 1,500 most frequent distinct lines and 1,500 more in a fixed random order, each with its count. 85,683 records carry a subject line.
  - The draft is kept by a hash of its input, prompt and model (rule 10), so a second run pays nothing.
  - It writes the labels to `config/taxonomy/v1-draft.yaml` and a sheet for the scholars to `../vedic-local/reports/a/topics/`. Code checks the draft: 300 to 500 topics, unique IDs, parents in the list, at most three levels, no empty label.
  - Estimate at `--max-usd 0`: about 80,000 tokens in and 40,000 out, $1.12, one call and not a batch.
  - Next: C reviews the prompt `topic_list/v1` (`to-c`), then session D runs it (D-60, `to-d`) and saves the draft as guest work for A. The scholars' edits wait for a person.
- **A2.3 handed to D (#109).** C gave OK for `topic_list/v1` on #108. Its two suggestions are in v1, which no run has used yet: Sanskrit terms kept in `label_hi`, and the level 1 areas covering the subject lines' main mass. The estimate now counts 60,000 output tokens: $1.52.
  - D sets `max_tokens` for the role `topic_list` before the run (C's point; `config/models.yaml` is D's), runs it from `main`, and saves `config/taxonomy/v1-draft.yaml` as guest work for A.
  - Then the scholars edit the sheet, which waits for a person.
- **A2.4 code (cc7d5c9).** `vedic gen cards`: one batch request per mantra with the topic list, the mantra and its numbered searched passages. The card has a gist in Hindi and English, at most 8 points each with a quote and a passage number, key terms and at most 5 topic IDs.
  - Code maps the numbers to passage IDs, checks every quote word for word in its passage, and keeps only topics of the list. A card passes when all quotes are found and all topics are known (the "done when").
  - Cards are kept under `../vedic-local/work/knowledge/cards/` until a `kb.cards` table exists. The command refuses until a topic list version exists.
  - The prompt `cards/v1` is with C for review (#110). The 500-mantra pilot follows the topic list (#109), through D.
- **Phase 2: every task ticked or parked.**
  - A2.5 needs the cards, which need the topic list (#109).
  - A2.6 has five of its six functions, used by B's pool with no SQL of B's own. `mantras_for_topics` needs the topic tags (A2.5).
  - A2.7 waits for C's choice of who writes `prompts/translations` (#111).
  - A2.8 waits for a fresh export (#112).
- **A2.6 started.** `commentaries_for`, `twin_passages` and `series_for` in `vedic.db.lib_read`, for B's pool (B2.3) and C. `tests/integration/library/test_graph_data.py` checks them on the full library. `same_text_mantras` and `coverage_by_work` exist since A1.5. `mantras_for_topics` waits for the topics (A2.3 to A2.5).

### Phase 3

- **Start, right after phase 2 (30 Nov).** No task can move yet:
  - A3.1 runs the deep path on the server with session C, and the server waits for a machine (#46).
  - A3.2 and A3.3 apply the society's answers. The list of questions (DATA_SCOPE section 8) waits to be sent (#79).
  - A3.4 freezes the library after those fixes.
- Session A meanwhile answers the bus and cross-checks, and follows the runs handed to session D: #92 (sets without thinking), #109 (the topic list), and the mini library's sets after #92.

- **After PHASE-DONE 2 (30 Nov), on the bus:**
  - #92 is done by D. On #38 A set it beside the pilot's same 300 passages: without thinking, 42 % less cost and 26 % fewer good sets (3.79 against 5.11 a passage). The bulk would be about $60 against $102.5, and the mini library's sets $2.9 against $5.0. The lead names the setting for the mini step.
  - #118 (C): metre names in their sandhi spellings are one name (nicṛt/nicṛd, virāṭ/virāḍ, bhurik/bhurig, svarāṭ/svarāḍ), metre keys only. This joins 56 pairs of spellings and nothing else. On `main` in #119.
  - A2.7 code (ad658f2): `vedic gen translations` on C's prompt `translations/v1` (#111). It waits for the role `translations` in D's `config/models.yaml` and C's prompt on `main`.
  - #110: C gave OK for `cards/v1` for the pilot. C's cost point: the topic list in each request is not cached, about 12,500 tokens per request, which is about $6 for the pilot and $255 for all mantras. Asked of D's gateway on #121, before the cards pilot.
  - #103 (X): six more dictionary profiles (X5.1). A second column of one work needs `profile` in the key of `kb.word_meanings`: migration 0006 (turn #123), tried on `vedic_scratch` and applied here.
  - `vedic lib` commands no longer print the rows on a database error (419917d).

- **Landings #130 and the next (30 Nov):**
  - #128, the commit check for library text: `config/tables.yaml` line 1076 is a column header (a label and the speaker's name), not text. The Data laptop's index is built (B).
  - X5.1 (#103): all seven of X's profiles hold up on the full library: almost every cell gives entries, and 0.62 to 0.92 of the words are pada forms. Subodh's two columns give about 24 entries a cell and the lowest share, so their sheets get the closest marking (#105). X's cef5c6b also lifted the one-work-per-profile test.
  - #121, A2.4: f19f6a7. The topic list goes as the gateway's shared text, cached with the prompt file, and each card's key holds its hash.
    - The estimate takes 30 % cache reads, the low end of the batch range, and prints the figure with none.
    - The pricing page (30 Nov) says the batch discount covers cache reads and writes. D's `cost.py` counts them in full, twice the bill, which is told to D on #121. The pilot's cache share is read from the token counts.
  - #109, A2.3: D's topic list draft has 392 topics, for $1.40. The commit check refused four Hindi labels that match the library by chance. A chose that D rewords them as guest work, with the same IDs, and marks them in the scholars' sheet. A2.3 then waits for the scholars' edits, and A2.4's pilot for D's run.
- **After the sync of #134 (30 Nov):**
  - A2.7: the role `translations` is on `main`. At `--max-usd 0`, the pilot of 200 passages is estimated at $0.0176 and the whole mini library at $1.36 (14,759 passages; $23.27 if every reply used `max_tokens`). Both are handed to D on #138, the pilot first. E7 itself is B's (B2.6, #111).
  - #136 (C): which stored form of a mantra a reader sees above an answer is a question about the material, so it is parked for the lead on #137, with the counts. Every Veda stores `text`, `text_accented` and `pada`. The Yajurveda's accented reading is with the society (#79).
  - #135: `subodh-rig-mds` is read (numbers on #105). A needs no new role.
- **The topic draft and the cards (30 Nov):**
  - #109: D saved `config/taxonomy/v1-draft.yaml` (a19fce8, on `answer`) with the four labels reworded. A checked it with `topics.problems`: 392 topics on three levels (19, 246, 127), no problem, all NFC, no repeated label. A2.3 waits for the scholars' edits.
  - A2.4 estimate on the real library and the draft, read only, Sonnet 5.5 in batch, cache discount included. The pilot of 200 mantras is $4.08; 500 would be $10.31, above the pilot's $5 limit. The mini library is $13 to $25. All 20,380 mantras are $265 to $498 by cache share. Output at 1,500 tokens a card is $153, the mantras' own text $75, and the prompt with the topic list $14 (all cached) to $270 (none).
  - The pilot of 200 is handed to D on #140, on `--topics v1-draft`.
  - The bulk does not fit its $170 limit even fully cached, so it is put to the lead on #139: the mini library first for E3 (A's suggestion), a cheaper model, a smaller card, or a higher limit.
- **Landing #145 (30 Nov):**
  - #78, exact-v0 metre (D): bf7f82b. A main metre's family also holds the names where sandhi joins it to the word before: a + u gives o, an a after o or e is elided, and t + ś gives cch. The main metres go from 39 to 28. uṣṇik gains 22 names (888 to 937 mantras), śakvarī 4, anuṣṭup 2 and aṣṭi 1. Names that misspell the main metre itself stay outside, as A does not guess them. The anusvara and the class nasal stay folded, as with #118, and D folds them too.
  - #138, A2.7: D's translation pilot cost $0.0127 against $0.0176. The mean output is 187 tokens, no reply failed the schema, and 199 of 200 have every language. The mini library is sent in four batches, $1.34 (phase budget). A2.7 is ticked when D posts their numbers.
  - #140, A2.4: the pilot's 200 mantras all lie in the mini library. They count toward a mini library run only on the same topic list (`v1-draft`), because the key holds the list's hash.
- **The cards pilot (D on #140, 30 Nov), and landing #157:**
  - 200 mantras for $2.41, against the estimate of $4.08. 199 of 200 requests read the cache, and 72 % of prompt tokens. The output is 1,493 tokens a card on average (the estimate took 1,500). No reply failed, and 185 of 200 cards pass both checks.
  - At the pilot's cost a card, the rest of the mini library is about $9.80 and every mantra about $245, still above the $170 limit. Put to the lead on #139, with A's suggestion (the rest of the mini library, then E3) and the lead's reading of 20 cards.
  - 41e2535: `cards.exact_points` gives search only the points whose quote is exact. Unknown topics were already kept apart. The estimate's cache share is now 0.90, from the pilot.
  - A asked D on #140 what the 10 point failures and 5 unknown topics are, before any larger run.
- **A2.7 ticked (30 Nov):** D translated the whole mini library on #138. 14,759 passages cost $1.0045 in all, against the $3 limit. No reply failed, and 14,721 (99.74 %) have every language asked for. B's E7 then dropped the search-only translations: cross-language recall rose by 0.005, below the 0.03 bar (#150). So the 38 passages that lack one language are not sent again. #138 is closed.
- **`docs/RUNBOOK.md` section 15 (7dada26, on `main` in #187, #186):** A's part of the handover runbook. It covers:
  - rebuilding the library and its fingerprint;
  - the kinds of `data_issues` and the 663 rows left out of the lists;
  - the list checks;
  - the dictionary and its marking;
  - the paid layers (topics, sets, cards) with the costs seen on 30 Nov;
  - a table for when something looks wrong.

  B's section 14 holds the index rebuild after `vedic lib build`. A's open questions for the lead are listed on #182.
- **#78, exact-v0 after bf7f82b:** D now draws the metre items with A's `metre_fold`, `name_key` and `metre_families`, and the metre row is 1.000. Reference 1.000, pasted 0.998, deity 1.000, seer 1.000, word 0.978; the four word misses are C's.

- **#193 and landings #196 and the next (30 Nov to 1 Dec):**
  - A cross-checked B's 6a6c246 on #196: JSONL rows split on a line feed only, because `splitlines()` also cuts at U+2028, U+2029 and U+0085, which JSON leaves raw. A's `done_keys` already reads by line feed. A's `tests/unit/library/test_mini.py` read the regression set with `splitlines()` and now splits on `"\n"` (442998f).
  - A2.6 on 1 Dec: `src/vedic/search` and `src/vedic/answer` still hold no SQL of their own over A's tables; they read through `vedic.db.lib_read`. Only `mantras_for_topics` is left, after the topic tags (A2.5).
  - The bus items #198 to #212 (the Answer laptop's lead tab) hold nothing for A.
- **#224, D-59 (1 Dec):** the lead's file for the society finds no numbering offset, and one column order explains 659 of the 663. A checked its point 3 on the full library, read only:
  - with each name's home column counted outside Atharvaveda kands 14 to 19, the rule flags 724, with nothing outside the block;
  - 52 rows of the block stay unflagged, and a third sign would flag 162 rows outside it, so A does not add one.
  - Choices for the lead on #224: D-59 as it is (663), homes counted outside the block (724), or the whole block by reference (775, and 776 with 19/71/1, which L advises keeping out until the society answers). The choice is before the lead in L's tab; L writes the answer on #224. A changes nothing until then.
  - **The lead chose (c) on 1 Dec: D-66.** The block of Excel rows 3793 to 4567 is exactly Atharvaveda kands 14 to 18 (775 mantras, one run in file order). `vedic.library.shifted` now leaves out every mantra of those kands and 19/71/1, 776 in all, by reference. D-59's name rule is kept as `name_signs`, and a data test asserts that it flags nothing outside the 776; today it flags the same 663. `data_issues` goes from 1,540 to 1,653 rows. A wrote D-66 in `docs/DECISIONS.md`, rewrote question 1 of `docs/DATA_SCOPE.md` section 8, and updated `docs/RUNBOOK.md` section 15.
  - A ran `poe mine A`, not `poe check`, before saving, and two of D's tests in `tests/unit/evals/test_exact.py` failed at B's landing: an invented `atharva/15/1/1/1` now falls in the block. A gave D a one-line fix on #225, and D's fix reached `main` first. D-66 is on `main` as 73eef46 (#227), and #224 is closed. From now on A runs `poe check` before saving a change that other sessions' tests read.
- **#236 (L, 1 Dec): #224's counts for the block's order corrected.** A second check by another tool, from the society's original files, gives each cell a role only where a test shows it for that cell. One order holds for 750 of the 775 (657 of the 663 and 93 of the 113), and 25 are set apart. D-66 does not change. A brought question 1 of `docs/DATA_SCOPE.md` section 8 and D-66's reason in `docs/DECISIONS.md` into line (03224cb). Nothing in code.
  - For A3.2, L lists more of the society's file on #236: 18 paryay-0 references in the whole Atharvaveda file (A0.3 knew them), a few cell spellings (15/17/8, 16/2/4, 15/6/9, 7/103/1, 7/104/1), empty cells outside the block (20/127 to 20/136, 11/3/2/32 to 49), and private-use characters.
  - **Private-use characters, counted by A on the full library (read only, code points and counts):** plain mantra text in 988 of 5,977 Atharvaveda mantras (L's figure), 1 Rigveda and 1 Samaveda; accented text also in 253 Yajurveda mantras; the pada text in 810 mantras over all four Vedas; 194 commentary passages, 136 of them in one Sanskrit commentary. These are font glyphs from U+E001 to U+F55F (the most common is U+F11E). Only A's name keys drop them (`vedic.library.lists`); stored and shown text keeps them, so a page shows them as boxes and a quote must match them. What each glyph stands for is a question for the society. A asked L on #237 whether it becomes one; A maps nothing on its own. #236 is answered and closed.
- **Landing #238 (B, 1 Dec):** A cross-checked B's 94c0207 and 7771589: OK, with two wording notes on part 3 of `pool-size.md`.
- **#140, A2.4 (2 Dec): D read the pilot's failures from `cards.jsonl`, without a paid call.**
  - **The 10 cards that fail `points_ok`** have one failing point each: 10 of 1,447 points (0.7 %). None is out of range: each names a passage of its own mantra, and the quote is a near miss in that passage, with a word or two changed or dropped. `exact_points` already leaves them out, and no prompt change is needed.
  - **The 5 unknown topics** are real IDs written without the leading zero (`t66` for `t066`). `card_row` now reads a short ID through `topic_id` before checking it against the list. The new reader `listed_topics` does the same for cards stored earlier. So the pilot's 5 cards need no new call, and 190 of 200 pass both checks. Anything else the model writes stays unknown.
  - With this, A2.4's "done when" holds for every point and topic that search reads. #140 is closed. A2.4 waits on the lead's reading of 20 cards and the choice of the next run (#139).
- **The reader for search (2 Dec, 602636b), at B's request for B2.1 and B2.2:**
  - Nothing yet carried sets or cards to search. `kb.qa_sets` had no loader, and there is no `kb.cards`.
  - B builds its indexes once, offline, so a reader is all it needs. `vedic.knowledge.for_search` gives `sets_for_search(scope)` and `cards_for_search(scope)` as frozen rows.
  - What comes out:
    - only sets whose quote and terms pass;
    - a card's exact points, and its topics in the list, named from the card's own list;
    - only the newest key of each passage or mantra in done.jsonl;
    - only passages still searched in the scope.
  - A card now records its topic list. The pilot's 200 are read as `v1-draft`.
  - The tables (b) stay A's to do later, behind the same interface.
  - Postgres and Qdrant were down on this laptop, so the real-data count waits for B's `poe up`.
- **Landings #251 and #254 (B, 2 Dec):** A cross-checked both: OK.
  - On #251, A found that B's commands printed `missing.filename`. A's reader raises `FileNotFoundError` with a message only, so the commands printed `None`.
  - B now prints the error itself (7e41794), and A's reader stays as it is. The fix is on `main` as 7d46327.
  - B2.1 and B2.2 now note D's injection filter (#168) before indexing.
- **Landing #259 (B, 2 Dec):** A cross-checked B's 3b2ee09: OK. Both embed commands now stop, with the reader's message, before any estimate. #257 (landing 49) was read and closed, with nothing to apply.
- **STOP (#262, the lead's decision, 2 Dec 16:45 IST): A stopped in no task.**
  - Every task of A's is parked:
    - A2.4 on #139;
    - A1.7 on #38;
    - A2.2 on #105;
    - A2.3, A2.5 and A2.6 on #109;
    - A2.8 on #112;
    - A3.1 on #46;
    - A3.2 to A3.4 on #79.
  - A's last step was the cross-check of landing #259.
  - Left undone: the read-only count of the search reader on this laptop's stores. It waits for Docker Desktop, and was not started.
  - A holds until the lead lifts the hold on #262, and takes up no fix.
- **During the hold (2 Dec), read only, on #262:** A read the fix commits in its folders: 515b93c and d8e33d9 (OK), b8a65ca (OK as built; A found that `ka` still took a word question's list and that the longest question word won, and proposed the two steps), and 50f2500 (the two steps, OK: Fix A's counts reproduced on the full library from the Excel files). ab51507 changes nothing that A calls.
- **The hold is lifted (L on #262, 2 Dec 19:23 UTC). The fixes are on `main` as 69ecc03 (#267); B synced on 3 Dec.**
  - **Cross-check:** `main` holds exactly d8e33d9, 515b93c, b8a65ca and 50f2500 in A's folders; the eight files equal 50f2500's. `poe mine A` passes: 400 passed.
  - **D-68 and D-69 read.** D-69 (8) keeps line 1076 of `config/tables.yaml`, so A's offer to match that column by a hash is dropped. #265 (what a deity or seer list holds) stays with the lead.
  - **4.6 is closed with a known limit (D-68, point 5):** a word that is itself a question word, asked as "w ka shabd ..." or "w naam ka shabd ...", gets the list of `ka`. Letting the particles stand between the word and the cue fixes those two phrasings but costs 3 of 25 in "kin mantron mein w shabd aata hai?", so it is not done.
  - **For A3.2's list of data issues:** one stored pada form is a visarga alone, in 4 mantras (counted on the full library). Its bare form has no letter to type, so no word question finds it.
  - **Four data tests of A's failed on the Answer laptop (L, #262), none from a fix.** A's answer, saved as 6154b77 (A1.2):
    - The three of `tests/integration/db` no longer depend on what the database holds: the migration test's invented mantras have IDs and order numbers that the library cannot hold (kand 99, order from 900,001), and the write tests read back only their own invented work. So they pass on the scratch database and on the real library alike, and they still write nothing.
    - The second-run test compares the last two runs only when both the export and the code commit match, and skips otherwise. A run on new code may change rows on purpose: run 3 for D-66 changed 776 data issues.
    - Postgres is down on this laptop, so the data tests could not run here. The Answer laptop's next data run shows them.
  - **A3.2's free guard:** `tests/unit/knowledge/test_quarantine.py` pins the rule of the 776 to `LEFT_OUT_KEY`. A changed block or a changed 19/71/1 under the same mark fails; the fix is a new mark in `shifted.py` and a new row in the test. It costs nothing to run.
  - **`docs/DATA_SCOPE.md`** (8f49be8): sections 5 and 8 row 1 say that D-66 also covers the cards and the sets (D-68, point 6).
  - **Landing #268 (B):** A cross-checked B's 57ab5f1, 17ae173 and 4bdb9d7. A found that a lost reply to the alias move deleted the build that was live, and B fixed it before the merge.
- **#271 (L, 3 Dec): the calls of `vedic gen` carry tags** (dfdc7dc), so `vedic ops spend` names their origin:
  - the tags are `gen-sets` (or `gen-sets-<experiment>`), `gen-cards-<topics>`, `gen-translations` and `gen-topics`;
  - the tag covers the submit and the fetch, where a batch's cost is logged;
  - six tests, each failing without the tag; `poe check` passed 2,441;
  - `docs/RUNBOOK.md` section 3 lists them, with B's embed tags, in one edit (492ef3b).
- **#270 (D, 3 Dec): A's data tests on the Answer laptop, at f0cd5e6: 17 passed, 1 skipped.** The three tests of `tests/integration/db` that failed before 6154b77 pass on the real library. The second-run test skips there, because no two runs used the same code.
  - A asked for no rebuild now.
  - **For A3.4, and for any ingest that A2.8 or A3.2 needs:** run the ingest twice on one commit, so that the second-run test reads a pair.
- **4 Dec: the lead's answers of 3 and 4 Dec (#283, D-70, D-71, D-72), carried out for A.**
  - **#283 point 5, a sets setting without thinking (A1.7):**
    - The sets command takes `--no-thinking` with `--experiment`. Its batches go with the role `sets_no_thinking`, which session D adds to `config/models.yaml`: the role `sets` with thinking off and nothing else changed.
    - The store records its role in `setting.json`, and a run with the other setting into it is refused (96d2746).
    - CI's narrow terminal wrapped rich's error box, so the refusals are plain lines with exit 2 (3b5e345, B on #293).
    - The `to-d` issue for the two mini runs, with their estimates at a ceiling of 0, is #292.
  - **Cross-checks:** B's landings #290 and #293.
  - **D-72 (#237), 387194b (A3.2):** the 30 known font glyphs become standard characters at the build (`vedic.library.glyphs`).
    - The plain columns take them without accent marks. The accented columns and every commentary cell take them whole.
    - Five unread glyphs stay.
    - Counted on the full library:

      | What changes | Count |
      |---|---:|
      | Mantra cells, plain text | 989 |
      | Mantra cells, accented text | 1,245 |
      | Mantra cells, plain pada | 796 |
      | Mantra cells, accented pada | 114 |
      | Commentary records | 162 |
      | Mantra keys | 2 |
      | Same-text groups | 0 |

    - `poe check` passed 2,571.
    - For the landing: the Answer laptop runs the library build twice on one commit, and B rebuilds its keyword and exact indexes.
  - **B on 387194b: U+1CE1, which the map writes in the accented columns, is a spacing mark (Mc), so `mantra_key` kept it.**
    - Pasted pada missed its key: 289 of 810 found in B's data test.
    - Fix: `is_vedic_accent` names U+1CE1 (a3ebff2; `poe check` passed 2,580).
    - The plain text holds none, so the same-text groups stay at 2,755.
    - The accented key now equals the plain key for 18,561 mantras, up from 17,927.
  - **#265 (D-71 point 11), 9a7ed11 (A2.0): a deity's or a seer's list is one row per stored form,** each with only its own mantras. `poe check` passed 2,579.
    - The form the question named comes first; then the most mantras first. A seer's full name found by its first word is a row of its own.
    - Measured on the full library, from the Excel files: every stored deity and seer name typed exactly gets a first row of exactly its own form. None is missed, none is wider, and no left-out mantra is listed.
    - Rows per list:
      - deity: 886 one row, 98 two, 19 three;
      - seer: 705 one row, 114 two, 20 three, 51 four or more.
    - Metres and words are unchanged.
  - **#105 (A2.2):** A's answer on what "right" means for a pair.
    - 95 % on 300 pairs by a second reader accepts a profile for the prototype. It is recorded as "second model", or as "Claude, the lead tab".
    - subodh-rig-hi (98.3 %) and subodh-rig-mds (97.3 %) are accepted on the lead tab's marks.
    - **The cutter's three faults, 587e35e:** an option `rules="subodh"` of the two Subodh profiles only.
      - Counted first on every profile: curly-bracketed words occur only in Subodh's columns. The comma-then-bracket shape is common elsewhere (3,028 in harisharan-rig), where it may be right.
      - The sheets rebuilt from the Excel files in the sampler's order: the rows that change are exactly the 12 marked wrong, and no pair marked right changes.
      - Pairs: hi 74,810 become 75,291; mds 73,515 become 74,386.
  - **#283 point 1 (A3.2), read only:** Pt. Jaydev Sharma's bhashya gives its details once per sukta.
    - By position it fits the order found in #224, not the headers: of 760, seer 448 against 14, deity 290 against 149, metre 161 against 0.
    - All three fields are confirmed for only 43 mantras, so the correction goes field by field.
    - The plan is posted on #283: a table `lib.detail_corrections` beside the given cells, a migration in its turn, and the lists only (cards and sets unchanged).
    - The accented Yajurveda column reaches a reader nowhere but the mantra line, which shows plain text for the Yajurveda.
    - `docs/DATA_SCOPE.md` section 8 has the society's answer (f7fa59e, HEADS-UP to B first). #79 and #104 are closed.
    - Next in A3.2: the matcher and the table `lib.detail_corrections`. The migration waits for its turn.
  - **#283 point 1, done in 373a9e9 (A3.2), with no table and no migration:**
    - `vedic.library.corrections` works the corrections out from the stored rows when the lists are built, and names the record that confirms each one.
    - A left-out mantra's seer, deity or metre field goes back into its list where Pt. Jaydev Sharma's bhashya confirms it in its place, field by field. The value is the society's own cell, moved to its field.
    - On the full library: seer 449, deity 280, metre 161, pinned in a data test. Every corrected field is listed, and no uncorrected one is.
    - Cards and sets are unchanged.
    - Still to do: `docs/DATA_SCOPE.md` sections 5 and 8, a shared file, with a HEADS-UP to B first.
  - **#303 (D), 66a285e:** the quarantine data test fails only on a kept card of a left-out mantra that was stored without `details_left_out`. Cards written without the cells carry the flag and are kept, as ARCHITECTURE 4.5 intends. The commit's prefix "A4.5" names no task; the work belongs to A3.2's guard.
  - **#306 (C), 0faebfd (A2.0): a visarga typed as h inside a Roman word now finds its name.** The question's key without that h is tried last, so a name with an h of its own is found first, and no two stored names fall together. Measured on the full library, from the Excel files, with every stored name typed in plain Roman and h for each visarga:
    - names missed before and found now: deity 4, seer 7, metre 8 of 9;
    - no other name's result changes.
  - **#105 (A2.2): the cutter's standard rules, from the lead tab's marks of 4 Dec** (7226530). They apply to every profile but Subodh's two.
    - A meaning ends at its sentence's danda, at a vocative's exclamation mark, at a verse mark with its number, and in the Marathi and Gujarati columns at a full stop. It ends there only when more words or a number follow, and never inside brackets.
    - In `paren`, a comma bracket is one word when one of its words is a pada form of the mantra; otherwise it is an explanation inside the meaning.
    - A word may hold a joiner. With an equals sign, a bracket word may hold a hyphen.
    - In `dash`, the Devanagari words before one dash are one word, and a minus sign may stand for the dash.
    - B's point on #308 (3b025e4): after an exclamation mark, any glosses in square brackets that follow stay with the word.
    - Against every mark: no row marked right changes, and every row marked wrong that a sign decides is changed.
    - Still wrong: dayanand-rig-sa 138, and vedkumar-yajur-mr 108, 202 and 272.
    - Sample rows that change:

      | Sheet | Rows |
      |---|---:|
      | harisharan-rig | 58 |
      | harisharan-atharva | 69 |
      | dayalmuni-rig-gu | 58 |
      | harisharan-yajur | 95 |
      | dayanand-rig-hi | 21 |
      | dayanand-rig-sa | 15 |
      | harisharan-sama | 106 |
      | kshemkaran-atharva-hi | 5 |
      | vedkumar-yajur-mr | 38 |
      | dayalmuni-atharva-gu | 53 |

    - **The recut sheet the lead tab asked for (3b025e4):** `lib meanings-sample --recut` writes `<profile>-recut.csv` beside each old sheet. Each old row keeps its old place, and beside it are the new word and meaning and a state: same, changed, gone or not found. The old sheet is never written. Run steps are on #105.
    - **90da942:** a plain `meanings-sample` keeps every sheet that holds a mark. It reached `main` with #310 because it was pushed before the merge. B cross-checked it after the merge, found it OK, and said so on #310.
  - **Cross-checks:** B's landings #301 and #304. A raised two points on the bulk load (86feb8a) and one on a build reported red (e6c89fc), and B fixed all three before the merges. Landings #308 and #310 (c691f10) carried A's commits only.
  - **For the landings:** B merges only the head it reviewed, so a commit A pushes while a pull request is open goes to the next landing.
- **4 Dec, later: the rest of the lead's answers on #283, carried out for A.**
  - **The lead's stop (#312)** held every landing for a while and was then lifted. A saved nothing while it stood.
  - **d6adf60 (A3.2), landed in #313:** a seer or a deity is confirmed only as a name of its own in its place. In its run of the bhashya, every other word must be a stored name of the same kind outside the left-out mantras.
    - Deity 279 became 197: 80 of 18/4 stand beside one word that no stored name holds, and 2 of 14/1 stand across a comma of the bhashya. Seer and metre are unchanged.
    - `detail_corrections` takes the known words. D fixed its own call in `vedic.evals.exact` on the Answer laptop.
  - **e3452fe (A3.2, D-70), landed in #315:** an anthology row whose reference exists in two Vedas gets the mantra its own text names.
    - It does so by a whole quote of one of the two (15 rows), or by three words or more that only one of them has (109).
    - That is 124 of the 515: 97 in searched works, 3 of those on mini-library mantras.
    - The row keeps its ID, and its occurrence counts after the work's other records of that mantra, so no ID moves. Its `unclear_veda` issue names the mantra.
    - The other 391 stay out. Records with no single mantra: 613 became 489.
  - **c74bc53 (A2.2, #105), landed in #317:** the recut reads every place where the old word stands before its old meaning, keeps those an entry holds, and takes the entry nearest the old position.
    - Fed its own cut, every profile comes back `same`.
    - On this laptop's old sheets, the changed rows equal the span comparison: 58, 69, 58, 95 and 21.
  - **ed094db (A3.2), landed in #317:** the lead's yes on #283. The deities of 18/4/1 to 18/4/80 come back through `READ_BY_A_PERSON`, after a person read that part of the bhashya. Deity 197 became 277.
  - **1e7f158, landed in #319:** `docs/DATA_SCOPE.md` sections 5 and 8 and `docs/RUNBOOK.md` section 15 carry these counts. A sent B a HEADS-UP first.
  - **#105, L's step 2 (46cfa1e, A2.2), in B's landing at bd2139e:** harisharan-rig scored 299 of 300 and dayalmuni-rig-gu 296, both at the bar.
    - In the `dash` profiles, a word, a plus sign and a word before one dash are now one word. That is 432 entries of dayalmuni-rig-gu and 39 of dayalmuni-atharva-gu (L counted 431 and 38).
    - No other profile's spans move. In Subodh's two profiles, the key of a word joined by a plus splits at the plus.
    - Row 230's guard is not in. It would cut 505 groups, 161 of them on a word of the mantra's own text. L read 20 of them: 19 are right as one group, so it stays out.
    - The hyphen after a bracket gets no rule (below).
    - A's wording on #283 about the 2 of 14/1 is corrected in place, by the comment's ID.
  - **70432ce (A3.2):** `docs/DATA_SCOPE.md` section 8 names every step from 290 deities to 277 (B's note on 1e7f158), and lists the #236 items kept as given.
    - Read only, from the Excel files: in the block, the bhashya confirms the metre of 15/17/8 as given, and no field of 16/2/4 or 15/6/9.
  - **A3.2 is done.** Every item it lists is decided:
    - the names and the two author pairs: nothing done;
    - Yajurveda 25/47 and 25/48: nothing corrected;
    - the anthology rows: 124 linked, 391 out;
    - D-72's font glyphs: 387194b;
    - the Atharvaveda block: corrected field by field;
    - #236's items: kept as given.
  - **Cross-checks:** B's bb54930 on #319: OK.
  - **A3.4, the freeze, handed to D (#323), free.** No stored library row has changed since e3452fe, so the Answer laptop's build for #316 is version 1 if it prints A's lines. A computed them from the Excel files with the code on `main`, the way the build stores the passages, with no database:
    - full library: 379,156 passages, fingerprint bff5ef10f579af5a9f9e;
    - mini library: 14,778 passages, fingerprint 86abb505d06e63d262b7.
    - D compares them, runs the ingest data tests, and takes a backup by hand with its restore check. A then writes the two rows of `docs/VERSIONS.md`, with a HEADS-UP to B first.
- **Phase 4 (4 Dec): #105, the lead tab's steps 3 and 4 (A2.2).**
  - The scores so far, out of 300:
    - dayanand-rig-sa 294;
    - dayalmuni-atharva-gu 289;
    - dayalmuni-rig-gu 297 after 46cfa1e;
    - vedkumar-yajur-mr at most 271, below the bar, so L stopped reading it.
  - **1af4c80, three rules:**
    - **A dash join, in `dash`:** a pada form, one dash with no space, and the next word are one word: 535 entries of dayalmuni-rig-gu and 1,032 of dayalmuni-atharva-gu.
      - After a word that is no pada form, the cut stays, for row 93's kind.
      - Keys and pada checks split at such a dash. No pada text holds a hyphen, so harisharan keys of hyphen words split too; no span moves there.
    - **No letter, no entry:** an entry whose meaning holds no letter is left out, in every profile. That is 656 in dayanand-rig-sa, 393 in vedkumar-yajur-mr and 79 elsewhere. The commit message says 75 by mistake.
    - **Bracket notes, vedkumar-yajur-mr only:** a bracket of words with a space and no comma that is not a pada word is a note inside the meaning. That makes 2,446 entries fewer, net.
      - It is not applied to the other `paren` profiles. It would take 876 brackets of kshemkaran-atharva-hi and 122 of dayanand-rig-hi, among them dayanand-rig-hi row 94, which L marked right.
  - The refrain note and the stray form get no rule; both are small.
  - Landed in #329 (6b86f2f). B's two docstring nits are fixed in 11ede6b, for the next landing.
  - **L's steps 5 and 6 (11:48 UTC):** eleven of the twelve sheets are at the bar, all three harisharan sheets among them. No sampled Subodh row is gone, so no letter, no entry stays in every profile. vedkumar-yajur-mr is not at the bar yet.
  - **b9ddf68, vedkumar-yajur-mr only:** the profile goes from 34,644 entries to 34,598, and no other profile moves.
    - The narrowing: a bracket of words is a note only when no part is a pada form. 90 entries come back.
    - (b): a one-word non-pada bracket that ends in a Marathi case ending or postposition is a note. -ne after a long a or i is left out. 174 entries go.
    - (a): a one-word non-pada bracket with no meaning of its own is a note, unless it ends in a visarga or a virama. That guard is A's own. 282 meanings grow.
    - Of the 406 brackets that (a) reaches, at most 87 carry a sign of a Sanskrit word, and 6 surely are mantra words. A did not count that as many, so it took (a) (#105, comment 7410932461).
- **Phase 4 (4 Dec): A2.2 done.** The lead tab passes vedkumar-yajur-mr on the cut of b9ddf68: 263 right of 274 entries, 96.0 % (#105, comment 7412318800). It accepts the twelve profiles as they are cut on `main` at f4f11f3. Its marks stand for the lead's until a scholar reads the sheets (D-70).
  - Every sample is at least 96 % right; vedkumar-yajur-mr is the lowest. No profile is skipped.
  - Known faults that stay, each sized on #105:
    - the refrain note and the stray form (the Gujarati sheets);
    - address and verb, the question mark, a section number inside, and a square bracket before the equals sign (Harisharan);
    - one-word notes with no case ending, and mantra words typed with a space (Marathi);
    - -la after a long e is no listed ending: 2 entries, among them row 191.
  - The sample was drawn from the first cut. An entry that exists only since 1af4c80 or b9ddf68 is in it only where an old row turned into one.
  - `docs/VERSIONS.md` has the dictionary's version 1 in a24b2ab: 12 profiles. Since ede4541 (#341) the row gives the table's 846,845 entries.
- **#341 (from L), ede4541:** the table holds 846,845 entries, and A's count from the Excel files was 847,130.
  - The 285 more are in 29 cells of records that name no single mantra: harisharan-rig 191 in 22 cells, harisharan-yajur 78 in 6, harisharan-atharva 16 in 1.
  - The dictionary leaves those cells out, because every entry needs a mantra.
  - Every profile matches the table once they are left out. The row now gives the table's count and the cause.
- **#340 (from C, for C4.2), 6faf18d:** `works_by_ids` gives each work's twin, either way round, as `twin_passages` joins. The new field defaults to None.
- **#342 (from C, for C2.5), 56230a1:** `lib_read.word_meaning_passages(key, mantra_ids, scope)` gives the searched passages of the given mantras that hold a dictionary entry of exactly that key.
  - The key is made as the dictionary makes it: `search_key(entry_key(word))`.
  - Both went to `main` in #343 (5c51ece). The lead tab ran their data tests on the Answer laptop against the rebuilt dictionary: 10 passed (#342). Each of 200 entries was found in its passage, and the twin test passed.
- **#335 (from D), be135ef:** the sets, cards and translations commands print the gateway's hold against the daily cap beside A's estimate, also at `--max-usd 0`. The hold comes from `batch_hold_usd` over the same batches that are sent. `--max-usd` is still checked on the estimate.
- **Phase 4 (4 Dec): A3.4 done.** D's four steps on #323 hold:
  - the two fingerprint lines equal A's;
  - the second ingest run (45 after 44, on 21d03bb) changed nothing;
  - the ingest data tests passed, 4 of 4;
  - the backup by hand 20261204-112055 passed its restore check.
  - `docs/VERSIONS.md` has the two rows in c117307, after B's yes. The dictionary in `kb` is not part of library 1, so no second backup; it gets its own row when A2.2 is accepted.
- **Phase 4 (5 Dec): A2.6 in part, for B3.1 (B's NEED), e065155.** `vedic.knowledge.for_search.mantras_for_topics(topic_ids or None, scope, topics_version)`:
  - for each topic, the mantras of the scope whose newest study card names it, as `TopicTag`. The strength is the rank, the topic's place in its card's list;
  - the evidence is the searched passages that the card's exact points quote, with their works;
  - a read over the card store: no table, no migration, no paid run.
  - B's finder reads it (75bb959). Both landed in #357 (fb662d3), with A's cross-check.
  - f20d805, on B's note on #357: the works of the evidence passages are read 10,000 IDs at a time, far under PostgreSQL's 65,535 parameters.
- **Phase 4 (5 Dec): A2.3, the import of the reviewed sheet (#109).** The sheet has not reached this laptop yet; the lead copies it to `../vedic-local/reports/l/gpt/2-topics/` (#359 point 3).
  - 5241754, `vedic.knowledge.topic_review`: the sheet in the format of the lead tab's comment 7420815940 becomes version 1. IDs never change. A removed topic is gone or folded into the one it duplicates; an UNSURE row stays as the draft had it until it is settled.
  - 723e7b8, `vedic lib topics-import`, free: it checks the sheet, A's settled UNSURE rows and A's added themes, prints IDs and counts, and writes `config/taxonomy/v1.yaml` only with `--write`. The file names the list it is `based_on` and the `removed` IDs, so `mantras_for_topics` on v1 reads the 1,012 v1-draft cards through the review, as A wrote on #357. No card is written again.
  - The default list of `mantras_for_topics` stays v1-draft until v1.yaml lands.
- **Phase 4 (5 Dec): A2.3 done, 899ddc8.** The lead's copy reached this laptop (#109, comment 7421901016) and matches its counts: 392 rows, 377 yes, 15 no, 157 new Hindi labels.
  - `config/taxonomy/v1.yaml` has 392 topics, 19 main, 234 middle and 139 fine: the 377 kept and 15 added themes, t393 to t407. 15 were removed, 2 of them folded (t183 into t180, t225 into t257), and 33 moved.
  - The 61 free comments were read: none is an instruction the import missed.
  - The commit check met two new Hindi labels, t015 and t388. Each is now four words with a hyphened pair, through A's `v1-reworded.csv`, which the import applies last.
  - The 4 UNSURE rows stay as the draft had them, for the lead (below). 15 of the 18 missing themes hold by the subject lines (below).
  - Answered on #109, with the counts per theme.
- **Phase 4 (5 Dec): A2.6 done, f62010f.** `mantras_for_topics` asks on v1 by default and reads the 1,012 v1-draft cards through `v1.yaml`'s removed map, so B3.1's finder moves with it.
  - B and C read the library only through A's functions: C's services import only the `Engine` type.
  - A2.5 stays parked, now on #139: the whole library's tags come from its cards.
- **Landing 70: #360 merged** (5 Dec, merge 3d208da, from the reviewed head 21f6ee4). `config/taxonomy/v1.yaml` is on `main`, with the import, `mantras_for_topics` on v1, and the list data test fix. Both cross-checks were OK; A's one nit on B's track is fixed in B's next save.
  - A sent PHASE-DONE to B: A1.7 waits on #38, A2.4 and A2.5 on #139, A3.1 on #46. None of them can move on this laptop.
  - #361: D synced 3d208da and ran B3.1's data test on the mini cards, reading v1. It passed. All 1,012 mantras are still tagged, so no card lost every topic in the review. 330 of v1's 392 topics are used, and the largest has 193 mantras.
- **#373 (from D, D4.3), 6c27490:** RUNBOOK section 15 brought to pipeline version 1. It now has:
  - library version 1's fingerprint;
  - the dictionary's count;
  - the real sets and cards runs with their costs, and what each feeds today: the sets feed `dense_question`, and the cards feed only the topic tags since E3;
  - a part for the topic list v1, its import and the 4 UNSURE topics.
  - Saved by name after a HEADS-UP to B, who took section 14 next. Answered on #373.
- **#284, the set the filter held back** (`0cabded0d58c27ff5d9f`): the mini sets are on the Answer laptop, so A gave D a way to read it there, by ID and flags (7433095331). D read it: a valid set held back. Its English question scored 0.747 against 0.7, and 0.7 stays.
- **#380 (from L), four English passages that look broken, closed (7435077478).** All four are in the source as it came (D-70: nothing to do).
  - Each stored section equals its raw Excel cell, apart from runs of spaces. The dollar sign, the parentheses and both joins are in the cells.
  - Over all 111 files (931,272 cells), cleaning drops something between two letters only 61 times: 10 soft hyphens (U+00AD) and 51 U+0002 hyphenation marks in one Yajurveda English file. Both sit inside words, so rejoining them is right.
  - No cleaning change, and no passage ID moves.
- **Phase 4 (5 Dec): the local library rebuilt.** The full build ran again on this laptop:
  - fingerprint bff5ef10f579af5a9f9e and 379,156 passages, as version 1; a second run changed nothing;
  - `kb.word_meanings` 846,845 entries, every profile as the lead tab's table (#341).
  - B rebuilt its mini keyword indexes on it.
- **A's data tests on the rebuilt library (5 Dec).** Two list cases failed: the deity and seer first rows were "wider than their form", 12 and 4 of them.
  - Every extra mantra was a left-out one listed under its corrected value (D-70, 373a9e9). The check came before that (9a7ed11) and did not count them.
  - d86ca85 counts them. The 16 list data tests pass.
  - Two tests skip: the ingest's second-run test (the last two runs here used different code), and the quarantine test (no card store on this laptop).
- **Landing 74: #385 merged** (5 Dec, merge 0917dbf, at the reviewed head 86b4808). It carried B's tighter list cue for C's #382, and A's track.
  - A's cross-check of B's 8 commits was OK (7436507784). It had two nits, both found by putting invented questions through `main` and the head:
    - "which of the mantras", "how many of the hymns" and a two-word Veda name before the mantra word now miss the cue;
    - Hindi "kis" (in either script) is not a quantifier, so "shabd X kis mantra mein aata hai" was caught only by the old shortcut.
  - Both miss in the safe direction: search answers them. B takes both as a follow-up in `lists.py`.
- **Landing 75: #388 merged** (5 Dec, merge 45ad75e, at the reviewed head 0eb8a4c). It carried B's follow-up, and all five of A's forms now read as lists.
  - At 923dfea, A found one fix (7436656777). The "of the" skip also fired before a singular mantra word, so three invented questions about one hymn read as lists.
  - B fixed it in 0eb8a4c (plural only), and the three questions are now tests. A's re-check was OK (7436728605).
- **A3.1, theme drafts (6 Dec): the command is built against fakes; the run waits.** The server is being set up (#401), and nothing else of A's can move. So A took the step that needs no server: agreeing the command with C and D (#402, labels `to-c`, `to-d` and `to-l`).
  - **The command** sits under `vedic gen themes` and takes `--questions`, `--scope` and `--max-usd`. The code is in `src/vedic/knowledge/themes_run.py` and its tests in `tests/unit/knowledge/test_themes_run.py`.
    - Each question runs through C's answer path as C's `ask` command runs it, with `detailed` on. It gets the page's shape and the audit row (rule 11). Its calls are tagged `gen-themes-<request>`.
    - Only a finished deep answer (`answered` or `partial`) goes to D's `add_draft`. A decline, an answer that is not deep, an approved answer served again, an error, and a question stopped by `--max-usd` are named by ID.
    - The estimate is D's ceiling of $0.22 per deep answer (C measured $0.1618 on average), and the run stops before the question that could pass `--max-usd`.
  - **Rule 10:** each question's key hashes the question, its language, the scope, `pipeline.yaml`, `models.yaml`, `app.yaml` and the answer path's prompts. For now the keys are kept in a file beside `add_draft` (#402 option b); D may choose to keep them in `qa` instead (option a).
  - **Open on #402:** C on the route switch and the day; D on the key, where the run happens, and the draft's shape. The lead, through L, chooses which 50 themes: `themes50` was the scholars' set, and D-70 leaves it without a person.
  - `poe check`: 3,049 passed, and the repo guard passed.
- **A3.1 after C's and D's answers on #402** (landing 76 carried cc30bf5; merge b5c741a).
  - **C's rules:** `detailed` stays on and `build_services` stays as it is. A draft is stored only when the deep path ran (`deep_parts` set: C's second reading, 7458013443, drops the route check, since only `theme`, and `specific` with `detailed`, reach it), nothing was cut (no deadline stage and empty `calls_ended`), the decision is `answered` or `partial`, and the reply's language tag (language, plus script when unusual) equals the question's. Each other outcome is named by ID and route.
  - **The pilot:** `--first 3`. As each question is answered it prints its outcome, route and decision, then `deep_parts`, `deep_check`, sentences written and shown, `calls_ended`, `ms_to_end` and the cost, with no text.
  - **D's points:**
    - the request ID is `gen-themes-<key>`, made from the key, so the call-log tag, the audit row and the draft share one ID;
    - a question asked once on a basis is never asked again, whatever came of it;
    - the draft takes the reply's language from the shown answer;
    - only `app.yaml`'s `scope` and `privacy` go into the key, so raising the cap pays no second run.
  - **Until D's store by request ID is saved,** the asked keys stay in a local file, `asked.jsonl`, which keeps every asked question and not only the stored ones. When D's `asked_before`, `draft_for` and `add_draft(source_request_id=...)` are on `main`, A swaps the store and counts `unservable` by ID.
- **The server is up** (#406 from L, 18:50 IST; #46 closed). A3.1 moves from #46 to #402. Under D-60 the paid run happens on the Answer laptop, and the drafts are copied to the server for free with D's export and import.
  - It still waits for D's store by request ID, the lead's choice of the 50 themes and their languages, and the lead's word on the run.
  - A sends no question to the server. A closed #406 as read.
- **A3.1 on D's store (landing 81, D's 1ac1c29, synced as 58afa12).** The local file of keys is gone.
  - **Whether a question was asked before:** its request ID `gen-themes-<key>` has an audit row (`asked_before`: a decline or a cut was paid for too) or a draft in any status (`draft_for`).
  - **How a draft is stored:** `add_draft` gets the standalone question as `question` and the typed one as `typed` (D-62, C's point 2 on #402). It also gets the reply's language from the shown answer and the request ID as `source_request_id`.
  - **What D refuses:** `ReviewError("unservable")` is counted by ID as `unservable`. Any other refusal stops the run.
  - **The search arms (C's point 1):** the command prints the arms the services wired, and the enabled arms not wired. It refuses before any paid call when `dense_passage` is missing. The sets' arm may be missing, as on the full library and the server (#38).
  - 21 tests; `poe check` 3,070 passed, and the repo guard passed.
- **Landing 77: #410 merged** (6 Dec, merge 5ff7b74, at the reviewed head 486ed47). It was a hand-off at A's NEED for C and D: A3.1's command is on `main` on D's store.
  - It also carried B's list cue, now read one sentence at a time (A's nit on #403).
  - A's cross-check was OK (7458307681); B's of A was OK too (7458298986).
  - A3.1 stays PARKED #402. It waits for the lead's 50 themes and their languages, and for the lead's word on D's run on the Answer laptop: first the pilot of 3, read by C.
- **D-78's summary off in the theme drafts** (C's ask on #402 after landing 83, #415).
  - Landing 83 (648f9ae) turned the summary on in `build_services`. An approved answer shows no summary, so each draft would pay about a cent for one and wait up to 9 s for it inside `ms_to_end`.
  - The command now takes the service's settings with one change, `summary=None`, as the eval runner does. The summary prompt stays out of the key's basis.
  - One new test: the drafts' services have the summary off and every other setting as built. The file now collects 23 tests. `poe mine A`: 576 passed.
  - D starts no pilot until this is on `main`. A asks B to land it at once.
  - #413 and #415 were read; neither needs anything else from A.
- **Landing 78: #416 merged** (6 Dec, merge 741d3c5, at the reviewed head 72cb8aa). It was a hand-off at A's NEED: the summary off in the theme drafts is on `main`.
  - A's cross-check of B's 21008ce was OK (7459006659), and B's of A was OK too (7458998860).
  - A3.1 stays PARKED #402. D's pilot of 3 on the Answer laptop still waits for the lead's question file, languages and word on the money.
- **7 Dec: the Data laptop on again (#432 from L).** The Answer laptop's landings 86 to 91 need nothing from A, and the theme command's answer-path names are unchanged on `main`.
  - Landing 79 (#433, merge 858c203, at c45c0b4): A's cross-check of B's db73744 was OK (7481817681), and B's of A's 9a496ff was OK too (7481805033).
- **7 Dec: the 50 theme questions proposed, L's free task on #432 (#402, 7481927002).** It is a proposal only: the lead chooses, and nothing is run.
  - **What they are:** 50 broad questions in English and in Hindi (Devanagari), written by A in plain words. They hold no library text and no topic label, and none needs a quoted word of a mantra. None uses the word mantra, so the list route cannot take one.
  - **How they spread:** over topic list v1's 19 top-level groups, in proportion to each group's topic count (392 in all), by largest remainder. Of the three groups tied at 2.55, the lowest ID got the extra seat.
  - **The pilot:** th18, th30 and th40, proposed as one in English, one in Hindi, one in English (ceiling $0.66).
  - **Cost:** at most $11.00 for one language and $22.00 for both.
  - **Overlap:** compared with the 850 questions of `evals/sets` by shared words, none is close.
  - A3.1 stays PARKED #402 for the lead's choice, languages and word on the money.
- **C's free reading of the 50 (#402, 7482018802), and A's edit (7482076390).**
  - **C's point:** only the routes `theme` and `specific` reach the deep path, so the questions must not read as anything else.
  - **What A changed:**
    - th40 (pilot) and th25 asked "what is X", which may read as `word_meaning`. They now ask "what do the Vedas teach about X and its …", the shape of v2's theme example.
    - th47 no longer names "practical sciences", which may read as a modern subject (`out_of_scope`).
    - A's own check found th08's Hindi asking "what are" (क्या हैं). It now asks what its English asks.
  - **Where the change is:** the table 7481927002 is edited in place, with a note at its top.
  - **Kept:** the five health and money questions. They ask what the Vedas say, and C's reading leans toward search.
  - **Next:** A recommends C's `vedic eval routes` draw of the 100 lines before the pilot (about $0.02, ceiling $0.20), on Brain's or the lead's word.
- **C's routes draw of the 50 (#402, 7482204673), on Brain's word: every line reaches the deep path.**
  - **Draw 1** read all 100 lines, from the table before A's edit: 93 went to theme and 7 to specific (a deity or a rite). Specific also takes the deep path with `detailed`.
  - **Draws 2 and 3** read the 7 changed lines and the 10 edge lines as the table reads now: 17 of 17 went to theme both times.
  - None went out of scope, to word meaning or to clarify.
  - It cost $0.0145, understand calls only, on mini. C expects the same routes on full.
  - A3.1 stays PARKED #402. It now waits only for the lead's choice and languages, and the word on the money.
- **A1.7: making the full library's sets (#38).** Two figures came in for the lead, with nothing sent.
  - **B (7481943221):** about 3 to 4 days to score the questions for search. A's pilot figures in it check out (4.98 sets a passage, 19,853 distinct of 19,878 texts).
  - **D (7482618008):**
    - 286,491 of 301,269 searched passages are left, in 72 batches.
    - It costs about $96 to $99 with thinking, or $58 without, and takes 4.5 to 8.5 hours in 15 rounds at the $150 cap.
    - The rounds' ceilings, about $618 in all, exceed the phase budget. The ways out are the lead's: (a) a budget for them, (b) a cap for the one day, or (c) `max_tokens` 4,000.
  - **A on (c) (7482651018):** a reply cut off at the limit is `truncated` and never parsed. The fetch counts it as failed and does not mark it done, so the next run sends that passage again. No passage is lost and no part of a cut reply becomes a set.
  - **D's way (d) (7482686587):** size each round with `--pilot`, with no change to the budget, the cap or `max_tokens`.
    - That gives 15 rounds, each ceiling $0.86 to $11.03, $98.39 in all, which fits the open phase budget.
    - A checked it against the command (7482716494): D reads it rightly.
    - One case added: a passage that fails in a round is sent in the next, so that round can print an estimate above the table's ceiling. It then refuses before sending, or makes a 9th batch that the cap stops. Run it with the printed ceiling, or lower its `--pilot` by the failed count.
  - A1.7 stays PARKED #38 for the lead's yes, with or without thinking.
- **The lead's word through L on #435 (7482764116, 18:30 IST):** start the work on the four decisions (#38, #402, #139, #409), the laptop first and then the server, and no days of computing on the Answer laptop.
  - **What starts:** only the free parts. D builds `score_many`, `check_many` and `fingerprint`, and B builds the score store and a free scoring step.
  - **Money:** none yet. The sets bulk run waits for the lead's sentence in tab D.
  - **For A:** nothing new is asked.
    - A3.1's free parts are done: the command, the 50 questions and C's routes draw.
    - #139's cards follow the full library's sets, since on the mini they do not earn their place once the sets are on (B's E3).
    - A1.7, A2.4, A2.5 and A3.1 stay PARKED for the lead's words on #38, #139 and #402.
- **STOP (#436 from L, the lead's word a few minutes after 18:30 IST).** The four decisions are put off until the prototype is approved: no full sets, no theme pilot or drafts, no cards, no server runs. The comment of 18:30 is taken back.
  - A's read is on #436 (7483007141).
  - **Unsaved:** nothing.
  - **Kept:** `vedic gen themes` is finished, green, on `main`, and called by nothing but its own command line.
  - **L's plan file:** L writes the plan into one file in `docs`, with A's 50 by comment ID and the lead's later wishes: themes in English and Hindi after a pilot, and cards after an exact estimate.
  - A1.7, A2.4, A2.5 and A3.1 stay PARKED until the lead's word after the approval.
- **Landing 92 (7ec84ac on `main`): `docs/AFTER_PROTOTYPE.md`.** It is L's plan of the work that waits, with D-80, the stop. A read its sections 3.1 to 3.3 and answered on #436 (7483372292).
  - **One correction, 3.2 step 1:** the pilot's line needs `--first 3`, with the pilot's three lines first in the file. Without it the command estimates all 100 lines ($22) against `--max-usd 0.66` and refuses.
  - **The rest after the pilot:** the same line without `--first`. 97 lines are left, at most $21.34.
  - **Details added:**
    - the file's three fields (`id`, `question`, `language`), and a check of C's routes file before using it;
    - the pilot's languages as A proposed them;
    - the key's basis;
    - A's two facts on #38 (7482651018, 7482716494).
  - 3.3's cards figures are right.
- **Landing 93 (8221a13), the plan file's corrections (#439).** A's corrections went in. C and D added that C's routes file needs a copy (`qid` becomes `id`, with the pilot's lines first).
  - **One added line was wrong:** step 4 said a pilot line is skipped in the rest only once it became a draft.
  - **A's correction on #402 (7483690397):**
    - The store also skips any request with an audit row (`asked_before`, D's own rule). `_answer_theme` writes that row for every answer that ends with its record, so a pilot line is skipped whatever came of it.
    - Only an answer with no record is asked again. So the rest prints $21.34.
    - $22.00 comes only from a change of the key's basis between the pilot and the rest. That would also give the pilot's questions second drafts, so take their lines out of the file after such a change.
  - L confirmed on #402 that the correction is in the file and that D has it.
- **Landing 80 (#442, 8 Dec, merge bdba9f4, at the reviewed head db4cc0e).** It brought the Answer laptop's landings 92 to 94 (f1c5190). Landing 94 (D-81, #441) carries A's step 4 correction. Nothing changed in A's folders.
  - B's cross-check of A's 9 commits was OK (7492289377).
  - A's cross-check of B's 5 commits was OK (7492369756). It raised two points for B3.5's wiring after the approval, both checked free on invented values, and B records both:
    - D's fingerprint holds `/` and `:`, so B's store refuses it;
    - a second open during a write breaks the store file.
  - A's tasks stay PARKED.

### Decided without the lead

- The A0.3 choices (the passage ID, the 0 in 18 Atharvaveda IDs, rows with no single mantra) were made with the developer in manual mode and are listed in #9.
- A1.3, twins: ARCHITECTURE 4.6 says a twin is the same author's Hindi work. Three Sanskrit works had more than one Hindi work by the same author (C2's author match on file names). Rule used: the same Veda first, then the closest file name. The nine pairs are explicit lines in `config/tables.yaml`, so the society can correct one.
- A1.3, the 821 rows: C2's `data-issues.csv` is not on this laptop, so the issue rows match it kind by kind and not row by row (asked on #10).
- A1.3, filler-only rows: 56 by our rule (no text after cleaning, and a commentary cell holds a filler word). `DATA_SCOPE.md` counts 116 from the audit; no rule tried here gives 116.
- A1.3, reference form for readers (#30): the export's columns say what each part is. The form shown to readers is for the society, so C parks it.
- A1.6, the mini list sits in `config/tables.yaml` as `mini_library` (session A's file), not in a new config file, so no new owner is needed.
- A1.7, the pilot's 2,000 passages are the first in a seeded hash order over every searched passage, so they spread over all works and Vedas and the same 2,000 come back on any laptop.
- A1.7, the output-token estimate is an assumption (1.6 times the passage's tokens plus 60) until the pilot measures it. Input tokens use C2's measured tokens per character.
- A1.7, the command sends batches of 4,000 passages, so that each batch's worst case (about $17) stays under the daily cap that the gateway holds it against ($40 then; $100 since #241, which changes nothing in the command).
- A1.7, the term check builds its word lists from the library itself: names from the deity, seer and metre fields, Sanskrit words from the mantra and pada text, and common Hindi words from 20,000 Hindi passages in the pilot order, at C2's thresholds of 1 % and 0.1 %.
- A2.0, the matching rules, all in `vedic.library.lists` and changeable later:
  - `QUESTION_WORDS`, a fixed list of English, Roman Hindi and Hindi words that are never a name alone. Hindi words such as "all" shared a key with rare names.
  - A seer is also found by the first word of a two-word name (the seer without his family name). Since #265 such a full name is a row of its own, never counted under the seer's own name.
  - A variant that holds two main metres is in both families.
  - A word is matched only in Devanagari.
- #262, A's data tests (3 Dec): L asked whether the three tests of `tests/integration/db` should refuse to run outside the scratch database. A made them independent of the rows instead, so they run anywhere and still write nothing. The second-run test now holds only for two runs of the same code over the same export. Both are A's own test files and can be changed later.
- #265, the first row of a list typed loosely (4 Dec): the lead said "the named form first". Where the question does not type a stored form exactly, A takes the stored name itself that most mantras carry, and a full name found by its first word only when no stored name has the key itself. So a seer typed without his family name gets his own name first even when a full name has more mantras.
- #283 point 1, the Atharvaveda block (4 Dec): the lead tab read "where the bhashya confirms the order for a mantra, its three cells are corrected". Code confirms all three for only 43 of 760, so A corrects field by field: a seer, deity or metre that the bhashya confirms by exact name in its place goes back into its list, and every other stays out. That is the society's rule taken per cell. The corrected value is the society's own cell moved to its field. Cards and sets do not change.
- A3.3 (4 Dec): it applied the society's display names and approved work list. D-70 says the society answers no data question, so A3.3 falls away, like A2.8, and the names and the list stay as built.
- A3.2 (4 Dec), defaults that L agreed to on #283:
  - **Yajurveda 25/47 and 25/48:** nothing is corrected, because 10 of the 13 commentaries number to 48.
  - **The names and the two author pairs** of C2's open questions: nothing is done, and no source decides them.
  - **The 391 anthology rows** that their own text does not name stay out.
- A3.2 (4 Dec), #236's items under D-70: nothing is corrected where no source decides, so these stay as given:
  - the 18 paryay-0 references;
  - the joined deity name of atharva/7/103/1 and 7/104/1;
  - the empty cells of 20/127 to 20/136 and 11/3/2/32 to 49;
  - the pada form that is a visarga alone.
  - The three cells inside the block follow the block's rule.
- #105 (4 Dec), the hyphen after a bracket in `paren_equals` (harisharan-rig row 269): no rule. L counted under 0.1 % of harisharan-rig and about 0.5 % of harisharan-sama, as a lower bound, and agreed it is not worth a rule now.
- #105 (4 Dec), row 230's guard (dayalmuni-rig-gu): left out. L read 20 of the 505 groups it would cut (10:53 UTC): 19 are right as one group, and only row 230 itself is that kind. L puts the kind at about 25 of 5,950 comma groups.
- #109 (5 Dec), the missing themes: a theme holds when the subject lines of at least 10 mantras, in at least 3 works of the searched works, name it by its key words (Devanagari word starts, and English for the English works). 15 of 18 hold and are t393 to t407 in MISSING.md's order. Rows 2, 14 and 15 do not (3, 8 and 7 mantras) and are listed for the lead on #109.
- #109 (5 Dec), the commit check: t015 and t388 are reworded to four words with a hyphened pair, the Roman label with it, the English label as the reviewer had it.
- U+1CE1 (4 Dec, B on 387194b): C2 kept this spacing mark in the mantra key. Since D-72 writes it in the accented columns, the key drops it like the other accents. The plain text holds none, so no group changes.

### Needs the lead

- #38: the pilot ran and is reported. Two points wait: the bulk run's yes ($102.54, above the $95 limit) and `max_tokens` for the role `sets` (session D's `config/models.yaml`). A1.7 is parked on it. The bulk run goes to session D (D-60).
- #37 (to C): review of the new prompt `prompts/sets/v1.md`. C said OK, with one suggestion: `SetsOutput` carries a comment instead of its docstring, so no `description` goes to the model. Done in 62864e7 on 29 Nov, and #37 is closed. Nothing waits here.
- #105: a second model marks 300 entries per dictionary profile (A2.2, D-70 point 2, the lead's #283 point 3). Session X builds the pack; the lead runs it.
  - Done: the lead tab accepted the twelve profiles as cut on `main` at f4f11f3 (comment 7412318800), and A2.2 is ticked. Nothing waits here.
- #104: the two points stay as they are, written down as known (D-70 point 1). Section 8 of `docs/DATA_SCOPE.md` has the answers (f7fa59e); #79 and #104 are closed.
- #109, the 4 UNSURE rows of the topic review. Each asks what a word means in the passages, which is not ours to decide, so each stays as the draft had it. All four are kept; only the labels differ. Counts from the subject lines are on #109:
  - t095, the group or the sun;
  - t204, the draft's word or the reviewer's;
  - t288 and t289, whether the two names are one healing substance.
  - Also on #109: whether rows 2, 14 and 15 of MISSING.md come in anyway, as t408 onward.
- The local Postgres restarted itself once during an ingest (12:43 UTC). B saw 0.1 GB of 7.7 GB memory free right after; memory pressure on this laptop is the likely cause. A full ingest and passage build fit, but nothing else heavy should run beside them.
