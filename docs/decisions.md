# Decisions

Newest first. Unless an entry says otherwise, search numbers come from the 39 questions in v1's set whose accepted quotes are all in the 11 saved filings. The same questions were used for tuning, so expect lower numbers on new ones.

## 2026-12-24: "Revenue in 2025" means the company's fiscal 2025

Only "fiscal 2025" was read as a year. "What was Intel's revenue in 2025?" fell back to the newest report, from September 2026.

A year on its own now picks that fiscal year's 10-K, for questions about a figure. Fiscal years are what companies report, and a calendar year would have to be added up from quarters that some filings don't give. When a fiscal year doesn't end near December, the answer says when it ended.

A year without a 10-K is declined when the question asks only for that year's figure. In any other question it is ignored, so "debt due in 2027" still searches the newest filing.

One release question picks other filings than before. It asks about a year with no filing, so declining it is right. It wasn't used to choose this rule.

## 2026-12-24: Shared links show a picture, and search engines skip filing text

The preview picture is a saved file, not one drawn for each visit. It needs no extra code on the server, and `web/pictures.mjs` makes it again from the running site.

Search engines are asked to skip `/evidence` and comparisons. There are more than 15,000 passages, every page view uses the free database, and the SEC already publishes the text. Apps that draw link previews are allowed everywhere, so a shared passage still gets its picture.

## 2026-12-24: The weekly check can no longer pass on a saved answer

The weekly job asked three questions with `filings ask`. That command reuses a saved answer when no filing has changed, so the job could pass with every model down. It also passed when an answer was refused or empty.

`filings live` asks the same three questions, never uses a saved answer, and fails unless each gets an answer with a quote. It asks all three before failing, so one run shows everything that is broken. GitHub emails the owner about a failed run.

A refusal can also be a weak free model on a bad day, so one failed run is a reason to look, not proof of a fault.

## 2026-12-24: The visitor limit stays approximate for now

Each server counts requests on its own, so a burst spread over several servers can go past 60 a minute. An exact limit needs a shared count, which means a database write for every page request.

It can wait. The limits that protect the free AI allowance are already counted in the database, and nothing on the site can cost money. Vercel's free plan keeps logs for one hour, and the hour checked on 2026-12-24 held 2 log lines. That is too little to judge by, so each refused visitor now leaves a line in the log, without the address. Make the limit exact when those lines show real bursts.

## 2026-12-24: Exact filters for the search tool Claude uses

`search_filings` guessed the company and period from the query alone. Claude can now also set `ticker`, `form`, `period_from`, `period_to` and `section`.

- **Filters are exact.** Nothing outside them is returned, and a section with no match gives an empty list, not another section's text.
- `1A` and `II-1A` are the same topic in the two forms, so either finds both. A filing kept in one piece is still searched.
- With `ticker` set, another company in the query is only a subject: "competing with NVIDIA" in AMD's filings.
- When nothing fits, the error says what is covered: "The index has no NVIDIA filing for a period that ended on or before 2020-12-31. Covered: 8, for periods that ended from ... to ...".

All filters are optional, so a query alone works as before.

## 2026-12-24: "Since last quarter" includes a new annual report

Nobody files a 10-Q for the last quarter of a year. So in December 2026 "What changed in Broadcom's risk factors since last quarter?" compared two 10-Qs and left out the 10-K filed that month.

- When a company's newest filing is a 10-K, text and balances such as inventory are now compared between it and the 10-Q before it.
- Amounts over a period, such as revenue, still compare the two newest 10-Qs. So do everyday names for them, such as sales and profit. A year can't be compared with a quarter, and a 10-K gives no separate figure for the last quarter.
- Either way, the answer says which it did.
- A question that names 10-Qs still compares 10-Qs.

No practice or release question picks other filings than before.

## 2026-12-24: Intel's annual reports are split by their own index

Intel's 10-Ks have no Item headings, and their parts change order from year to year. They were kept whole, so "risk factors" searched all 500,000 characters. Parser `v2.4` now splits both into 12 parts.

- It uses the report's own contents list and its "Form 10-K Cross-Reference Index", which gives the pages of each Item. Nothing is guessed. Every heading in the contents must be on a page the index gives its Item, and appear in the body once, in the listed order. If one doesn't, the whole report stays in one piece.
- A part printed in two places is one section: "Sales and Marketing" comes after the risk factors in the 2024 report, and is stored with Business.
- The index gives some pages to two Items. Pages 13 to 20 of the 2024 report are both Business and Management's Discussion. They go where the report's own heading puts them.
- Legal proceedings are a note to the statements, so they stay in Item 8. Trading plans (Rule 10b5-1) go to Item 9B, though the index doesn't list them.
- The cover and the warning about forecasts are left out, as in every other filing.

All 96 filings were split with the old and the new parser. Only Intel's two changed. Migration `0006` marks the others as current, so their embeddings are kept. Intel's two need 641 new ones, which fits in a day's free allowance.

Release questions 25 and 49 quote one of these reports. Only the name of the section changed for them, so their checks were cleared and **the owner has to check both again**. `eval check` finds every source of all 60.

## 2026-12-24: Code works out the change between two quoted numbers

In a practice run a model wrote "an increase of 200 employees" by subtracting two headcounts itself. That was right, and still refused, because a model's arithmetic can't be trusted. Now the model points at the two numbers it quoted and code subtracts them. The answer says "This is calculated: 6,200 less 6,000" and shows both quotes.

Code refuses unless both numbers:

- are stated in a sentence, not a table, that has no other number like them;
- come from an earlier and a later filing of the same company;
- have the same unit, cover the same length of time, and belong to their own filing's period;
- sit in sentences that say nearly the same thing, both naming what the claim is about.

It also refuses limits ("over 5,000"), forecasts, numbers that are changes already, a claim that has the direction wrong, and changes of five times or more. KLA's ten-for-one share split would otherwise read as a 900% rise.

**How the rules were tested:** every sentence in each filing against every sentence in the company's next filing and the one a year later, for all 96 filings, with the claim worded as leniently as possible. The first version accepted 6,090 pairs, many of them wrong, such as note numbers. The final one accepts about 650, nearly all the same sentence with a new number. All accepted pairs whose wording differs were read. About 5 of the 65 or so compare different things, such as two separate losses. In real use the claim must also name what is counted, in words both sentences contain.

**Changed after review:** euros are no longer set against dollars. A count of things sold, hired or bought must say what time it covers, because a 10-K's year against a 10-Q's quarter gave a false fall of 70%. Staff and customers can still be compared, because a company has that many on a day. "May 31" was read as "may", which refused good sentences from Micron, Broadcom and NVIDIA. Letting them in also let in Broadcom's "two fiscal quarters" against "three fiscal quarters", so lengths counted in quarters are now read. The same test over all 96 filings accepted 648 pairs before and 699 after: 58 came and 7 went. The 10 new pairs whose wording differs were read. Nine compare the same thing, and one sets notes "repaid and redeemed" against notes "redeemed". Of the 7 lost pairs, 3 were wrong: they set Microsoft's six-month "12 points from our AI services" against a quarter or nine months. The other 4 were right and are now refused, which is the safer mistake.

**Not measured:** how often the free models use it. The day's free allowance was spent, so no model has seen the new prompt (`answer.v3`) yet.

## 2026-12-24: Understand more plain questions, but still only plain ones

A question is plain only when every word in it is explained. More words now are:

- **The site's own.** If an answer says "inventory was $X as of July 26, 2026", asking for that must work. A test asks for every known figure of the 11 saved filings in the site's own words, and none needs AI.
- **Practice questions' wordings:** "per its 10-Q for that quarter", "how did it compare with a year earlier", "by what percentage", "go up", "hold".
- **Everyday words:** sales, profit, net loss.
- **13 more figures**, each with its own tag, such as stock-based compensation, current assets and dividends per share. They count only when they explain the whole question, so a question about goodwill in general is still read as before.
- **Cash and short-term investments.** Where a company prints this total without tagging it, code adds the two lines of one balance sheet and says so. 66 of the 96 filings have both lines. In 49 of those the text gives the total too, and it matched every time. NVIDIA (since January 2026), Broadcom, Lam and KLA don't tag the second line, so they still go to AI.

"As of" a date now picks the filing whose period ends that day, and no filing when none does. Among the release questions, one is now answered without AI for this reason, and two more search one filing per company instead of all. That came out of comparing which filings each question picks before and after. No release question was answered or scored, and no wording was added for them.

## 2026-12-24: Work out a single quarter from two longer totals

This replaces "When a quarter isn't reported alone, say so" below. Cash flow is often reported only for the year to date. Asked for one quarter, code now takes nine months less six, or six less three. The answer says "This is calculated", shows both reported totals with their filings, and names the tag the figure covers.

- **Checked against companies' own numbers:** in 372 cases, a 10-Q of the 12 companies reports the quarter as well as the totals. Subtracting gave the same number in 347 of them and was within $2 million, which is rounding, in the other 25.
- **What it adds:** 112 quarters, for capital expenditures, operating cash flow and share repurchases.
- **It refuses** when either total was ever restated or is missing, when the two start on different days, use different tags or different units, and for balances and per-share figures. It also refuses a negative payment. Two real quarters are refused: Alphabet's share repurchases for the first six months of 2025 were $28,706 million when first filed and $28,306 million a year later.
- **Not the fourth quarter.** A year less nine months isn't offered. That question is still declined, with the full year shown.
- **It covers one tag, not a company's own wider total.** Meta's quarter to September 30, 2026 comes to $33,942 million. Meta's text says $34.91 billion, because it adds payments on finance leases. That is why the answer names the tag.
- "In Q3 2026" now means the quarter. It used to give the nine-month figure, labelled as nine months.

## 2026-12-24: Read the figures for parts of a company from the filing itself

SEC's company facts only cover whole companies, so "What was AWS revenue?" had no figure behind it. The filings do tag these numbers in their own HTML (inline XBRL). `filings/parts.py` reads them, and `part_facts` stores them apart from company figures, so one can't be picked up as the other.

- **Checked on all 96 filings of all 12 companies:** 4,267 figures. Every value is in the filing's visible text. 3,910 of them have the part's name in the same table row or the 25 lines above. Another 268 belong to "Other" and similar names, which no question is matched to. The remaining 89 are in tables that put a short name in the column heading, or no name nearby.
- **Only whole parts.** A figure for AWS in one country is left out. So is one tagged twice with different values.
- **Names come from the filing's label file:** "AWS" and "Amazon Web Services" both work. Three names are added by hand: "Google Search", "YouTube", and the short column headings CCG and DCAI.
- **One name can mean two figures.** KLA's PCB and Component Inspection is a segment ($242 million in the quarter ended September 30, 2026) and a product line ($168 million). The answer gives both and says which is which.
- **A plain question gets the reported number without AI.** Anything more goes to the model with the part's figure beside the company's. A new check refuses a sentence that gives a part the whole company's figure, or the reverse.
- **Practice questions:** of the 68, `lookup-020` (how much AWS sales grew) is now answered without AI: +36.8%, where the filing says 37%. `unanswerable-008` asked for a quarter that has since been filed, so it now asks about 2027. No answer score has been run on this yet.
- **Not covered:** parts a company names but doesn't tag, such as Broadcom's AI revenue, and shares or percentages of the total.
- **Loading it:** apply migration 0005 before this code goes live, then run `filings ingest`. It reads each filing once more, but keeps every passage and vector.

## 2026-12-24: AWS isn't Amazon

Asked for AWS revenue in the quarter ended June 30, 2026, the live site gave all of Amazon's: $200,606 million. "Azure" gave all of Microsoft's. Both were stored as other names for the company, so nothing in the question looked unexplained. They are now stored as names of a part. They still show which company is meant, but the company's total no longer answers for them.

## 2026-12-24: Test search with everyday wording, and let meaning count half as much as words

The practice questions borrow the filings' own words, so 93% was too hopeful. `evals/dev-everyday.jsonl` asks the same 59 questions the way a visitor might: "How many people work at Alphabet?" instead of "employees". The accepted quotes are the same. The questions were written and saved before any search was run on them. The AI that builds this project wrote them, not visitors.

Two things changed in search by meaning:

- A question is turned into a vector without the words that only pick a filing, such as "in its 10-Q for the quarter ended June 30, 2026". The search has already used those to choose the filing.
- A place in the ranking by meaning now counts half as much as the same place in the ranking by words. It was a quarter.

| All 96 filings, 59 questions: Recall@10 / Recall@8 / MRR | Filing's wording | Everyday wording |
| --- | --- | --- |
| Words only | 0.884 / 0.873 / 0.666 | 0.497 / 0.410 / 0.267 |
| Whole question, a quarter (before) | 0.932 / 0.890 / 0.681 | 0.619 / 0.571 / 0.351 |
| Whole question, half | 0.927 / 0.890 / 0.641 | 0.644 / 0.621 / 0.385 |
| Whole question, equal | 0.901 / 0.881 / 0.643 | 0.669 / 0.655 / 0.373 |
| Without the filing, a quarter | 0.938 / 0.893 / 0.718 | 0.613 / 0.585 / 0.331 |
| **Without the filing, half (kept)** | **0.938 / 0.912 / 0.709** | **0.638 / 0.616 / 0.360** |
| Without the filing, equal | 0.907 / 0.895 / 0.687 | 0.686 / 0.644 / 0.380 |

- **Why not equal weight:** it finds more for everyday wording, but less for the filing's wording. The kept setting is the only one we tried where none of the six overall scores fell.
- We also tried `topic_text`, which removes more words. At half weight it gives 0.932 / 0.901 / 0.676 and 0.655 / 0.616 / 0.381, so MRR falls on the filing's wording.
- On the 17 questions in v1's test split, nothing fell either: recall@10 stays at 0.922 and 0.637, and MRR goes from 0.646 to 0.681 and from 0.377 to 0.406. That is a rough check only, because the setting was chosen after seeing both sets.
- **What got better:** on the everyday set, `lookup-017` and `comparison-001` find more in the top 10. On the other, `cross-company-004` does.
- **What got worse:** the everyday `cross-company-002` finds less in the top 10, and `lookup-105` in the filing's wording drops out of the top 8.
- **Everyday wording is still weak.** On average, a question misses more than a third of its accepted passages in the top 10. Comparisons are weakest, at 0.278 on 9 questions.
- "Does Broadcom depend on only a few big customers?" used to return tax passages first, because "big" is rare in filings (the One Big Beautiful Bill Act). A passage about losing significant customers now comes first.
- `qwen3-embedding-0.6b` was tried again, on the 11 saved filings, 39 questions and the kept setting. It scored 0.957 / 0.949 / 0.732 and 0.688 / 0.688 / 0.333, against 0.966 / 0.957 / 0.797 and 0.701 / 0.701 / 0.387 for `bge-m3`. So `bge-m3` stays.

**The check in CI is replaced, not relaxed.** It used v1's stored vectors, from a model that visitors never use, and the older wording. On that check this change would have failed: recall@10 falls from 0.974 to 0.949, and MRR from 0.776 to 0.748. The new check uses the model visitors use, the passages as they are split today, and both wordings. On its 39 questions the change goes the other way: recall@10 stays at 0.966 and rises from 0.658 to 0.701 for everyday wording. The margin is still 2 points. `evals/make_vectors.py` makes its vectors, and the tests stop if the passages no longer match them.

## 2026-12-24: Search by meaning helps, at a quarter of the weight of words

Cloudflare's free `bge-m3` turned all 15,190 passages into vectors within one day's free allowance. Joined with word search at equal weight, it found a little more but pushed the right passage down the list. At a quarter of the weight, it is better on every overall measure, so that is what we use.

| `dev-v2.jsonl`, all 96 filings | Questions | Recall@10 | Recall@8 | MRR |
| --- | --- | --- | --- | --- |
| Words only | 59 | 0.884 | 0.873 | 0.666 |
| Meaning at equal weight | 59 | 0.901 | 0.881 | 0.643 |
| Meaning at half weight | 59 | 0.927 | 0.890 | 0.641 |
| **Meaning at a quarter** | 59 | **0.932** | **0.890** | **0.681** |

- v1's split gives a rough check on overfitting. On its 42 development questions, a quarter gives 0.905 to 0.937 recall@10 and 0.679 to 0.696 MRR. On its 17 test questions, it gives 0.833 to 0.922 and 0.636 to 0.646. These are still practice questions, and some of the 17 were in the earlier trial on 11 filings, so expect lower numbers on new ones.
- Five questions now find more of their sources in the top 10: `lookup-020`, `lookup-108`, `cross-company-001`, `cross-company-002` and `cross-company-006`. `comparison-009` still finds nothing.
- **What got worse:** `cross-company-004` finds less in the top 10, and `comparison-003` less in the top 8. Over the 6 cross-company questions, recall@10 rises from 0.694 to 0.833 but MRR falls from 0.626 to 0.413.
- We chose the model on the 11 saved filings, with 39 questions and the meaning at equal weight: `bge-m3` scored 0.953 and 0.682, `qwen3-embedding-0.6b` 0.923 and 0.674. At a quarter, Qwen3 had the better recall@10 (0.983 to 0.966) and `bge-m3` the better MRR (0.797 to 0.718). Only `bge-m3` was measured on all 96.
- The CI check uses v1's stored vectors and older wording. A quarter beat equal weight there too: 0.940 to 0.974 recall@10 and 0.769 to 0.776 MRR. Words alone still have the better MRR on that test, 0.786. The baseline for words and meaning is raised to match.
- One search by meaning takes 1 to 62 ms inside the database, so there is no need for a vector index.
- Without Cloudflare's key, or once its day is used up, search uses words only, as before.

## 2026-12-23: Stop using NVIDIA's free models

NVIDIA's terms for its free models allow trials, not a public site, and let it train on what it receives. They were first in line for answers and the only ones set up for search by meaning. The owner chose to replace them.

- Answers now come from `particle-1`, then `intellect-4`. Both were often busy in the preflight check, so more visitors may be asked to try again. We haven't measured how many.
- The gateway refuses NVIDIA's models on OpenRouter whatever the settings say.
- No passage had been prepared with NVIDIA's model, so nothing is lost. The daily task is paused.
- The website now names the companies that receive a question, before anyone asks. A test fails if a company is added to the list of models but not to the website and [providers.md](providers.md).
- Search by meaning moves to Cloudflare in its own change, once it has been measured.

## 2026-12-23: Prepare all passages first, compare the models later

The daily task used to share the free allowance between preparing passages and comparing models. The comparison is only fair on one version of the code, and Phase 2 of the improvements changes the prompts and checks, so early runs would have been thrown away. The task now spends 45 of the 50 requests on passages. They should be ready in about six days instead of twelve, and the comparison then runs on finished code with search by meaning.

## 2026-12-23: Name the quarter in the practice questions

Eighteen practice questions said "most recent" or "latest". Four companies have filed again since they were written, so nine of them now searched the wrong filing and three more searched an extra one. The other six would have broken at the next filing. `evals/dev-v2.jsonl` is the same 68 questions with the report named in those 18. Only the wording changed: the accepted quotes and answers are the same.

| Questions, all 96 filings, words only | Questions | Recall@10 / MRR |
| --- | --- | --- |
| `dev-v1.jsonl`, the old wording | 59 | 0.771 / 0.576 |
| `dev-v2.jsonl`, the quarter named | 59 | 0.884 / 0.666 |

Search itself is the same in both rows. The questions became fair, so this isn't an improvement in the product, and scores on the two files can't be compared with each other. Later changes are measured on `dev-v2.jsonl`.

- `uv run filings eval retrieval --words` repeats this at no cost. It names any question that leads to the wrong filing.
- `dev-v1.jsonl` stays as it is, because the CI check has saved vectors for its exact wording.
- `filings prepare` now compares models with the new file. No model had been compared yet.
- `cross-company-001` is still weak: it finds one of its three sources. A date in a question is matched against every company in it, so it also searches two reports it doesn't need.

## 2026-12-23: Don't search for words that only ask

"Many", "much", "according" and "report" are rare in filings, so ranking by rarity treated them as the subject of the question. They are now left out of the word search. If nothing else in the question matches, the whole question is searched, so a question that found something before still does.

| Test | Questions | Before: Recall@10 / MRR | After: Recall@10 / MRR |
| --- | --- | --- | --- |
| All 96 filings, words only | 59 | 0.746 / 0.541 | **0.771 / 0.576** |
| The same, without the 18 questions whose "latest" filing has changed | 41 | 0.850 / 0.573 | **0.850 / 0.596** |
| CI check, 11 filings, words only | 39 | 0.927 / 0.722 | **0.940 / 0.786** |
| CI check, 11 filings, with v1's vectors | 39 | 0.927 / 0.752 | **0.940 / 0.769** |

On all 96 filings five questions improved (`lookup-001`, `004`, `005`, `007` and `comparison-004`) and none got worse. The gain in Recall@10 comes from two of them, `lookup-001` and `comparison-004`, which are both among the 18. The 17 questions in v1's test split didn't change. The words were chosen by looking at these same questions, so expect a smaller gain on new ones.

## 2026-12-23: Redesign the website around the proof

The reader is a first-time investor or student, on a phone. The one thing this site does that others don't is show the exact words behind each sentence, so the design is built on that.

| Choice | Why |
| --- | --- |
| A gold line runs from each sentence to the marked words in the filing. Gold means proof and is used for nothing else | The reader learns one signal and can trust it |
| One sentence is open at a time. On a phone its page opens underneath, on a computer beside it | Every quote at once was too much to read |
| Mona Sans for our words, STIX Two for the filing's words | It is always clear who is speaking. Both are free and served from this site |
| Filing tables are shown as rows and columns, and a quoted row brings its headings | A row of numbers means nothing alone |
| Comparisons open as one text with changes marked. Side by side is one press away | Two columns don't fit on a phone |
| Motion only explains a step: drawing the line, marking words, showing the stage the server is on. With reduced motion, nothing moves | Decoration would slow reading down |
| No new packages. Motion is CSS and the browser's own page transitions | Less to load and maintain |

The last answer is kept in the browser tab, so reading a passage on another page doesn't lose it. It goes when the tab closes. A comparison is kept for 5 minutes per visitor, so filtering it doesn't run it again. Rate limits still apply to each visitor.

## 2026-12-23: What loading the real filings changed

| Found | Changed |
| --- | --- |
| "Since last quarter" was read as "in the last quarter", so only one filing was used. "Since the previous 10-Q" compared two 10-Ks | Both compare the newest two 10-Qs. So does "What changed in the latest 10-Q?" None of the 93 older questions is read differently |
| When one filing failed to load, the company's earlier filings in that run were lost too, but reported as added | Each filing is saved as soon as it is stored |
| NVIDIA and Applied Materials print their financial statements after the last Item, so the notes would have been cited as "Exhibits" or "Summary" | They are stored under Item 8. The parser is now `v2.2` |

One limit remained: after a 10-K, "since last quarter" compared the newest two 10-Qs and left out the 10-K. This was changed on 2026-12-24, see above.

## 2026-12-23: Intel's quarterly reports are split by their own titles

Intel's 10-Qs have no Item headings. They use plain titles and end with an index that says which Item each title stands for. All six use the same titles in the same order, so parser `v2.3` splits them into eight sections. The first version of this project did the same.

- Legal proceedings are a note inside Intel's financial statements, so they stay in that section.
- The contents list and the forward-looking statement before the first title are left out, as they are for other companies.
- Intel's two 10-Ks stay whole (changed on 2026-12-24, see above). Their parts change order from year to year, business topics are spread over many pages, and two checked release questions quote one of them as a whole. An annual and a quarterly report from Intel still can't be compared.
- Only a 10-Q that was kept whole is read again. Migration `0004` marks every other filing as current, so their embeddings are kept.

## 2026-12-23: Packages are checked for known security problems

The "Package security" workflow looks up every locked Python and JavaScript package in the public advisory databases, on every push and every Monday. Dependabot suggests updates once a week, seven days after a release at the earliest. Nothing is merged by itself, and its branches don't start Vercel deployments.

Every workflow now checks out the code without leaving GitHub's token on disk, where an installed package could read it. `zizmor` pointed this out.

## 2026-12-23: What the first live answers changed

Ten development questions went to `nemotron-3.5-super-vl:free` twice, with fixes in between, and the five that went wrong a third time. This is a trial, not the qualification run: the questions were picked by hand, and fixes were made after reading the answers.

| Found | Changed |
| --- | --- |
| Thinking used 2,700 to 3,000 tokens and took 39 to 49 seconds. One model ran out of room | Thinking is off unless the model requires it. The next 44 requests took 4 seconds on average, and 14 at most |
| The model cited "F1" when no figure was supplied, so almost every answer needed a second request | A figure listed but not written in a quoted claim is ignored. The prompt says when there are none |
| "117 \| %" and "Jul 27, 2025" in tables weren't read, so correct claims were refused | Both are read |
| Two real quotes joined with "..." were refused | Each piece is checked separately, and each must be exact |
| "The filings do not disclose X" passed as an answer | No quote can prove that, so it counts as not found |
| A comparison that quoted one filing was marked "answered" | It is sent back once, then marked partial |
| "The 10-Q retained the 10-K's statement" passed with a quote from the 10-Q alone. It was true, but nothing had proved it | Saying a filing added wording needs quotes from both, or a paragraph that code found in only one. Saying it kept wording always needs both |
| The score listed no wrong figures, but no question had a figure to check against | The score now says how many it checked |
| Free models are often busy | One retry after a wait of up to 3 seconds, then the next model |
| An embedding outage would have held a visitor for 75 seconds | 6 seconds at most, then search by words, and no new attempt for 5 minutes |

Every claim shown with a number was read against its source: each quote was word for word in the filing, and no value or period was wrong. `cross-company-001` went from a wrong decline to a correct answer covering all three companies.

Still weak: asked how a headcount changed between two filings, the model subtracted the numbers itself. That claim was refused, so the answer was only partial. The last fixes were checked by replaying saved replies, not by asking again. The stricter rule for added and kept wording also refuses some true claims, so expect more partial comparisons until the clearer repair message has been tried live.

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

## 2026-12-23: When a quarter isn't reported alone, say so (replaced on 2026-12-24)

10-Qs report cash flow for the year to date. Asked for the quarter, the product declines and shows the six- or nine-month figure with its label.

## 2026-12-23: Typed fields for evidence requests

The brief lets the model send free-form `arguments`. Strict JSON schemas don't allow that, so a request has four fixed fields, and unused ones are empty.

## 2026-12-23: Two Vercel projects, joined by the website

The browser only talks to the website, which passes `/api` requests on. That keeps cookies on one address and lets limits apply to each visitor. Vercel Services could run both parts in one project, but it is in beta and the brief asks for two projects.

## 2026-12-23: Tests run on PGlite locally and Postgres in CI

PGlite is Postgres inside Node, so tests need no Docker or installation. It serves one transaction at a time. The test that parallel callers can't overspend the quota means more in CI, on a real server.

## 2026-12-23: Leave `glm-5.3:free` off the ladder

It is due to be withdrawn on 2027-01-07.

## 2026-12-23: The release questions are locked until the owner has checked them

A held-out set is only worth something if nobody tries it out first. `eval run` and `eval retrieval` refuse a `heldout` file while any question is unchecked.

The same statement often appears in two or three sections of one filing. The scorer used to accept only the one we had written down, which would have counted correct quotes as wrong. It now accepts any of the places listed under `also`. This was changed before the set was ever run, and scores on the older questions stay the same.

## Not decided yet

- **The model ladder.** `nemotron-3.5-super-vl` is first because it was fast and never busy in 48 trial requests. That isn't enough. Each model still needs the 20-question qualification run.
- **The context line before each passage.** The brief says to keep it only if it helps. That needs the real embedding model.
