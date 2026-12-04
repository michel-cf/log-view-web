import { expect, test } from "@playwright/test";
import { appendFile, rename, unlink, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const filename = "live-browser.log";
const path = resolve("..", "..", "tests", "fixtures", "logs", filename);
const rolled = `${path}.1`;
const header = (level, message) =>
  `2026-12-01T04:55:01,238 [worker] ${level} example.Service (db) - ${message}\n`;

test.beforeEach(async ({ page, request }) => {
  page.on("pageerror", (error) => { throw error; });
  await writeFile(path, header("INFO", "initial"));
  await writeFile(rolled, "rolled snapshot\n");
  const response = await request.post("/api/locations/application/log", {
    data: { filename, parser_format: "default" },
  });
  expect(response.ok()).toBe(true);
});

test.afterEach(async () => {
  await Promise.all([path, rolled].map(async (file) => {
    try { await unlink(file); }
    catch (error) { if (error.code !== "ENOENT") throw error; }
  }));
});

async function openLive(page) {
  await page.goto(`/?location=application&file=${filename}`);
  await expect(page.getByLabel("Live tail status")).toHaveText("Live");
}

test("real WebSocket tail appends, toggles scrolling, and follows rotation and truncation", async ({ page }) => {
  const connections = [];
  const polling = [];
  page.on("websocket", (socket) => connections.push(socket.url()));
  page.on("request", (request) => {
    if (request.url().includes("transport=polling")) polling.push(request.url());
  });
  await writeFile(path, Array.from({ length: 100 }, (_, i) => `line ${i}\n`).join(""));
  await openLive(page);
  expect(connections.some((url) => url.includes("transport=websocket"))).toBe(true);
  const output = page.locator(".log-output");
  const atBottom = () => output.evaluate((el) => Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2);
  await expect.poll(atBottom).toBe(true);
  await page.getByRole("button", { name: "Auto-scroll: On" }).click();
  await expect(page.getByRole("button", { name: "Auto-scroll: Off" })).toHaveAttribute("aria-pressed", "false");
  await output.evaluate((el) => { el.scrollTop = 0; });
  await appendFile(path, "appended while reading\n");
  await expect(page.locator(".log-line")).toHaveCount(101);
  expect(await output.evaluate((el) => el.scrollTop)).toBe(0);
  await page.getByRole("button", { name: "Auto-scroll: Off" }).click();
  await expect.poll(atBottom).toBe(true);
  await appendFile(path, "follow me\n");
  await expect(page.locator(".log-line")).toHaveCount(102);
  await expect.poll(atBottom).toBe(true);

  await unlink(rolled);
  await rename(path, rolled);
  await expect(page.getByRole("alert")).toContainText("reappear");
  await writeFile(path, "new generation\n");
  await expect(page.locator(".log-line__text")).toHaveText(["new generation"]);
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await writeFile(path, "");
  await expect(page.getByText("This file is empty.")).toBeVisible();
  await appendFile(path, "after truncate\n");
  await expect(page.locator(".log-line__text")).toHaveText(["after truncate"]);
  expect(polling).toEqual([]);
});

test("active filters apply to new and partial multiline entries and survive reconnect", async ({ page, context }) => {
  await openLive(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  const value = page.locator(".filter-editor").getByLabel("Value", { exact: true });
  await value.fill("needle");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByText("No matching lines. Change or clear the filters.")).toBeVisible();
  // Draft edits must not silently replace the applied filter during a tail update.
  await value.fill("not applied");
  await appendFile(path, "needle continuation\n");
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2"]);
  await appendFile(path, header("WARN", "does not match"));
  await expect(page.getByText("Showing 2 of 3 buffered lines")).toBeVisible();
  await appendFile(path, header("ERROR", "nee").trimEnd());
  await expect(page.getByText("Showing 2 of 4 buffered lines")).toBeVisible();
  await appendFile(path, "dle\n");
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "4"]);

  await context.setOffline(true);
  await expect(page.getByLabel("Live tail status")).not.toHaveText("Live");
  await appendFile(path, header("INFO", "needle while offline"));
  await context.setOffline(false);
  await expect(page.getByLabel("Live tail status")).toHaveText("Live", { timeout: 15000 });
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "4", "5"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(5);
});

test("rolled files and uploads remain static and switching releases the old tail", async ({ page }) => {
  await openLive(page);
  await page.getByLabel(`Rolled files for ${filename}`, { exact: true }).click();
  await page.locator(`.source-file[title="${filename}.1"]`).click();
  await expect(page.locator(".log-line__text")).toHaveText(["rolled snapshot"]);
  await expect(page.getByRole("button", { name: /Auto-scroll/ })).toHaveCount(0);
  await expect(page.getByLabel("Live tail status")).toHaveCount(0);
  await appendFile(rolled, "rolled change\n");
  await appendFile(path, "old subscription update\n");
  await page.waitForTimeout(1200);
  await expect(page.locator(".log-line__text")).toHaveText(["rolled snapshot"]);
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: filename, mimeType: "text/plain", buffer: Buffer.from("uploaded snapshot"),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["uploaded snapshot"]);
  await expect(page.getByRole("button", { name: /Auto-scroll/ })).toHaveCount(0);
});

test("live buffer starts at the latest lines and evicts old lines on append", async ({ page }) => {
  await writeFile(path, Array.from({ length: 10005 }, (_, i) => `line ${i + 1}\n`).join(""));
  await openLive(page);
  await expect(page.locator(".log-line")).toHaveCount(10000);
  await expect(page.locator(".log-line__number").first()).toHaveText("6");
  await expect(page.locator(".message--warning")).toContainText("latest 10,000");
  await appendFile(path, "new final line\n");
  await expect(page.locator(".log-line__number").last()).toHaveText("10006");
  await expect(page.locator(".log-line__number").first()).toHaveText("7");
  await expect(page.locator(".log-line")).toHaveCount(10000);
});

test("incoming lines preserve parser drafts and use the selected format for field filters", async ({ page }) => {
  await openLive(page);
  await page.getByRole("button", { name: "Configure current log file" }).click();
  const format = page.getByLabel("Parsing format for this file");
  await format.selectOption("without_database");
  await appendFile(path, header("INFO", "while configuring"));
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(format).toHaveValue("without_database");
  await page.getByRole("button", { name: "Save and apply settings" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByLabel("Live tail status")).toHaveText("Live");
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.getByRole("combobox", { name: "Field", exact: true }).selectOption("level");
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("WARN");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(0);
  await appendFile(path, "2026-12-01T04:55:01,238 [worker] WARN example.Service - selected format\n");
  await expect(page.locator(".log-line__number")).toHaveText(["3"]);
  await expect(page.locator(".log-level--warn")).toHaveCount(1);
});
