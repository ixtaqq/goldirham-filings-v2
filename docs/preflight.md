# Preflight

Checked on 2026-12-23. "Not checked" means nobody has confirmed it, so don't rely on it.

| Question | Result |
| --- | --- |
| Do the four answer models exist, at a price of zero, with structured output? | Yes, in OpenRouter's live catalogue: `nemotron-3.5-super-vl`, `particle-1`, `intellect-4` and `glm-5.3`, all `:free` |
| Does any of them expire soon? | `glm-5.3:free` is listed to go on 2027-01-07, so it isn't on the ladder |
| Do free embedding models exist? | Yes: `nemotron-3.5-embed-1b:free` and `-8b:free`, with 32K context |
| OpenRouter's free limits | 20 requests a minute and 50 a day, or 1,000 a day after $10 of credit was ever bought |
| Groq's free limits for `gpt-oss-120b` | 10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 a day |
| Neon's free plan | 1 GB a project, 100 compute hours a month, sleeps after 5 minutes, has `pgvector` |
| Supabase instead of Neon | No room: both free projects are in use |
| SEC access | Works with the owner's contact. All 12 company numbers match SEC's list. Without a real contact, `www.sec.gov` refuses requests |
| The parser on SEC's real pages | 24 filings, two from each company, were compared with the originals using a different HTML reader. We hold at least 92% of the words in each. Every large gap comes before the first Item: cover page, contents, definitions, introduction and the forward-looking notice. Page headers are left out too |
| Stored figures against the filings | 12,838 tagged figures match. 87 are the same number rounded in the text. None differ. Six recent ones aren't in SEC's data feed. Figures from before 2024 are kept only for the names people can ask about |
| Newest revenue for each company | All 12 match the total line of the income statement |
| Space on Neon's free plan | About 105 MB of 1 GB, before vectors |
| Speed against Neon | From the owner's PC in Asia, 4 to 9 seconds, because each trip to Virginia takes about 250 ms. **Not measured** from Vercel |
| Vercel's Python settings | Confirmed in its docs: `[tool.vercel] entrypoint`, and `functions` keyed by the entrypoint file |
| One live chat call | Works. `nemotron-3.5-super-vl:free` and `particle-1:free` both answered with valid structured output, at a charge of $0 |
| One live embedding call | **Failed.** Both free embedding models are down at the provider: the 8b one replied "DEGRADED function cannot be invoked", and the 1b one didn't reply in 50 seconds. Try again before relying on them |
| Do refused requests use up the daily quota? | It seems not. Its count roughly matched the requests that worked (48 used after about 49), and it can lag by a few. The code still counts every attempt |
| Where to see the real count | `GET /api/v1/key` returns `free_model_daily_requests` with used, limit and remaining |
| How often are free models busy? | Often. `particle-1` and `intellect-4` replied 429 to back-to-back requests, with a 1-second wait suggested. `nemotron-3.5-super-vl` never did in 48 |
| Vector size, and the largest batch that works | **Not checked.** Needs a working embedding model. The schema accepts any size |
| Do embedding requests use up the daily quota? | **Not checked.** The code assumes they do |
| What free providers keep or train on | Checked on 2026-12-23, see [providers.md](providers.md). NVIDIA's free models are for trials only, so they are no longer used |
| Is Vercel's free plan for non-commercial use only? | **Not confirmed.** Two searches of its docs found nothing. Read its terms before earning money from this |
