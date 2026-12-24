# Changes

What changed for people who use the site or the Claude tools. [Decisions](docs/decisions.md) has the reasons and the measurements. The layout follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 0.1.0, not released yet

The first release. It comes before the release test of AI answers, so treat those as a preview.

### Added

- Answers from 96 filings of 12 companies, with the filing's exact words beside each sentence.
- A comparison of two filings, paragraph by paragraph.
- Six read-only tools for Claude at `/mcp`. A search can set the company, form, dates and section exactly.
- Figures for one part of a company, such as AWS or NVIDIA's Data Center, without AI.
- A single quarter worked out from two longer totals, and marked as calculated.
- Thirteen more company figures, and total cash with short-term investments.
- Changes between two quoted numbers, worked out by code and not by the AI model.
- "Since last quarter" uses a new annual report, and says so.
- "Revenue in 2025" means the company's own fiscal year, and the answer says when that year ended if it isn't in December.
- Search by meaning as well as by words, on Cloudflare's free plan.
- A picture and a title when a link to the site is shared.
- A weekly check that fails when a real question gets no real answer.

### Fixed

- A question about AWS or Azure was answered with all of Amazon's or Microsoft's revenue.
- Intel's reports were kept in one piece, so a quote could only be traced to the whole report. They are now split into sections.
- A question typed before the page had loaded was lost.
- The site said the filings don't answer a question when the AI model's answer had only failed the checks.
- The Claude tools gave net income for "gross profit" and "operating profit", and revenue for "cost of sales". A name they don't know now gets the list of names.
