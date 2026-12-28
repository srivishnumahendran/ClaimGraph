// Real model, real containers. Run by hand: npx playwright test --project=live
import { expect, test } from "@playwright/test";
import { ask, open, shot } from "./helpers";

test("a real model answers with a citation that opens", async ({ page }) => {
  await open(page);
  await ask(page, "How long is the free trial?");
  await expect(page.locator(".badge")).toBeVisible({ timeout: 800_000 });
  await expect(page.locator(".badge")).toContainText("Supported");
  await expect(page.locator(".run .statement").first()).toContainText("21");
  await shot(page, "live-answer");
  await page.getByRole("button", { name: /Open in context/ }).first().click();
  await expect(page.getByRole("dialog").locator("mark")).toContainText("21 days");
});
