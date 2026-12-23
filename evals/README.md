# Evaluation data

| File | What it is |
| --- | --- |
| `dev-v2.jsonl` | 68 practice questions. Use these for tuning and for comparing models |
| `dev-everyday.jsonl` | 59 of the same questions in everyday words, with the same accepted quotes. Written by the AI that builds this project, not by visitors |
| `dev-v1.jsonl` | The same questions as v1 worded them. 18 say "latest" and no longer point to their source. Kept so that older scores can be repeated |
| `seen-v1-heldout.jsonl` | v1's 25 test questions. Already seen, so only for reference |
| `heldout-v2.jsonl` | The 60 release questions. Run once, at release, and never tuned on |
| `review.html` | The page where the owner checks them |
| `split-v1.json` | How v1 split its questions |
| `baseline.json` | Search scores that CI must not fall more than 2 points below, for both wordings |
| `make_vectors.py` | Makes the vectors that the CI check uses, with the model visitors use |
| `make_parts.py` | Reads the figures for segments and products from the 11 filings again. It asks SEC, so it needs `SEC_CONTACT` |
| `published.json` | What the Accuracy page shows |
| `examples.json` | Questions behind the saved answers on the first page |
| `fixtures/` | Text of 11 real filings, their figures from SEC, the figures for their segments and products, and saved vectors for their passages and 78 practice questions |

A `figure` question lists `gold_facts`: the company, value, last day of the period, and length (`quarter`, `year` and so on). `filings eval score` names every answer that doesn't rest on all of them, and says how many it checked in `figures_checked`. The 93 questions from the first version have no figure key, so they can't measure wrong figures. The 16 figure questions in the release set do.

When a filing says the same thing in several places, `also` lists the others. Quoting any one of them counts as right.

`gold_answer` is for the person reading the results. No scoring code reads it. An answer needs only what the question asks: anything more in `gold_answer` is extra, and leaving it out isn't a mistake. For example, question 12 needs Intel's quarterly loss, not the six-month one. Because of this, `filings eval score` can't tell whether the wording of a text answer is right. The owner judges that by reading the answers.

## The release questions

They were drafted on 2026-12-23 from the 96 loaded filings: 16 figures, 10 lookups, 8 risks, 10 comparisons, 6 cross-company and 10 with no answer. Code copied every quote out of the stored filing and confirmed every figure's period and length. None of them has been sent to a model or used to score search.

Five of the ten without an answer ask about periods that end in 2027 or later. Each note says when that period ends, so replace the question if its filing has come out by release day.

- `uv run filings eval review --questions evals/heldout-v2.jsonl` opens the page for checking them, on the owner's own computer only.
- `uv run filings eval check --questions evals/heldout-v2.jsonl` confirms that every source is still in the loaded filings. Run it after any parser change.
- `eval run` and `eval retrieval` refuse this set until every question is checked. The owner checked all 60 on 2026-12-23, so nothing blocks them now. Don't run either before release: a second run would no longer be a fair test.

`checked_by` and `checked_at` are filled in only by the owner's own click on that page. Whoever changes a question must set both back to `null` and say what changed in `changed`, so that it gets checked again.

On 2026-12-23 all 60 were reviewed from screenshots. Each expected answer was compared with the excerpt on its card. SEC's own site was consulted for only six of them (12, 23, 56, 57, 58 and 60). Eleven questions were then corrected or improved, and those eleven were compared with their cards again. Say this wherever the release result is published.
