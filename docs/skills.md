# Agent skills used

Public skills found on GitHub, read in full and scanned for hidden or risky instructions before use. They guided the work. None is copied into this repository, because two of the sources state no licence.

| Skill | Source and commit | Where it was used |
| --- | --- | --- |
| mcp-builder | [anthropics/skills](https://github.com/anthropics/skills) `719bc4d` | Read-only annotations, output schemas, and errors that say what to do next |
| frontend-design | [anthropics/skills](https://github.com/anthropics/skills) `719bc4d` | A design drawn from filings themselves: Times-like type for filing text, a highlighter for quotes |
| openrouter-models | [OpenRouterTeam/skills](https://github.com/OpenRouterTeam/skills) `8df47ee` | Reading prices, features and expiry dates from the catalogue |
| openrouter-oauth | [OpenRouterTeam/skills](https://github.com/OpenRouterTeam/skills) `8df47ee` | The sign-in flow. It keeps keys in browser storage. We use an encrypted HttpOnly cookie instead |
| neon-postgres | [neondatabase/agent-skills](https://github.com/neondatabase/agent-skills) `e9c49e3` | Pooled address for the app, direct address for migrations |
| fastapi | [fastapi/fastapi](https://github.com/fastapi/fastapi) `7cc661e` | Typed parameters and built-in event streams |
| property-based-testing | [trailofbits/skills](https://github.com/trailofbits/skills) `c8b8821` | Tests for offsets, quote matching and word differences. They found one real bug |
| modern-python | [trailofbits/skills](https://github.com/trailofbits/skills) `bdf72dd` | `pip-audit` for known problems, the seven-day wait before updates, and `zizmor` for the workflows |
| dependabot | [github/awesome-copilot](https://github.com/github/awesome-copilot) `9fd4597` | Grouped weekly updates across Python, JavaScript and GitHub Actions |
| test-driven-development | [obra/superpowers](https://github.com/obra/superpowers) `522986d` | Writing each test first and watching it fail. One failure showed that "What did NVIDIA say about it?" found nothing |
| verification-before-completion | [obra/superpowers](https://github.com/obra/superpowers) `522986d` | Running each check again before saying that it passes |
| xbrl | [maragudk/fabrik](https://github.com/maragudk/fabrik) `e59196e` | Reading tagged figures: resolve prefixes by address, keep scale apart from rounding, expect tags inside tags and the same figure twice |
| create-readme | [github/awesome-copilot](https://github.com/github/awesome-copilot) `72b50b3` | A short front page that shows the product first |
| github-release | [github/awesome-copilot](https://github.com/github/awesome-copilot) `72b50b3` | A change history in plain words, for users. The owner approves the version and publishes it |

`postgres-hybrid-text-search` from [timescale/pg-aiguide](https://github.com/timescale/pg-aiguide) `973ba41` was read and not used. It needs a Postgres extension that it says isn't ready for production, and it suggests a model that re-sorts results, which the first version tested and rejected.

Vercel's own `vercel-services` skill was read too. See "Two Vercel projects" in [decisions](decisions.md).
