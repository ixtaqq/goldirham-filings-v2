// Takes the link preview and the README's screenshots from a running copy of the site:
//   SITE=http://localhost:3000 node web/pictures.mjs
// Run it again after a change to the design.
import { chromium } from "@playwright/test";

const SITE = process.env.SITE ?? "http://localhost:3000";
const DOCS = new URL("../docs/images/", import.meta.url);
const APP = new URL("./app/", import.meta.url);
const file = (name, folder = DOCS) => decodeURIComponent(new URL(name, folder).pathname).replace(/^\/(\w:)/, "$1");

const browser = await chromium.launch({ channel: process.env.CI ? undefined : "chrome" });

async function open(path, size) {
  const page = await browser.newPage({ viewport: size, reducedMotion: "reduce" });
  await page.goto(SITE + path);
  await page.evaluate(() => document.fonts.ready);
  return page;
}

// The link preview, drawn with the site's own fonts and colours.
const preview = await open("/", { width: 1200, height: 630 });
await preview.evaluate(() => {
  const mark = document.querySelector(".name svg").outerHTML;
  document.body.innerHTML = `
    <style>
      body { margin: 0; background: var(--cover); color: var(--on-cover); overflow: hidden; }
      .card { box-sizing: border-box; width: 1200px; height: 630px; padding: 72px 0 72px 72px;
        display: grid; grid-template-columns: 560px 1fr; gap: 56px; align-items: center; }
      .brand { display: flex; align-items: center; gap: 16px; font-size: 30px; font-weight: 650; }
      .brand svg { width: 34px; height: 40px; }
      h1 { margin: 44px 0 24px; color: inherit; font-size: 62px; line-height: 1.05;
        font-weight: 700; letter-spacing: -0.025em; }
      .lead { margin: 0; color: var(--on-cover-soft); font-size: 27px; line-height: 1.4; }
      .sheet { align-self: stretch; margin-bottom: -72px; padding: 44px 52px 0;
        background: #fff; color: #17191d; border-radius: 10px 0 0 0;
        font: 28px/1.5 var(--filing), serif; }
      .sheet p { margin: 0 0 20px; }
      .sheet .from { color: #5f656f; font: 19px/1.4 var(--sans), sans-serif; }
      .sheet mark { background: #ffd23f; color: inherit; }
    </style>
    <div class="card">
      <div>
        <div class="brand">${mark} Goldirham Filings</div>
        <h1>Every answer shows its proof</h1>
        <p class="lead">Ask about a company's SEC filings and see the exact words behind every sentence.</p>
      </div>
      <div class="sheet">
        <p class="from">NVIDIA 10-Q, quarter ended July 26, 2026</p>
        <p>Revenue was $96.2 billion, up 106% from a year ago and up 18% sequentially.</p>
        <p><mark>Data Center revenue was $89.0 billion, up 117% from a year ago</mark> and up 18%
          sequentially, driven by the ramp of our Blackwell Ultra infrastructure.</p>
        <p>Edge Computing revenue was $7.2 billion, up 27% from a year ago</p>
      </div>
    </div>`;
});
await preview.screenshot({ path: file("opengraph-image.png", APP) });

// The README's screenshots. None of these needs an AI model.
const size = { width: 1280, height: 660 };
async function shoot(page, top, name) {
  await page.waitForTimeout(600); // a new page scrolls itself to the top first
  await page.locator(top).first().evaluate((e) => scrollTo(0, e.getBoundingClientRect().top + scrollY - 60));
  await page.waitForTimeout(400);
  await page.screenshot({ path: file(name) });
}

const answer = await open("/", size);
await answer
  .getByLabel("Your question")
  .fill("How much did NVIDIA's Data Center revenue grow in the quarter ended July 26, 2026?");
await answer.getByRole("button", { name: "Ask", exact: true }).click();
await answer.locator(".claims").waitFor();
await shoot(answer, "#question", "answer.png");

const compare = await open("/compare", size);
await compare.getByLabel("Company").selectOption({ label: "Micron" });
await compare.getByRole("button", { name: "Compare" }).click();
await compare.locator(".changes ins").first().waitFor();
await shoot(compare, ".changes", "compare.png");

const source = await compare.locator('.changes a[href^="/evidence"]').first().getAttribute("href");
const filing = await open(source, size);
await shoot(filing, "mark", "filing.png");

await browser.close();
