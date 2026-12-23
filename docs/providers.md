# What each service receives

Read on 2026-12-23. Policies change, so read them again before adding a model or a company.

## AI services

| Service | Receives | Keeps it? | Trains on it? | Source |
| --- | --- | --- | --- | --- |
| OpenRouter, which passes requests on | The question, public filing text and public figures | Not unless the account owner opts in. It keeps a small anonymous sample to sort requests by topic, and counts such as length and time | No | [Privacy policy](https://openrouter.ai/privacy), December 2, 2026, and [data collection](https://openrouter.ai/docs/guides/privacy/data-collection) |
| Particle AI, which runs `particle-1` | The same | No. It keeps technical records, such as time and length | No, unless the customer opts in | [Privacy policy](https://particle.ai/privacy/) and [terms](https://particle.ai/terms/), August 25, 2026 |
| Prime Intellect, which runs `intellect-4` | The same | No, says OpenRouter's table. Its own terms don't say | No | [Terms](https://www.primeintellect.ai/terms-of-service), November 4, 2026 |
| Cloudflare, which runs the model for search by meaning | The question and public filing text | No, once the request is done | No | [Data usage](https://developers.cloudflare.com/workers-ai/platform/data-usage/), October 16, 2026 |
| Groq, switched off | Nothing now. The same, if it is switched on | Not by default. Up to 30 days when it looks into a fault or misuse, which the account owner can turn off | No | [Your data](https://console.groq.com/docs/your-data), no date, and [agreement](https://console.groq.com/docs/legal/services-agreement), June 22, 2026 |

OpenRouter's [table of providers](https://openrouter.ai/docs/guides/privacy/provider-logging) lists Particle AI, Prime Intellect and Groq as keeping nothing and not training. What we can't confirm: its separate list of addresses that keep nothing has only the paid versions of `particle-1` and `intellect-4`, not the free ones. Particle AI also describes free services as being for testing. We found no rule against public use. So the website still asks people to leave out personal details.

### Not used: NVIDIA

NVIDIA's free models were first in line for answers, and the only ones set up for search by meaning. Its [trial terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf) of September 19, 2025 allow trials and testing, not live use (1.2 and 1.4), and let it use what it receives to improve its AI models (3.3). The code refuses to call them. Cloudflare replaced them for search.

## Other services

| Service | Receives | Why |
| --- | --- | --- |
| Neon | Filings, figures, saved questions and answers | Our own database |
| Vercel | Web traffic, including addresses | Our own hosting |
| SEC | Our contact name and email, and which filings we fetch | Required by SEC |

An AI service never gets a visitor's address, or anything about who asked.

A visitor who connects their own OpenRouter account spends their own free quota for answers, and their own OpenRouter settings apply. Search still uses our Cloudflare account, which never gets their key. Their key stays in an encrypted cookie in their browser for eight hours. It is never written to the database or logs, and their questions aren't saved.
