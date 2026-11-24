# Legacy code from the C2 benchmark

Read only. This is the code that produced the C2 results, copied from the benchmark repo so that each session can port what was measured instead of writing it again.

Nothing in the product may import from this folder. Lint, type checks and tests skip it. It is deleted at gate G1, once everything below is ported.

| File | What it does | Ported by session | Into |
|---|---|---|---|
| `c2/c2_config.yaml` | The exact commentary columns of every work, filler values, chunking rules | A | `config/tables.yaml` |
| `c2/common/load.py` | Reads the Excel files and cleans cells | A | `vedic.library` |
| `c2/common/text.py` | Text normalisation | A | `vedic.core.text` and `vedic.library` |
| `c2/common/chunk.py` | Cuts records into passages | A | `vedic.library` |
| `c2/common/verses.py` | Mantra references, keys and same-text groups | A | `vedic.library` |
| `c2/C/audit.py`, `c2/C/data_issues.py` | The data audit and the issue list | A | `vedic.library` |
| `c2/D/gen.py`, `filters.py`, `terms.py`, `stage.py` | Question-and-answer sets: points first, then the code checks | A | `vedic.knowledge` |
| `c2/common/fusion.py` | Reciprocal rank fusion | B | `vedic.search` |
| `c2/C/retrieval.py` | Keyword tokenizer and search | B | `vedic.search` |
| `c2/B/c5_rerank.py`, `rerank_models.py` | The Haiku selector | B | `vedic.search`, `prompts/select` |
| `c2/C/rewrite.py` | The question rewrite | C | `vedic.answer`, `prompts/understand` |
| `c2/common/score.py` | Scoring by record and mantra | D | `vedic.evals` |
| `c2/C/questions.py` | How the 360 test questions were written | D | Reference only |
| `c2/C2_SPEC.md` | The benchmark's rules | All | Reference only |
| `c2/common/config.py`, `c2/C/make_config.py`, `c2/B/b_common.py`, `c2/D/data.py`, `c2/D/dutil.py` | Helpers that the files above import | | Read them with the file you are porting |

The benchmark used bge-m3 and local models. The product uses Gemini Embedding 2 through the gateway, so leave the torch and transformers code behind.

The benchmark's own jobs were also called A, B, C and D, and its folders keep those letters. They do not match the sessions of this project. Go by the table above.
