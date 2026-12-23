# Evaluation data

| File | What it is |
| --- | --- |
| `dev-v1.jsonl` | 68 questions from v1. Use these for tuning |
| `seen-v1-heldout.jsonl` | v1's 25 test questions. Already seen, so only for reference |
| `split-v1.json` | How v1 split its questions |
| `baseline.json` | Search scores that CI must not fall more than 2 points below |
| `published.json` | What the Accuracy page shows |
| `examples.json` | Questions behind the saved answers on the first page |
| `fixtures/` | Text of 11 real filings, their figures from SEC, and v1's stored vectors |

A `figure` question lists `gold_facts`: the company, value, last day of the period, and length (`quarter`, `year` and so on). `filings eval score` names every answer that doesn't rest on all of them, and says how many it checked in `figures_checked`. The 93 questions from the first version have no figure key, so they can't measure wrong figures. The new release questions must.

`checked_by` and `checked_at` may only be filled in by the owner, after reading the filing.
