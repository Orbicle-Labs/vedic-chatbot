# The library data

What the society's export holds and how we load it. The counts were measured on the export of 17 November 2026 on 29 November. `vedic lib check` reprints them from the database after each build; a change in the export shows up there first.

No library text appears in this repo: not in code, tests, prompts, commit messages or pull requests. The export and everything derived from it live in `vedic-local/`, outside Git.

## Where it lives

```text
<workspace>/                 the parent of this checkout, or VEDIC_HOME
  vedic-chatbot/             this repo
  vedic-local/
    data/                    the Excel export, read only
      samhitas/              4 files, one row per mantra
      bhashyas/<veda>/       151 files, one row per mantra per commentary work
    work/                    derived files: keyword indexes, batch files, logs
    reports/                 evaluation traces (they quote text, so they stay here)
  vedic-secrets/.env         keys; never opened by hand or by an assistant
```

## The files

- **155 Excel files**, one sheet each, 236,866 rows: 20,380 mantras and 216,486 commentary rows.
- **Mantras:** Rigveda 10,552, Samaveda 1,875, Yajurveda 1,976, Atharvaveda 5,977. Each row has the reference, the mantra with and without accents, the pada text with and without accents, and deity, seer and metre (and swara for Rig and Atharva).
- **References:** Rig `mandala/sukta/mantra`, Sama `number`, Yajur `adhyaya/mantra`, Atharva `kanda/sukta/mantra` or `kanda/sukta/paryaya/mantra`. Our ids prefix the Veda: `rig/1/1/1`. 18 Atharvaveda mantras are stored with paryaya 0 (such as `1/16/0/3`); a question that writes `AV 1.16.3` finds them.
- **Commentary works:** one file is one work, named after the work and ending in its language (`...Hindi`, `...Sanskrit`, `...English`, and seven others).
- **Anthologies:** 20 works are copied, identical, into 2 to 4 Veda folders. Loaded once, that leaves **107 works and 208,521 commentary rows**. A row's Veda comes from its reference.

## What is searched

Hindi, Sanskrit and English commentary is searched and cited. The other seven languages (Bengali, Gujarati, Marathi, Nepali, Tamil, Urdu, Hinglish) are stored but not searched yet; `scope.searched_languages` in `config/app.yaml` turns them on. `VedSandeshHindi` holds only test text and is not loaded.

| | Count |
|---|---|
| Works searched | 66 |
| Records searched (one work on one mantra) | 157,070 |
| Characters searched | about 104 million |
| Mantras with at least one searched commentary | all 20,380 |
| Searched works per mantra | 4 to 15, median 8 |
| Mantras with Hindi / English / Sanskrit commentary | 100% / 100% / 97.5% |

These were measured with the profiling rules of 29 November. The loader's rules (C2 cell cleaning, the column overrides in `config/library.yaml`) move the record and character counts slightly; M1's gate replaces this table with the loader's own numbers.

### Size

| | Median | 99th percentile | Largest |
|---|---|---|---|
| One record, characters | 529 | 2,888 | 104 records over 5,000 |
| All searched commentary on one mantra, characters | 4,275 | 14,093 | 51,118 |

Where the characters are: purport 39%, word meanings 36%, notes 11%, prose order (anvaya) 5%, subject lines 3%, the rest explanation. Every mantra has a subject line and a purport in at least one work.

## Column roles

Each commentary column has a role, set in `config/library.yaml` by its header:

| Role | Holds | Given to the writer |
|---|---|---|
| `subject` | The topic of the mantra | Always |
| `purport` | The meaning in prose (bhavartha, translation) | Always |
| `explanation` | Longer commentary (vyakhya) | Always, within the read budget |
| `notes` | Notes, footnotes, remarks | Always, within the read budget |
| `anvaya` | The words in prose order | When the question is about wording, or names one mantra |
| `word_meaning` | Word-by-word meanings (padartha) | When the question is about wording, or names one mantra |
| `skip` | Mantra text, pada text, seer and deity lines | Never; these are not commentary |

A new header in a future export stops the build and names the header, so it cannot slip into the wrong role. Exceptions for single columns of single works (a different language, a column to skip) and cell rules (cells to drop) sit in the same file.

## Rows held back

These rows are loaded into `lib.data_issues`, not into search, and listed by `vedic lib check`:

| Issue | Count (29 Nov) | What to do |
|---|---|---|
| `ambiguous_ref`: anthology row whose reference fits both Rig and Atharva | 515 | Ask the society which Veda |
| `bad_ref` / `unknown_ref`: reference missing or not in the mantra files | 100 (68 in one Tamil work) | Ask the society |
| `duplicate_row`: the same work on the same mantra twice with the same text | part of 54 pairs | Dropped; a different text is kept as a second record |
| `empty_row`: a row with no commentary | 80 | Dropped |
| `dropped_cell`: a cell rule matched (seer and deity lines in a notes column) | about 2,000 | Dropped |

Other known quirks: `<br>` tags in one work (turned into line breaks), Yajurveda deity and seer values with a trailing "देवता"/"ऋषिः", 689 spellings of Atharvaveda deities (normalised for the name lookups), and no URL column (the mantra-page URL pattern is asked of the society).

## Keyword test (29 Nov, no model cost)

Plain BM25 over the 360 `regression360` questions as typed, strict mantra recall at 10:

| Unit indexed | All | Hindi | English | Sanskrit quote | Roman Hindi |
|---|---|---|---|---|---|
| One document per record, with mantra text | 0.32 | 0.27 | 0.22 | 0.76 | 0.04 |
| **One document per mantra**, all its commentary | **0.38** | 0.29 | 0.21 | **0.96** | 0.06 |

The per-mantra document is the keyword unit. Keywords alone cannot answer paraphrased or Roman-Hindi questions, which is why vectors and the query rewrite exist.
