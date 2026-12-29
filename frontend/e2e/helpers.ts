import { expect, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

export const sample = (name: string) => fileURLToPath(new URL(`../../samples/${name}`, import.meta.url));
export const password = "violet-harbour-kettle";

/** Each test has its own account, so tests can run in any order and more than once. */
export async function register(page: Page, name = "Asha Rao") {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: `Hello, ${name.split(" ")[0]}` })).toBeVisible();
  return email;
}

/** Upload from the library and wait until every document can be questioned. */
export async function addDocuments(page: Page, ...names: string[]) {
  await page.goto("/library");
  await page.locator("input[type=file]").first().setInputFiles(names.map(sample));
  const dialog = page.getByRole("dialog", { name: "Add documents" });
  await expect(dialog.getByLabel("Uploaded", { exact: true })).toHaveCount(names.length, { timeout: 60_000 });
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.locator("main").getByRole("listitem")).toHaveCount(names.length);
  await expect(page.locator("main").getByRole("progressbar")).toHaveCount(0, { timeout: 90_000 });
}
