# Goldirham Filings

**[Open the website](https://goldirham-filings.vercel.app)** · [What changed](CHANGELOG.md) · [How decisions were made](docs/decisions.md)

Ask about a company's SEC filings and get a short answer in which every sentence sits beside the exact words that support it. When the filings don't contain the answer, it says so and shows the closest thing they do contain.

It runs on free hosted services only. It has no local model, and no code path that can make a paid call.

![A question about NVIDIA's Data Center revenue. A line joins the answer to the reported figure, $89,023 million, in the 10-Q.](docs/images/answer.png)

**Status: a preview, before the release test.** 96 filings from 12 companies are loaded, and a free model has answered test questions. The owner has checked the 60 release questions. The release test runs once, just before release, and hasn't been run. See [what is left](docs/runbook.md#what-is-left).

## What it does

| Surface | What you get |
| --- | --- |
| Website | Ask a question, compare two filings paragraph by paragraph, see coverage and accuracy |
| MCP server at `/mcp` | Six read-only tools for Claude and other clients, including `check_answer`, which tests a drafted answer before you see it |
| Command line | Loading, embedding, asking and evaluating |

Some answers need no AI at all: a company's figures, figures for one part of it such as AWS, growth between two periods, what changed between two filings, and "nobody filed that". The rest use free models on OpenRouter, with Groq's free plan as an optional second provider.

| Compare two filings | Read the words in the filing |
| --- | --- |
| ![Micron's risk factors in two filings, with removed words struck out and new words underlined](docs/images/compare.png) | ![A passage highlighted in Micron's 10-K, with a link to the original on EDGAR](docs/images/filing.png) |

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

It runs on Python and FastAPI, Postgres with pgvector on Neon, Next.js, and two Vercel projects.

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

## How an answer is checked

Code, not a model, decides whether a sentence is shown:

1. Its quote must be in the passage, word for word.
2. Every number must be in that quote or come from a reported figure.
3. The company, period and length of time must match the question. A nine-month total can't stand in for a quarter.
4. A comparison needs evidence from both filings.

A sentence that fails gets one repair, then it is dropped. These checks prove the quote is real and the numbers match. They can't prove the sentence follows from the quote.

## First version and this version

This is a rebuild of an earlier version, which isn't public.

| Measured | First version | This version |
| --- | --- | --- |
| Right passage in the top 10, on the same 41 questions and 96 filings | 78% | 85% |
| Average rank score (MRR), same questions | 0.525 | 0.596 |
| Answerable questions wrongly declined | 2 of 21 | Not measured yet |
| Unanswerable questions declined | 2 of 4 | Not measured yet |
| Citations from an accepted source | 61% | Not measured yet |

The search scores are from December 23, 2026, before this version could search by meaning. The words that search ignores were chosen by looking at these questions, so expect a smaller lead on new ones. The [accuracy page](https://goldirham-filings.vercel.app/accuracy) has the newest scores. The answer scores come with the release test, which uses different questions, so they won't be directly comparable.

## How it was built

This project was built with [Claude Code](https://claude.com/claude-code), Anthropic's coding agent. The owner set the goals, made the decisions and checked the 60 release questions by hand.

## More

- [Changes](CHANGELOG.md): what is new, in plain words
- [Runbook](docs/runbook.md): deploying, daily jobs, and what is left
- [Decisions](docs/decisions.md): what was measured, chosen and rejected
- [Preflight](docs/preflight.md): what was confirmed about each free service
- [Providers](docs/providers.md): what each service receives
- [Skills](docs/skills.md): the agent skills used to build this
