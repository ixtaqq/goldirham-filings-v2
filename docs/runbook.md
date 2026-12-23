# Runbook

## What is left

These need accounts or decisions that only the owner can make.

1. **Keys.** Copy `.env.example` to `.env` and fill in the copy. Git tracks `.env.example`, so never put a key there, and never paste one into a chat.
   - [OpenRouter key](https://openrouter.ai/keys). No card is needed. Done on the owner's PC on 2026-12-23.
   - [Neon](https://neon.tech) project, with its pooled and direct addresses. Done, in AWS US East (N. Virginia).
   - `SEC_CONTACT`: a real name and email. SEC requires it. Done.
   - [Groq key](https://console.groq.com/keys), optional. Set `GROQ_HAS_NO_BILLING=true` only if the account has no payment method.
   - `SESSION_SECRET` and `PROXY_TOKEN`: two different random strings.
2. **Check them:** `uv run filings doctor`. It also compares every company number with SEC's list.
3. **First load:** `uv run filings migrate`, then `uv run filings ingest NVDA`. The parser has only seen saved text and small test pages, so read a few sections against the real filing before loading the rest. Done on 2026-12-23 for all 12 companies. `ingest` also reads the figures for segments and products. After an update to that reader, it fetches each filing again but keeps its passages and vectors.
4. **Search by meaning.** Cloudflare turns passages and questions into vectors. Without its key, search uses words only.
   - Make a free account at [dash.cloudflare.com/sign-up](https://dash.cloudflare.com/sign-up). Don't add a payment card or a paid plan. On the free plan, a used-up day gives an error, never a charge.
   - Open **Workers AI**, choose **Use REST API**, then **Create a Workers AI API Token**, then **Create API Token**. Copy the token straight away, because it may not be shown again. The **Account ID** is on the same page: 32 characters, only 0-9 and a-f. The token is longer and starts with `cf`.
   - Type both into `.env` as `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`, and set `CLOUDFLARE_ON_FREE_PLAN=true`. Set the same three in the API's Vercel project before visitors can search by meaning. Never paste them into a chat.
   - Run `uv run filings doctor`, then `uv run filings embed` with `INGEST_SHARE=0.9`, `LIVE_SHARE=0.1`, `MCP_SHARE=0` and `EVAL_SHARE=0`. That is up to 540 requests of 32 passages, so all 15,190 fit in one day. It carries on where it stopped. Done on 2026-12-24 for the 96 filings. New filings need it again.
   - If the account ever moves to a paid plan, set `CLOUDFLARE_ON_FREE_PLAN=false` first. The code then stops calling it.
   - `LIVE_SHARE`, `MCP_SHARE`, `INGEST_SHARE` and `EVAL_SHARE` in the API's Vercel project keep visitors to about 5 answers a day. The owner can remove them, which gives visitors about 20.
5. **Choose models,** once Phase 2 of the improvements is finished, because it changes the prompts and checks: `uv run filings eval run --model openrouter:<id>` for each candidate, then `eval score`. `filings prepare` does the runs, saved as `evals/runs/qualify-*.jsonl`: 20 development questions of mixed types, the same ones for every model. Read the answers yourself, and drop any model that gives a figure for the wrong period. Put the order in `ANSWER_MODELS`.
6. **Check the 60 release questions.** Done by the owner on 2026-12-23. If a question changes later, run `uv run filings eval review --questions evals/heldout-v2.jsonl`, open http://localhost:8765, enter your name and go through them. Choices are saved as you go. Questions marked as wrong need fixing and a second check. Only the owner does this.
7. **Deploy.** Done on 2026-12-23. The daily and weekly GitHub jobs are switched off until their secrets are set. The daily one runs `filings purge`, which keeps the site's promise to delete questions after 30 days, so it must run by 2027-01-22. Then connect Claude to `/mcp` and try search, draft and check.
8. **Release run,** once, with `--questions evals/heldout-v2.jsonl --limit 0`. Read each text answer next to its expected answer, since the score can't judge wording. Extra facts in an expected answer aren't required. Then update `evals/published.json`, including any missed target.
9. **After a change to the design,** start the site and API, then run `node web/pictures.mjs` to make the link preview and the README's screenshots again.

## Deploying

`main` is protected. Every change needs a pull request, and `checks`, `tests`, `website`, `secrets`, `python`, `javascript (web)` and `javascript (tests/pg)` must pass. This applies to the owner too. If a job in `.github/workflows` is renamed, rename it in the branch rule as well, or nothing can be merged.

Two Vercel projects build from this repository on every push to `main`: `goldirham-filings` (website) and `goldirham-filings-api` (API and MCP).

| Project | Root folder | Settings |
| --- | --- | --- |
| API and MCP | the repository root | `DATABASE_URL` (the website's role), `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GROQ_HAS_NO_BILLING`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ON_FREE_PLAN`, `SESSION_SECRET`, `PROXY_TOKEN`, `SITE_ORIGIN`, `API_HOSTS` (its own host name) |
| Website | `web` | `API_ORIGIN`, `PROXY_TOKEN`, `MCP_URL` |

If `/mcp` answers 421, its host name is missing from `API_HOSTS`.

### Database roles

`filings migrate` creates two group roles. Make one login for each in Neon's SQL editor, with your own passwords:

```sql
CREATE ROLE website LOGIN PASSWORD '...' IN ROLE filings_app;
CREATE ROLE loader LOGIN PASSWORD '...' IN ROLE filings_ingest;
```

The website uses `website`, which can't change filings. The daily job uses `loader`.

### GitHub secrets

`INGEST_DATABASE_URL`, `DATABASE_URL`, `OPENROUTER_API_KEY`, `SEC_CONTACT`, `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. Also set the variable `CLOUDFLARE_ON_FREE_PLAN` to `true`. If you buy $10 of OpenRouter credit, set the variable `FREE_REQUESTS_PER_DAY` to 1000 here and in Vercel. Nothing else changes.

## When something goes wrong

| You see | Do this |
| --- | --- |
| An issue titled "A configured AI model needs attention" | Replace that model in `ANSWER_MODELS` after an evaluation run |
| Every answer says the quota is used up | It resets at midnight UTC. Everything except AI answers keeps working |
| "SEC refused the request" | Check `SEC_CONTACT` |
| A filing is listed as one section | The parser couldn't place every part with confidence, so it left the report whole. Search still works. Check `ANNUAL_HEADINGS` and `OWN_HEADINGS` in `filings/parse.py` against the report's contents list |
| "Package security" fails | A package has a known problem. The log names it and the version that fixes it. Update it with `uv lock --upgrade-package NAME`, or `npm update NAME` in `web` |

## Tests

| Command | Checks |
| --- | --- |
| `uv run pytest` | Everything in Python, with no live model |
| `npm test --prefix web` | The website on desktop and phone, with the API and site running. Start the API with `OPENROUTER_API_KEY` empty, or the tests spend real quota |
| `uv run filings prepare` | Before release: a day's indexing and model testing within the free allowance |
| `uv run filings eval check --questions evals/heldout-v2.jsonl` | Whether every source of the release questions is still in the filings |
| `uv run filings eval retrieval --words` | Search quality on every loaded filing, by words only. It asks no model, so it's free |
| `uv run filings eval retrieval` | The same with search by meaning, once passages are ready for it. Each new question spends one free request |
