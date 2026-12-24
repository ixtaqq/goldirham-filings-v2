# Goldirham Filings

**[Open the website](https://goldirham-filings.vercel.app)** · [Use it in Claude](#use-it-in-claude) · [How accurate it is](https://goldirham-filings.vercel.app/accuracy)

Ask about a company's SEC filings and get a short answer in which every sentence sits beside the exact words that support it. When the filings don't contain the answer, it says so and shows the closest thing they do contain.

![A question about NVIDIA's Data Center revenue. A line joins the answer to the reported figure, $89,023 million, in the 10-Q.](docs/images/answer.png)

**Status: a preview.** The website and the Claude tools are online, with 96 filings from 12 companies. The final test of AI answers runs once, just before release, and hasn't been run. The owner has checked its 60 questions. See [what is left](docs/runbook.md#what-is-left).

It runs on free hosted services only. It has no local model, and no code path that can make a paid call.

## What you can ask

These need no AI model, so they always work the same way:

| Question | Answer |
| --- | --- |
| What was AWS revenue in the quarter ended September 30, 2026? | The figure Amazon reported, with a link to the filing |
| How much did NVIDIA's Data Center revenue grow in the quarter ended July 26, 2026? | Both figures and the change |
| What was Intel's revenue for the quarter ended March 31, 2027? | That it holds no such filing, and which one is the newest |

The [Compare page](https://goldirham-filings.vercel.app/compare) needs no AI either. It shows every reworded, new and removed paragraph between two filings, the biggest first.

Other questions, such as "What changed in Micron's risk factors since last year?", use free AI models on OpenRouter, with Groq's free plan as an optional second provider. The free plans allow only a few AI answers a day, shared by all visitors, and the models are sometimes busy. The site says so when that happens, and for a question like this one it shows the list of changes instead.

| Compare two filings | Read the words in the filing |
| --- | --- |
| ![Micron's risk factors in two filings, with removed words struck out and new words underlined](docs/images/compare.png) | ![A passage highlighted in Micron's 10-K, with a link to the original on EDGAR](docs/images/filing.png) |

**Companies:** NVIDIA, AMD, Broadcom, Microsoft, Amazon, Alphabet, Meta, Intel, Micron, Applied Materials, Lam Research and KLA. The [coverage page](https://goldirham-filings.vercel.app/coverage) lists every filing and the known gaps.

This isn't investment advice.

## Use it in Claude

Add this address to Claude as a custom connector. It needs no key and no sign-in:

```
https://goldirham-filings-api.vercel.app/mcp
```

Then ask, for example, "What was NVIDIA's revenue for the quarter ended July 26, 2026?" The answer should be $96,221 million.

Claude gets six tools. All of them only read:

| Tool | What it does |
| --- | --- |
| `search_filings` | Finds passages by words and by meaning |
| `get_passage` | Gives a passage's exact text and its link to the SEC's site |
| `get_financial_fact` | Gives a reported figure, for a company or one part of it |
| `compare_filings` | Shows what changed between two filings |
| `list_coverage` | Lists the companies and filings it holds |
| `check_answer` | Tests a drafted answer against its quotes and figures before you see it |

## How it works

```mermaid
flowchart TD
    Q[Your question] --> S[Code works out the company, period and kind of question]
    S -->|A reported figure| F[Take it from the filing's own tagged figures]
    S -->|Anything else| P[Search the filings by words and by meaning]
    P --> M[A free AI model drafts short sentences with quotes]
    M --> C{Code checks each quote, number, company and period}
    C -->|Passes| A[The answer, beside its proof]
    C -->|Fails once| R[The model may repair it]
    R --> C
    C -->|Fails again| D[The sentence is dropped]
    F --> A
```

It runs on Python and FastAPI, Postgres with pgvector on Neon, Next.js, and two Vercel projects. Cloudflare's free plan turns text into vectors, so search also works by meaning.

## How an answer is checked

Code, not a model, decides whether a sentence is shown:

1. Its quote must be in the passage, word for word.
2. Every number must be in that quote or come from a reported figure.
3. The company, period and length of time must match the question. A nine-month total can't stand in for a quarter.
4. A comparison needs evidence from both filings.

A sentence that fails gets one repair, then it is dropped. These checks prove the quote is real and the numbers match. They can't prove the sentence follows from the quote.

## How good it is so far

Only search has been measured. These are 59 practice questions on all 96 filings, on December 24, 2026:

| How the question is worded | Accepted passage in the top 10 | Average rank score (MRR) |
| --- | --- | --- |
| In the filing's own words | 94% | 0.709 |
| In everyday words | 64% | 0.360 |

These questions were also used to tune the search, so expect lower scores on new ones. They cover 5 of the 12 companies.

This is a rebuild of an earlier version, which isn't public. On December 23, 2026, both searched the same 96 filings for the same 41 questions. The accepted passage was in the top 10 for 78% with the first version and 85% with this one. This version couldn't search by meaning yet. Scores for the answers themselves come with the release test.

## Try it on your machine

You need Python 3.13 with [uv](https://docs.astral.sh/uv/), and Node 22. You don't need keys or Docker.

```powershell
uv sync
```

```powershell
npm install --prefix tests/pg
```

```powershell
npm install --prefix web
```

Copy `.env.example` to `.env`, and `web/.env.example` to `web/.env.local`. In `.env`, set:

```
DATABASE_URL=postgresql://postgres@127.0.0.1:5499/postgres?sslmode=disable
```

Start a small Postgres in one terminal. It keeps nothing after you close it:

```powershell
node tests/pg/server.mjs 5499
```

Load 11 saved filings in another:

```powershell
uv run filings migrate; uv run filings sample; uv run filings examples
```

Start the API and the website, each in its own terminal, then open http://localhost:3000:

```powershell
uv run uvicorn filings.api:app --port 8000
```

```powershell
npm run dev --prefix web
```

On Windows, a project folder with a very long path can stop Python packages from loading ("The filename or extension is too long"). Set `UV_PROJECT_ENVIRONMENT` to a short folder such as `C:\venvs\filings`.

## How it was built

This project was built with [Claude Code](https://claude.com/claude-code), Anthropic's coding agent. The owner set the goals, made the decisions and checked the 60 release questions by hand.

## More

- [Runbook](docs/runbook.md): deploying, daily jobs, and what is left
- [Decisions](docs/decisions.md): what was measured, chosen and rejected
- [Preflight](docs/preflight.md): what was confirmed about each free service
- [Providers](docs/providers.md): what each service receives
- [Skills](docs/skills.md): the agent skills used to build this
- [Security](SECURITY.md): how to report a problem

The code is under the [MIT License](LICENSE).
