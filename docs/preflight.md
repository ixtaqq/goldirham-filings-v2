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
| SEC access | `data.sec.gov` answers. `www.sec.gov`, which holds the filings, refuses requests without a real contact |
| Vercel's Python settings | Confirmed in its docs: `[tool.vercel] entrypoint`, and `functions` keyed by the entrypoint file |
| One live chat call and one live embedding call | **Not checked.** Needs an OpenRouter key |
| Vector size, and the largest batch that works | **Not checked.** Same reason. The schema accepts any size |
| Do embedding requests use up the daily quota? | **Not checked.** The code assumes they do |
| What free providers keep or train on | **Not checked.** The site tells visitors they may keep questions |
| Is Vercel's free plan for non-commercial use only? | **Not confirmed.** Two searches of its docs found nothing. Read its terms before earning money from this |
