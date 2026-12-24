import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const FIGURE = "What was NVIDIA's revenue for the quarter ended July 26, 2026?";

async function ask(page: Page, question: string) {
  await page.goto("/");
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}

/** An answer as the API would send it, for states that need a live model. */
async function reply(page: Page, result: object) {
  const full = {
    status: "answered", question: "Q", message: "", claims: [], not_found: [], removed: 0,
    scope: "", note: "", closest: [], nearest_filings: [], nearest_facts: [], comparison: null,
    search_mode: null, model: null, resets_at: null, ...result,
  };
  const body = `event: stage\ndata: "finding"\n\nevent: answer\ndata: ${JSON.stringify(full)}\n\n`;
  await page.route("**/api/ask", (route) =>
    route.fulfill({ contentType: "text/event-stream", body }),
  );
}

type Passage = { text: string; start: number; section: string };

/** Real passages from the filings, so a made-up answer still rests on real words. */
async function search(page: Page, question: string): Promise<Passage[]> {
  const found = await page.request.get(`/api/search?q=${encodeURIComponent(question)}`);
  return (await found.json()).passages;
}

/** One sentence resting on the first words of a passage, or on its first row of figures. */
function claim(passage: Passage, text: string, words: string) {
  const start = passage.start + passage.text.indexOf(words);
  const quote = { ...passage, text: words, start, end: start + words.length };
  return {
    text, facts: [], computed: false,
    quotes: [{ ...quote, label: "NVIDIA 10-Q, quarter ended July 26, 2026" }],
  };
}

const isProse = (passage: Passage) => !passage.text.slice(0, 200).includes(" | ");
const squash = (text: string) => text.replace(/\s+/g, " ").trim();

/** The page's one title. While a page loads, the finished copy waits hidden behind the
 * placeholder, so count only what a person can perceive. Two visible titles still fail. */
const title = (page: Page) => page.getByRole("heading", { level: 1 });

async function check(page: Page) {
  await expect(page.locator(".waiting")).toHaveCount(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  await fits(page);
  const small = await page.locator("button, summary, select, textarea, nav a").evaluateAll((all) =>
    all
      // The development badge isn't part of the site, and a fold sits inside a line of text.
      .filter((one) => one.getRootNode() === document && !one.matches(".fold"))
      .filter((one) => one.checkVisibility())
      .filter((one) => Math.round(one.getBoundingClientRect().height) < 44)
      .map((one) => one.outerHTML.slice(0, 120)),
  );
  expect(small, "controls shorter than 44 pixels").toEqual([]);
}

async function fits(page: Page) {
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(extra).toBe(0);
}

const PATHS = ["/", "/compare", "/coverage", "/accuracy", "/evidence", "/nothing-here"];
for (const colorScheme of ["light", "dark"] as const) {
  for (const path of PATHS) {
    test(`${path} in ${colorScheme} passes automated accessibility checks and fits the screen`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme });
      await page.goto(path);
      await expect(title(page)).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
      await check(page);
    });
  }

  test(`every kind of answer in ${colorScheme} passes the same checks`, async ({ page }) => {
    test.setTimeout(60_000);
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme });
    const passages = await search(page, "NVIDIA Data Center revenue latest 10-Q");
    const prose = passages.find(isProse)!;
    const states: [object, string][] = [
      [{ claims: [claim(prose, "A sentence.", prose.text.slice(0, 80))], not_found: ["A gap"], status: "partial" }, "Partly answered"],
      [{ status: "declined", message: "Not there.", closest: passages.slice(0, 2) }, "The filings don't answer this"],
      [{ status: "needs_company" }, "Which company?"],
      [{ status: "quota", message: "Used up.", resets_at: "2026-12-24T00:00:00Z" }, "New answers start again at"],
      [{ status: "unavailable", message: "Nothing answered." }, "The AI models aren't responding"],
    ];
    for (const [state, sign] of states) {
      await page.unrouteAll();
      await reply(page, state);
      await ask(page, "Anything about NVIDIA");
      await expect(page.getByText(sign)).toBeVisible();
      await check(page);
    }
    await page.unrouteAll();
    await page.route("**/api/ask", () => {}); // never answers
    await ask(page, "Anything about NVIDIA");
    await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
    await check(page);
  });
}

test("people see who receives their question before they ask", async ({ page }) => {
  await page.goto("/");
  const notice = page.locator("#hint");
  await expect(notice).toBeVisible();
  for (const company of ["Cloudflare", "OpenRouter", "Particle AI", "Prime Intellect"]) {
    await expect(notice).toContainText(company);
  }
  await expect(notice.getByRole("link")).toHaveAttribute("href", /docs\/providers\.md$/);
});

test("every page fits a screen 320 pixels wide", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  for (const path of PATHS) {
    await page.goto(path);
    await expect(title(page)).toBeVisible();
    await expect(page.locator(".waiting")).toHaveCount(0);
    await fits(page);
  }
});

test("with reduced motion, nothing moves", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const moving = () => page.evaluate(() => document.getAnimations().length);
  for (const path of ["/", "/compare", "/coverage"]) {
    await page.goto(path);
    await expect(page.locator(".waiting")).toHaveCount(0);
    expect(await moving()).toBe(0);
  }
  await page.route("**/api/ask", () => {});
  await ask(page, FIGURE);
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  expect(await moving()).toBe(0);
});

test("a first-time visitor sees a finished answer without asking", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".claim").first()).toContainText("$37,378 million");
  await expect(page.locator(".claim .sheet").first()).toBeVisible();
});

test("a figure question is answered with its source, by keyboard alone", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Your question").focus();
  await page.keyboard.type(FIGURE);
  await page.keyboard.press("Enter");
  await expect(page.locator(".claim .words p")).toHaveText(/\$96,221 million/);
  await expect(page.getByRole("heading", { name: FIGURE })).toBeFocused();
  await expect(page.getByRole("link", { name: "Open the filing on EDGAR" })).toHaveAttribute(
    "href", /^https:\/\/www\.sec\.gov\//,
  );
});

test("a fourth quarter is declined with the full year offered", async ({ page }) => {
  await ask(page, "What was NVIDIA's revenue in the fourth quarter of fiscal 2026?");
  await expect(page.getByText("The filings don't answer this")).toBeVisible();
  await expect(page.locator("main")).toContainText("NVIDIA 10-K for the year ended January 25, 2026");
  await expect(page.locator(".claim")).toHaveCount(0);
});

test("each sentence opens its own page, one at a time, by keyboard", async ({ page }) => {
  await page.goto("/");
  const [first, second] = [page.locator(".claim").nth(0), page.locator(".claim").nth(1)];
  await expect(first.locator(".sheet")).toBeVisible();
  await expect(second.locator(".sheet")).toBeHidden();
  const button = second.getByRole("button", { name: /^See the/ });
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(second.locator(".sheet")).toBeVisible();
  await expect(first.locator(".sheet")).toBeHidden();
  await expect(button).toBeFocused();
});

test("a quote from a table comes with its column headings, and only the quoted row is marked", async ({ page }) => {
  const passages = await search(page, "NVIDIA Data Center revenue latest 10-Q");
  const passage = passages.find((one) => !isProse(one))!;
  const row = passage.text.split("\n").find((line) => line.startsWith("Data Center | "))!;
  await reply(page, { claims: [claim(passage, "A sentence.", row)] });
  await ask(page, "Anything about NVIDIA");
  const table = page.locator(".claim .sheet table");
  await expect(table).toContainText("Three Months Ended");
  const cells = row.split(" | ").filter((cell) => /\w/.test(cell));
  const marked = squash((await table.locator("mark").allInnerTexts()).join(" "));
  for (const cell of cells) expect(marked).toContain(cell);
  expect(marked).not.toContain("Hyperscale");
  expect(marked).not.toContain("|");
});

test("an answer is still there after reading a passage on another page", async ({ page }) => {
  const passages = await search(page, "Micron HBM demand");
  await reply(page, { status: "declined", message: "Not there.", closest: [passages[0]], question: "Kept?" });
  await ask(page, "Anything about Micron");
  await page.getByRole("link", { name: "Read this passage" }).click();
  await expect(page.locator("mark").first()).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Kept?" })).toBeVisible();
});

test("a chosen theme is kept on the next page", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: /dark/i }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/accuracy");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("the accuracy page gives the score for everyday wording first", async ({ page }) => {
  await page.goto("/accuracy");
  const groups = page.locator(".wording");
  await expect(groups).toHaveCount(2);
  await expect(groups.first()).toContainText("Asked in everyday words");
  await expect(groups.first().locator("dd").first()).toHaveText("64%");
  await expect(groups.last()).toContainText("Asked in the filing's own words");
  await expect(groups.last().locator("dd").first()).toHaveText("94%");
});

test("a quote opens in place, with its surroundings and the same words marked", async ({ page }) => {
  const passage = (await search(page, "NVIDIA Data Center revenue latest 10-Q")).find(isProse)!;
  const text = passage.text.slice(0, 80);
  await reply(page, {
    claims: [claim(passage, "A sentence.", text)],
    model: "openrouter:particle-ai/particle-1:free", removed: 1, status: "partial",
    not_found: ["The reason for the change"],
  });
  await ask(page, "Anything about NVIDIA");
  const sheet = page.locator(".claim .sheet");
  await expect(sheet.locator("mark")).toHaveText(text);
  const before = (await sheet.locator("blockquote").innerText()).length;
  await sheet.getByRole("button", { name: "Show the text around it" }).click();
  await expect(sheet.getByRole("button", { name: "Hide the text around it" })).toBeVisible();
  expect((await sheet.locator("blockquote").innerText()).length).toBeGreaterThan(before + 200);
  await expect(page.locator("main")).toContainText("Written by particle-ai/particle-1");
  await expect(page.locator("main")).toContainText("One drafted sentence was left out");
  await expect(page.locator("main")).toContainText("The reason for the change");
});

test("a used-up quota says when it resets and still shows passages", async ({ page }) => {
  const found = await page.request.get("/api/search?q=Micron+HBM+demand");
  const { passages } = await found.json();
  await reply(page, {
    status: "quota", message: "Today's free AI requests are used up.", closest: [passages[0]],
    resets_at: "2026-12-24T00:00:00Z", search_mode: "keyword",
  });
  await ask(page, "Anything about Micron");
  await expect(page.getByText("New answers start again at")).toBeVisible();
  await expect(page.getByRole("link", { name: /Connect your own free/ })).toBeVisible();
  await expect(page.getByText("Closest passages")).toBeVisible();
  await expect(page.getByText(/Keyword search only/)).toBeVisible();
});

test("with no AI at all, a text question still gives passages to read", async ({ page }) => {
  await ask(page, "What does AMD say about export controls in its latest 10-Q?");
  await expect(page.getByText("The AI models aren't responding")).toBeVisible();
  await page.getByRole("link", { name: "Read this passage" }).first().click();
  await expect(page.locator("mark")).toBeVisible();
});

test("an answer says when it compares a new annual report with the quarter before", async ({
  page,
}) => {
  const note = "Broadcom's newest report is its 10-K, so this compares it with the 10-Q before it.";
  const claim = { text: "Inventory rose.", quotes: [], facts: [], computed: false };
  await reply(page, { note, claims: [claim] });
  await ask(page, "How did Broadcom's inventory change since last quarter?");
  await expect(page.locator(".asked")).toContainText(note);
});

test("a shared link has a title, a sentence and a picture", async ({ page, request }) => {
  await page.goto("/coverage");
  const said = (name: string) =>
    page.locator(`meta[property="${name}"], meta[name="${name}"]`).getAttribute("content");
  expect(await said("og:title")).toBe("What is covered | Goldirham Filings");
  expect(await said("og:description")).toContain("the exact words behind every sentence");
  expect(await said("twitter:card")).toBe("summary_large_image");
  expect(await said("og:image:alt")).toContain("Every answer shows its proof");
  const picture = new URL((await said("og:image"))!);
  expect(picture.origin).toBe("https://goldirham-filings.vercel.app");
  const sent = await request.get(picture.pathname + picture.search);
  expect(sent.headers()["content-type"]).toBe("image/png");
  const bytes = await sent.body();
  expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)]).toEqual([1200, 630]);
});

test("search engines are asked to skip filing text, and link previews aren't", async ({
  request,
}) => {
  const rules = await (await request.get("/robots.txt")).text();
  const [everyone, previews] = rules.split("User-Agent: facebookexternalhit");
  expect(everyone).toContain("User-Agent: *");
  expect(everyone).toContain("Disallow: /evidence");
  // Without a company chosen it still compares two filings, so the plain address counts too.
  expect(everyone).toMatch(/^Disallow: \/compare$/m);
  expect(previews).not.toContain("Disallow: /evidence");
});

test("a question typed before the page is ready isn't lost", async ({ page }) => {
  let ready = () => {};
  const scripts = new Promise<void>((done) => (ready = done));
  await page.route(/_next\/static\/.*\.js/, async (route) => {
    await scripts;
    await route.continue();
  });
  await page.goto("/", { waitUntil: "commit" });
  await page.getByLabel("Your question").fill(FIGURE);
  await page.getByRole("button", { name: "Ask", exact: true }).click({ force: true });
  ready();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.locator("#question")).toHaveText(FIGURE);
});

test("filing text is shown as text, never run as HTML", async ({ page }) => {
  await reply(page, {
    claims: [{ text: "<img src=x onerror=alert(1)>", quotes: [], facts: [], computed: false }],
  });
  await ask(page, "Anything about AMD");
  await expect(page.locator(".claim .words p")).toHaveText("<img src=x onerror=alert(1)>");
  await expect(page.locator(".claim img")).toHaveCount(0);
});

test("a dropped connection says so and lets you ask again", async ({ page }) => {
  await page.route("**/api/ask", (route) => route.abort());
  await ask(page, FIGURE);
  await expect(page.getByRole("alert").filter({ hasText: "connection dropped" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeEnabled();
});

test("two filings can be compared and a change read in the filing", async ({ page }) => {
  await page.goto("/compare");
  await page.getByLabel("Company").selectOption({ label: "Micron" });
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: /^Micron: risk factors/ })).toBeVisible();
  await expect(page.locator(".changes ins").first()).toBeVisible();
  await page.getByRole("radio", { name: "Side by side" }).check({ force: true });
  const added = (await page.locator(".sides .sheet:last-child blockquote").first().innerText()).trim();
  await page.getByRole("link", { name: "Read in the filing" }).nth(1).click();
  await expect(page.locator("mark")).toBeVisible();
  expect(squash(await page.locator("mark").innerText())).toBe(squash(added));
});
