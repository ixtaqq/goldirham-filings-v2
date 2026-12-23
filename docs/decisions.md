# Decisions

Newest first. Search numbers come from the 39 questions in v1's set whose accepted quotes are all in the 11 saved filings. The same questions were used for tuning, so expect lower numbers on new ones.

## 2026-12-23: Weight words by how rare they are

Postgres ranks "OpenAI" and "year" alike. Each word now counts by how rare it is in the filings being searched, and company names and filing words are left out, since the scope already covers them.

| Variant | Words only: Recall@10 / MRR | With vectors: Recall@10 / MRR |
| --- | --- | --- |
| Before | 0.855 / 0.473 | 0.880 / 0.561 |
| Rarity only | 0.855 / 0.584 | 0.880 / 0.589 |
| Rarity, topic words | 0.915 / 0.719 | 0.915 / 0.706 |
| **Rarity, topic words, no company names (kept)** | **0.927 / 0.722** | **0.927 / 0.752** |
| The same with rarity squared (rejected) | 0.902 / 0.690 | 0.927 / 0.725 |

Questions about several companies are still weak: Recall@10 is 0.56 on 3 questions.

The vectors here are v1's stored ones, from a different embedding model. The free model hasn't been measured.

## 2026-12-23: Don't charge a visitor when no model was asked

A visitor gets three live answers a day. If our quota is gone or no key is set, nothing is sent to a model, so the attempt is given back. If a model was asked and failed, it still counts, because it used up shared quota.

## 2026-12-23: Answer plain figures without a model

A question for one reported figure, or its growth over a year, is answered from XBRL by code. It is exact, instant and free. "Data Center revenue" doesn't count as plain, because the company total would be wrong.

## 2026-12-23: When a quarter isn't reported alone, say so

10-Qs report cash flow for the year to date. Asked for the quarter, the product declines and shows the six- or nine-month figure with its label.

## 2026-12-23: Typed fields for evidence requests

The brief lets the model send free-form `arguments`. Strict JSON schemas don't allow that, so a request has four fixed fields, and unused ones are empty.

## 2026-12-23: Two Vercel projects, joined by the website

The browser only talks to the website, which passes `/api` requests on. That keeps cookies on one address and lets limits apply to each visitor. Vercel Services could run both parts in one project, but it is in beta and the brief asks for two projects.

## 2026-12-23: Tests run on PGlite locally and Postgres in CI

PGlite is Postgres inside Node, so tests need no Docker or installation. It serves one transaction at a time. The test that parallel callers can't overspend the quota means more in CI, on a real server.

## 2026-12-23: Leave `glm-5.3:free` off the ladder

It is due to be withdrawn on 2027-01-07.

## Not decided yet

- **The model ladder.** The current order is a guess. It needs the 20-question qualification run for each model.
- **The context line before each passage.** The brief says to keep it only if it helps. That needs the real embedding model.
