import { expect, test } from "@playwright/test";
import { accessible, ask, noSidewaysScroll, open, shot } from "./helpers";

test("the main views work on a phone", async ({ page }) => {
  await open(page, "Check a claim");
  await ask(page, "[conflict] Annual customers can get a refund within 30 days of payment", "Check this claim");
  await expect(page.getByText("Conflicting evidence")).toBeVisible();
  await expect(page.locator(".asked")).toBeInViewport();
  await noSidewaysScroll(page);
  await accessible(page);
  await shot(page, "mobile-claim");
  await page.getByRole("button", { name: /Open in context/ }).first().click();
  await expect(page.getByRole("dialog").locator("mark")).toBeVisible();
  await shot(page, "mobile-source");
  await page.getByRole("button", { name: "Close" }).click();
  for (const view of ["Library", "Compare versions", "Evidence graph"]) {
    await page.getByRole("navigation").getByRole("link", { name: view }).click();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator(".loading")).toHaveCount(0);
    await noSidewaysScroll(page);
    await accessible(page);
    await shot(page, `mobile-${view.toLowerCase().replace(/ /g, "-")}`);
  }
  // The evidence graph opens as a list on narrow screens.
  await expect(page.getByRole("table")).toBeVisible();
});
