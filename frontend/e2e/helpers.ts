import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

export const demo = (name: string) => new URL(`../../demo_corpus/${name}`, import.meta.url).pathname;
export const shots = process.env.E2E_SHOTS;
export const shot = async (page: Page, name: string) => {
  if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
};

export async function open(page: Page, view = "Ask") {
  await page.goto("./");
  await page.getByRole("navigation").getByRole("link", { name: view, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

export async function newCollection(page: Page, name: string) {
  await open(page, "Library");
  await page.getByRole("button", { name: "New collection" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Create collection" }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

export async function upload(page: Page, file: string | { name: string; text: string }, title?: string) {
  await page.getByRole("button", { name: "Upload a document" }).click();
  await submitFile(page, file, title);
}

export async function submitFile(page: Page, file: string | { name: string; text: string }, title?: string) {
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^File/).setInputFiles(
    typeof file === "string" ? file : { name: file.name, mimeType: "text/plain", buffer: Buffer.from(file.text) });
  if (title) await dialog.getByLabel(/^Title/).fill(title);
  await dialog.getByRole("button", { name: "Upload" }).click();
  await expect(dialog).toBeHidden();
}

export const settled = (page: Page) =>
  expect(page.getByText(/Waiting to process|Processing:/)).toHaveCount(0, { timeout: 60_000 });

export async function ask(page: Page, question: string, button = "Investigate") {
  await page.locator("#question").fill(question);
  await page.getByRole("button", { name: button, exact: true }).click();
}

export async function accessible(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}

export const noSidewaysScroll = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);

export const bytes = (name: string) => readFileSync(demo(name));
