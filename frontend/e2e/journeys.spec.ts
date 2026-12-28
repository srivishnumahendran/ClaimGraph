// Browser journeys against the real containers. The model is the scripted stand-in,
// so these prove the interface and server behaviour, not answer quality.
import { expect, test } from "@playwright/test";
import { accessible, ask, demo, newCollection, open, settled, shot, submitFile, upload } from "./helpers";

test("demo question gives a cited answer that opens in context", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await open(page);
  await accessible(page);
  await shot(page, "ask-empty");
  await ask(page, "Is single sign-on included in the Team plan?");
  await expect(page.getByText("Supported by the selected sources")).toBeVisible();
  const quote = await page.locator(".run blockquote").first().innerText();
  await accessible(page);
  await page.getByRole("button", { name: /Open in context/ }).first().click();
  const viewer = page.getByRole("dialog", { name: "Source passage" });
  await expect(viewer.locator("mark")).toHaveText(quote);
  await expect(viewer.getByText(/Version \d/)).toBeVisible();
  await accessible(page);
  await shot(page, "source");
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();
  await expect(page.getByRole("button", { name: /Open in context/ }).first()).toBeFocused();
  await page.reload();
  await expect(page.getByText("Supported by the selected sources")).toBeVisible();
  expect(errors).toEqual([]);
});

test("unanswerable question abstains without calling a claim false", async ({ page }) => {
  await open(page);
  await ask(page, "[unanswerable] Who founded the company?");
  await expect(page.getByText("Insufficient evidence")).toBeVisible();
  await expect(page.getByText(/does not show that a claim is false/)).toBeVisible();
  await expect(page.locator(".run blockquote")).toHaveCount(0);
});

test("conflicting sources are shown side by side, then in the graph and list", async ({ page }) => {
  await open(page, "Check a claim");
  await ask(page, "[conflict] Annual customers can get a refund within 30 days of payment", "Check this claim");
  await expect(page.getByText("Conflicting evidence")).toBeVisible();
  await expect(page.getByText("1 supporting, 1 conflicting, 0 related")).toBeVisible();
  await page.getByRole("link", { name: "Evidence graph" }).click();
  await expect(page.locator(".node.claim")).toHaveCount(1);
  await expect(page.locator(".node.passage")).toHaveCount(2);
  await accessible(page);
  await shot(page, "graph");
  await page.locator(".node.passage").first().focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Open this passage in context" }).click();
  await expect(page.getByRole("dialog").locator("mark")).not.toBeEmpty();
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "List" }).click();
  await expect(page.getByRole("row")).toHaveCount(3);
  await accessible(page);
  await page.getByRole("row").nth(1).getByRole("button").first().click();
  await expect(page.getByText("Conflicting evidence")).toBeVisible();
});

test("upload, duplicate, revise, compare, explain and delete", async ({ page }) => {
  await newCollection(page, "Contracts");
  await expect(page.getByText("No documents yet")).toBeVisible();
  await upload(page, demo("refund-policy-2025-01.pdf"), "Refunds");
  await expect(page.getByText(/Waiting to process|Processing/).first()).toBeVisible();
  await settled(page);
  await expect(page.getByText("2 pages", { exact: false })).toBeVisible();
  await upload(page, demo("refund-policy-2025-01.pdf"), "Same again");
  await expect(page.getByText(/already in the collection as “Refunds”, version 1/)).toBeVisible();

  await page.getByRole("button", { name: "Add version of Refunds" }).click();
  await submitFile(page, demo("refund-policy-2026-02.pdf"));
  await settled(page);
  await expect(page.locator(".versions .tag.older")).toHaveCount(1);
  await accessible(page);
  await shot(page, "library");

  await page.getByRole("button", { name: "Compare versions of Refunds" }).click();
  await expect(page.locator("del", { hasText: "30" }).first()).toBeVisible();
  await expect(page.locator("ins", { hasText: "14" }).first()).toBeVisible();
  await accessible(page);
  await shot(page, "compare");
  await page.getByRole("button", { name: "Explain these changes" }).click();
  await expect(page.getByRole("heading", { name: "The model’s interpretation" })).toBeVisible();
  await expect(page.locator(".run .slip")).toHaveCount(2);

  await page.getByRole("link", { name: "Library" }).click();
  await page.getByRole("button", { name: "Delete Refunds" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("No documents yet")).toBeVisible();
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await page.locator(".history button").first().click();
  await expect(page.getByText("Source unavailable. The document was deleted.")).toHaveCount(2);
  await expect(page.getByRole("button", { name: /Open in context \(/ })).toHaveCount(0);
});

test("a scanned PDF and a wrong type are explained", async ({ page }) => {
  await newCollection(page, "Problems");
  await page.getByRole("button", { name: "Upload a document" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^File/).setInputFiles({ name: "x.pdf", mimeType: "application/pdf", buffer: Buffer.from("not a pdf") });
  await dialog.getByLabel(/^Title/).fill("Kept title");
  await dialog.getByRole("button", { name: "Upload" }).click();
  await expect(dialog.getByRole("alert")).toContainText("does not match");
  await expect(dialog.getByLabel(/^Title/)).toHaveValue("Kept title");
  await dialog.getByLabel(/^File/).setInputFiles(new URL("./fixtures/scan.pdf", import.meta.url).pathname);
  await dialog.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText("OCR required; unsupported in this release", { exact: false })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
});

test("a failed upload can be retried", async ({ page }) => {
  await newCollection(page, "Retry");
  await upload(page, { name: "a.txt", text: "Some text to process." }, "Flaky");
  await settled(page);
  let failed = true;
  await page.route("**/documents", async (r) => {
    const res = await r.fetch();
    const docs = await res.json();
    if (failed) Object.assign(docs[0].versions[0], { status: "failed", error_code: "interrupted", error_message: "Processing was interrupted several times. You can retry it." });
    await r.fulfill({ response: res, json: docs });
  });
  await page.route("**/retry", (r) => { failed = false; return r.fulfill({ status: 202, json: { status: "queued" } }); });
  await page.reload();
  await expect(page.getByText("Failed", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Failed", { exact: true })).toHaveCount(0);
});

test("another browser cannot open a private document", async ({ page, browser }) => {
  await newCollection(page, "Private");
  await upload(page, { name: "secret.txt", text: "The access word is heliotrope." }, "Secret");
  await settled(page);
  const cid = await page.locator(".collection-select select").inputValue();
  const context = await browser.newContext();
  const stranger = await context.newPage();
  await stranger.goto(page.url().replace(/#.*/, ""));
  await expect(stranger.locator(".collection-select option")).toHaveCount(1);
  const status = await stranger.evaluate(async (id) => (await fetch(`api/collections/${id}/documents`)).status, cid);
  expect(status).toBe(404);
  await context.close();
});

test("provider failure keeps the question and the evidence", async ({ page }) => {
  await open(page);
  const q = "[status 500] What does the Team plan cost?";
  await ask(page, q);
  await expect(page.getByRole("alert")).toContainText("AI service could not be reached");
  await expect(page.locator("#question")).toHaveValue(q);
  await expect(page.locator("body")).not.toContainText("secret provider detail");
  await page.getByRole("button", { name: "Search passages only" }).click();
  await expect(page.getByRole("heading", { name: "Passages found" })).toBeVisible();
  await expect(page.locator(".slip").first()).toBeVisible();
});

test("invented quotations are withheld and unmatched figures flagged", async ({ page }) => {
  await open(page);
  await ask(page, "[badquote] What does the Team plan cost?");
  await expect(page.getByText(/No answer with verified citations/)).toBeVisible();
  await ask(page, "[figure] What does the Team plan cost?");
  await expect(page.getByText(/98765 does not appear in the cited passages/)).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("link", { name: "Export as Markdown" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^claimgraph-.*\.md$/);
});

test("choosing an old version labels its evidence", async ({ page }) => {
  await open(page);
  await page.getByRole("radio", { name: /Choose versions/ }).check();
  await expect(page.getByRole("button", { name: "Investigate" })).toBeDisabled();
  await page.getByRole("checkbox", { name: /February 2025/ }).check();
  await ask(page, "Team monthly price");
  await expect(page.locator(".run .slip .tag.older").first()).toBeVisible();
});

test("a lost connection is explained and the text is kept", async ({ page }) => {
  await open(page);
  await page.route("**/api/runs", (r) => r.abort());
  await ask(page, "How long is the trial?");
  await expect(page.getByRole("alert")).toContainText("could not be reached");
  await expect(page.locator("#question")).toHaveValue("How long is the trial?");
});

test("reaching the daily limit is explained", async ({ page }) => {
  await page.route("**/api/runs", (r) => r.request().method() === "POST"
    ? r.fulfill({ status: 429, json: { error: { code: "quota", message: "The daily limit for AI investigations has been reached. Search and comparison still work." } } })
    : r.continue());
  await open(page);
  await ask(page, "How long is the trial?");
  await expect(page.getByRole("alert")).toContainText("daily limit");
});
