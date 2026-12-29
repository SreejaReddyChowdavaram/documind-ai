import { expect, test } from "@playwright/test";
import { addDocuments, password, register } from "./helpers";

test("ask a question and open the cited page of the original PDF", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Bioreactor Report.pdf", "Leave Policy 2025.pdf");

  await page.goto("/dashboard");
  await page.getByLabel("Ask your whole library").fill("Why was a batch lost in May?");
  await page.getByRole("button", { name: "Ask" }).click();
  const answer = page.getByRole("article", { name: "Answer" });
  await expect(answer).toContainText(/gasket|yeast/i, { timeout: 60_000 });

  await answer.getByRole("button", { name: /^Source 1/ }).first().click();
  const source = page.getByRole("complementary", { name: "Source" });
  await expect(source.getByLabel("Page number")).toHaveValue("5");
  await expect(source.locator("canvas")).toBeVisible();
  await expect(source.locator("[data-quote]").first()).toBeAttached();

  // The conversation is still there after a reload.
  await page.reload();
  await expect(answer).toContainText(/gasket|yeast/i);
});

test("a question the documents don't answer is refused", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Leave Policy 2025.pdf");
  await page.goto("/dashboard");
  await page.getByLabel("Ask your whole library").fill("What is the capital of Australia?");
  await page.getByRole("button", { name: "Ask" }).click();
  const answer = page.getByRole("article", { name: "Answer" });
  await expect(answer).toContainText(/couldn.t find/i, { timeout: 60_000 });
  await expect(answer).not.toContainText("Canberra");
});

test("scanned text is read and can be searched", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Scanned Notice.pdf");
  await expect(page.getByText("Includes scanned text")).toBeVisible();
  await page.getByText("Inside documents").click();
  await page.getByRole("searchbox").fill("pool closes for repairs");
  await expect(page.locator("main")).toContainText(/14 August/, { timeout: 30_000 });
});

test("rename, organise and delete a document", async ({ page }) => {
  await register(page);
  await addDocuments(page, "Leave Policy 2023.pdf");
  await page.getByRole("button", { name: /Actions for/ }).click();
  await page.getByRole("menuitem", { name: /Rename|Edit/ }).click();
  await page.getByRole("dialog").getByLabel("Title").fill("Old leave rules");
  await page.getByRole("dialog").getByRole("button", { name: /Save/ }).click();
  await expect(page.getByRole("link", { name: "Old leave rules" })).toBeVisible();

  await page.getByRole("button", { name: /Actions for/ }).click();
  await page.getByRole("menuitem", { name: /Delete/ }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: /Delete/ }).click();
  await expect(page.getByText("Old leave rules")).toHaveCount(0);
});

test("one person can't open another person's document", async ({ page, browser }) => {
  await register(page);
  await addDocuments(page, "Leave Policy 2023.pdf");
  await page.getByRole("link", { name: "Leave Policy 2023" }).click();
  await expect(page.locator("canvas").first()).toBeVisible();
  const address = page.url();

  const other = await (await browser.newContext()).newPage();
  await register(other, "Bela Nair");
  await other.goto(address);
  await expect(other.getByText("This document does not exist or was deleted.")).toBeVisible();
  await expect(other.locator("canvas")).toHaveCount(0);
  await other.context().close();
});

test("a PDF that can't be drawn still leaves the page usable", async ({ page }) => {
  await page.route(/pdf\.worker/, (route) => route.abort());
  await register(page);
  await addDocuments(page, "Leave Policy 2025.pdf");
  await page.getByRole("link", { name: "Leave Policy 2025" }).click();
  await expect(page.getByText("This PDF can't be shown here.")).toBeVisible();
  await page.getByText("Text", { exact: true }).click();
  await expect(page.locator("main")).toContainText(/Leave/);
});

test("a file that only pretends to be a PDF is refused", async ({ page }) => {
  await register(page);
  await page.goto("/library");
  await page.locator("input[type=file]").first().setInputFiles({ name: "fake.pdf", mimeType: "application/pdf", buffer: Buffer.from("MZ not a pdf") });
  await expect(page.getByRole("dialog").getByRole("alert").or(page.getByRole("dialog").getByText(/PDF/).last())).toBeVisible();
  await expect(page.getByLabel("Uploaded", { exact: true })).toHaveCount(0);
});

test("log out, log in again and find everything in place", async ({ page }) => {
  const email = await register(page);
  await addDocuments(page, "Leave Policy 2025.pdf");
  await page.getByRole("button", { name: /Asha Rao/ }).click();
  await page.getByRole("menuitem", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/(login)?$/);
  await page.goto("/library");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("link", { name: "Leave Policy 2025" })).toBeVisible();
});
