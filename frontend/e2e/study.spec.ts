import { expect, test } from "@playwright/test";
import { addDocuments, register } from "./helpers";

test("make a quiz, take it and see the score", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Distributed Queues.pdf");
  await page.goto("/study");
  await page.locator("form label").filter({ hasText: "Distributed Queues" }).click();
  await page.getByLabel("What to make").selectOption("mcq");
  await page.getByLabel("How many").selectOption({ index: 0 });
  await page.getByRole("button", { name: "Create quiz" }).click();

  const questions = page.locator("main fieldset").filter({ has: page.locator("input[type=radio]") });
  await expect(page.getByRole("button", { name: "Check answers" })).toBeVisible({ timeout: 240_000 });
  const count = await questions.count();
  for (let i = 0; i < count; i += 1) await questions.nth(i).locator("label").first().click();
  await page.getByRole("button", { name: "Check answers" }).click();
  await expect(page.getByText(new RegExp(`\\d+ of ${count} right`))).toBeVisible();
  await expect(page.getByText(/Distributed Queues, page \d/).first()).toBeVisible();
});

test("compare two documents in a table whose cells link to their sources", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Leave Policy 2023.pdf", "Leave Policy 2025.pdf");
  await page.goto("/compare");
  await page.locator("form label").filter({ hasText: "Leave Policy 2023" }).click();
  await page.locator("form label").filter({ hasText: "Leave Policy 2025" }).click();
  await page.locator("form button[type=submit]").click();
  const table = page.getByRole("table");
  await expect(table).toBeVisible({ timeout: 240_000 });
  await expect(table).toContainText("21");
  await expect(table).toContainText("25");
  await table.getByRole("button", { name: /^Source/ }).first().click();
  await expect(page.getByRole("complementary", { name: "Source" }).locator("canvas")).toBeVisible();
});

test("stopping an answer keeps what was written", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Bioreactor Report.pdf");
  await page.getByRole("link", { name: "Bioreactor Report" }).click();
  await page.getByRole("button", { name: "Ask about it" }).click();
  await page.getByLabel("Your question").fill("Explain in detail what every section of this report says, one section at a time.");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Writing", { exact: true })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText(/You stopped this answer/)).toBeVisible();
  await expect(page.getByRole("article", { name: "Answer" })).toContainText(/\w{3,}/);
});
