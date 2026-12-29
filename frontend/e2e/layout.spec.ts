import { expect, test } from "@playwright/test";
import { register } from "./helpers";

const PAGES = ["/dashboard", "/library", "/collections", "/chat", "/summaries", "/compare", "/study", "/analytics", "/profile", "/settings", "/help"];

for (const [name, width] of [["phone", 390], ["tablet", 820]] as const)
  test(`no page scrolls sideways on a ${name}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await register(page);
    for (const path of [...PAGES, "/", "/guide", "/privacy", "/terms"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(extra, path).toBeLessThanOrEqual(0);
    }
  });

test("every page has one main heading and no console errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // The first visit has no session to restore, which the browser logs as a 401.
  page.on("console", (message) => message.type() === "error" && !message.text().includes("401") && errors.push(message.text()));
  await register(page);
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  }
  expect(errors).toEqual([]);
});

test("the dark theme is kept after a reload", async ({ page }) => {
  await register(page);
  await page.goto("/settings");
  await page.getByText("Dark", { exact: true }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
});
