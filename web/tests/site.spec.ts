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
    scope: "", closest: [], nearest_filings: [], nearest_facts: [], comparison: null,
    search_mode: null, model: null, resets_at: null, ...result,
  };
  const body = `event: stage\ndata: "finding"\n\nevent: answer\ndata: ${JSON.stringify(full)}\n\n`;
  await page.route("**/api/ask", (route) =>
    route.fulfill({ contentType: "text/event-stream", body }),
  );
}

for (const path of ["/", "/compare", "/coverage", "/accuracy", "/evidence", "/nothing-here"]) {
  test(`${path} passes automated accessibility checks and fits the screen`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    const extra = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(extra).toBe(0);
  });
}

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
  await expect(page.locator(".claim > p")).toHaveText(/\$96,221 million/);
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

test("a quote opens in place, with its surroundings and the same words marked", async ({ page }) => {
  const found = await page.request.get("/api/search?q=NVIDIA+Data+Center+revenue+latest+10-Q");
  const passage = (await found.json()).passages[0];
  const text = passage.text.slice(0, 80);
  const quote = {
    ...passage, text, end: passage.start + 80, label: "NVIDIA 10-Q, quarter ended July 26, 2026",
  };
  await reply(page, {
    claims: [{ text: "A sentence.", quotes: [quote], facts: [], computed: false }],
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

test("filing text is shown as text, never run as HTML", async ({ page }) => {
  await reply(page, {
    claims: [{ text: "<img src=x onerror=alert(1)>", quotes: [], facts: [], computed: false }],
  });
  await ask(page, "Anything about AMD");
  await expect(page.locator(".claim > p")).toHaveText("<img src=x onerror=alert(1)>");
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
  await expect(page.locator("ins").first()).toBeVisible();
  const added = (await page.locator(".sides .sheet:last-child blockquote").first().innerText()).trim();
  await page.getByRole("link", { name: "Read in the filing" }).nth(1).click();
  await expect(page.locator("mark")).toBeVisible();
  const squash = (text: string) => text.replace(/\s+/g, " ").trim();
  expect(squash(await page.locator("mark").innerText())).toBe(squash(added));
});
