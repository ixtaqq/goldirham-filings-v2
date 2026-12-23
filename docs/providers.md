# What each service receives

| Service | Receives | Its policy on keeping data |
| --- | --- | --- |
| OpenRouter, and the company running the chosen free model | The question, public filing text and public figures | Not checked. Assume it is kept and may be used for training |
| Groq | The same, when it is the fallback | Not checked. Assume the same |
| Neon | Filings, figures, saved questions and answers | Our own database |
| Vercel | Web traffic, including addresses | Our own hosting |
| SEC | Our contact name and email, and which filings we fetch | Required by SEC |

Never sent anywhere: a visitor's address, or anything about who asked.

Before launch, read the data policy of each model's provider on its OpenRouter page and fill in the table.

A visitor who connects their own OpenRouter account spends their own free quota. Their key stays in an encrypted cookie in their browser for eight hours. It is never written to the database or logs, and their questions aren't saved.
