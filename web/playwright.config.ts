import { defineConfig, devices } from "@playwright/test";

// Runs against a site and API that are already up (see docs/runbook.md). On a developer's
// machine it uses the installed Chrome with a temporary profile, so there's no browser to download.
const channel = process.env.CI ? undefined : "chrome";

export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  workers: 3,
  timeout: 20_000,
  reporter: "line",
  use: { baseURL: process.env.SITE ?? "http://localhost:3000", channel },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel } },
    { name: "phone", use: { ...devices["Pixel 7"], channel } },
  ],
});
