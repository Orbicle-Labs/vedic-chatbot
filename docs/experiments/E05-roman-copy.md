# E05 The Roman copy for keyword search

Session, date, commit:   B, 30 November 2026, the B2.4 save that carries this file
Library and question set: mini library (14,759 passages; the Roman copy holds its 10,894 Hindi and Sanskrit passages), the 360 regression questions (90 in each group), each only as typed: no understand-step forms, no dense arm
Setup compared:          `exact_mantra` + `kw_passage` fused (the unpaid baseline of B1.6), against the same setup with `kw_roman` added, fused by mantra-level RRF (k 60)

The rule from `BUILD_PLAN.md` section 5: keep if the questions typed in Roman letters improve and nothing else falls.

Mantra recall at 10, same-text mantras count. `kw_roman` at weight 1.0 and k 30:

| Group | Before | After | Questions won | Questions lost | `kw_roman` alone |
|---|---|---|---|---|---|
| hi_roman | 0.167 | **0.533** | 33 | 0 | 0.611 |
| en | 0.400 | 0.422 | 4 | 2 | 0.133 |
| hi | 0.433 | 0.433 | 0 | 0 | 0.000 |
| sa_quote | 0.989 | 0.989 | 0 | 0 | 0.022 |
| **all 360** | 0.497 | **0.594** | 37 | 2 | 0.192 |

The weight of `kw_roman`, tried because the arm alone beats the fused result on hi_roman:

| Weight | all 360 | hi_roman | en | sa_quote | Won | Lost |
|---|---|---|---|---|---|---|
| 0.5 | 0.528 | 0.289 | 0.400 | 0.989 | 12 | 1 |
| **1.0** | **0.594** | 0.533 | 0.422 | 0.989 | 37 | 2 |
| 1.5 | 0.547 | 0.611 | 0.156 | 0.989 | 49 | 31 |
| 2.0 | 0.544 | 0.611 | 0.156 | 0.978 | 49 | 32 |

Above 1.0 the loose Roman keys of plain English words start to outrank the right mantra, and English falls from 0.400 to 0.156. At 1.0 nothing falls: the two English questions lost are outweighed by four won, and the gap is under the noise line of 0.03.

Cost and time: nothing paid. Building the Roman copy adds one keyword index (`roman`, tokenizer `roman-v1`) to `vedic index keyword`. The measurement takes about a minute on the laptop.

Decision:                Kept, at weight 1.0 and k 30. `kw_roman` is enabled in `config/pipeline.yaml`, and `build_search` wires it whenever the scope's keyword build holds the Roman copy.

Why: hi_roman gains 0.367 (33 questions won, none lost), the whole set gains 0.097, and no group falls at weight 1.0.

What is still open:
- The understand step's forms are not in this measurement, because they need paid calls. The English form of a Roman-Hindi question also reaches `kw_roman`. B2.7's full run, with forms and the dense arm, checks that nothing falls there, and B2.8 freezes the weight.
- Hindi stemming (E6) works on the same Devanagari words and is measured next, on top of this.

Raw numbers, with no text: `../vedic-local/reports/b/e05_roman_mini.json`. The test that makes them: `tests/integration/search/test_e05_roman_data.py` (`uv run pytest tests/integration/search/test_e05_roman_data.py -m data -s`).
