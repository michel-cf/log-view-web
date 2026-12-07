import { expect, test } from "./fixtures.js";
import { FILE_HISTORY_KEY } from "../../src/fileHistory.js";

async function history(page) {
  return page.evaluate((key) => JSON.parse(localStorage.getItem(key)), FILE_HISTORY_KEY);
}

function configuredEntry(filename, locationId = "application", location = "Application logs") {
  return { location, filename, reference: { kind: "location", locationId, filename } };
}

async function seedHistory(page, entries) {
  await page.addInitScript(({ key, entries }) => {
    localStorage.setItem(key, JSON.stringify(entries));
  }, { key: FILE_HISTORY_KEY, entries });
}

test("empty viewer shows the first 10 recent files and expands all 50 on narrow screens", async ({ page }) => {
  const entries = Array.from({ length: 50 }, (_, i) => configuredEntry(
    `${i}-${"long-filename-".repeat(12)}.log`, "application", "Long location ".repeat(20),
  ));
  await seedHistory(page, entries);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const recent = page.getByRole("region", { name: "Recent files" });
  await expect(page.getByRole("heading", { name: "No log loaded" })).toBeVisible();
  await expect(recent.getByRole("listitem")).toHaveCount(10);
  await expect(recent.locator(".source-file__name")).toHaveText(entries.slice(0, 10).map((e) => e.filename));
  await expect(recent.locator(".file-history__location").first()).toHaveText(entries[0].location.trim());
  const expand = recent.getByRole("button", { name: "Show all 50 files" });
  await expect(expand).toHaveAttribute("aria-expanded", "false");
  await expand.focus();
  await page.keyboard.press("Enter");
  await expect(recent.getByRole("listitem")).toHaveCount(50);
  await expect(recent.getByRole("button", { name: "Show fewer" })).toHaveAttribute("aria-expanded", "true");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await recent.getByRole("button", { name: "Show fewer" }).click();
  await expect(recent.getByRole("listitem")).toHaveCount(10);
  expect(await history(page)).toEqual(entries);
});

for (const count of [0, 1, 10]) {
  test(`history with ${count} entries has no expand button`, async ({ page }) => {
    await seedHistory(page, Array.from({ length: count }, (_, i) => configuredEntry(`${i}.log`)));
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "No log loaded" })).toBeVisible();
    await expect(page.locator(".file-history__list li")).toHaveCount(count);
    await expect(page.getByRole("button", { name: /Show all .* files/ })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Recent files" })).toHaveCount(count ? 1 : 0);
  });
}

test("selecting history opens the exact source, updates recency, and hides history", async ({ page }) => {
  await seedHistory(page, [configuredEntry("other.log"), configuredEntry("application.log")]);
  await page.goto("/");
  const request = page.waitForRequest("**/api/locations/application/log");
  const recent = page.getByRole("region", { name: "Recent files" });
  await recent.getByRole("button", { name: "application.log Application logs", exact: true }).focus();
  await page.keyboard.press("Enter");
  expect((await request).postDataJSON()).toEqual({ filename: "application.log" });
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(recent).toHaveCount(0);
  await expect(page).toHaveURL(/\?location=application&file=application\.log$/);
  expect((await history(page)).map((entry) => entry.filename)).toEqual(["application.log", "other.log"]);
});

test("history in a new tab switches to an already open file", async ({ page }) => {
  await seedHistory(page, [configuredEntry("other.log"), configuredEntry("application.log")]);
  await page.goto("/");
  await page.getByRole("region", { name: "Recent files" })
    .getByRole("button", { name: "application.log Application logs", exact: true }).click();
  await page.getByRole("button", { name: "New tab", exact: true }).click();

  await page.getByRole("region", { name: "Recent files" })
    .getByRole("button", { name: "application.log Application logs", exact: true }).click();

  await expect(page.getByRole("tab")).toHaveCount(2);
  await expect(page.getByRole("tab", { name: "application.log", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tab", { name: "New tab", exact: true })).toHaveCount(1);
});

test("loading disables history entries and a failed open leaves the list available", async ({ page }) => {
  const entries = [configuredEntry("missing.log"), configuredEntry("application.log")];
  await seedHistory(page, entries);
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/locations/application/log", async (route) => {
    await gate;
    await route.fulfill({ status: 404, json: { error: "The selected file is unavailable." } });
  });
  await page.goto("/");
  const recent = page.getByRole("region", { name: "Recent files" });
  await recent.getByRole("button", { name: "missing.log Application logs" }).click();
  await expect(recent.getByRole("button").first()).toBeDisabled();
  await expect(recent.getByRole("button").last()).toBeDisabled();
  release();
  await expect(page.getByRole("alert")).toContainText("unavailable");
  await expect(recent.getByRole("button").last()).toBeEnabled();
  expect(await history(page)).toEqual(entries);
  await page.unroute("**/api/locations/application/log");
  await recent.getByRole("button", { name: "application.log Application logs" }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
});

test("upload history prompts for re-selection and opens the chosen file", async ({ page }) => {
  await seedHistory(page, [{
    location: "Uploaded files", filename: "upload.log",
    reference: { kind: "upload", filename: "upload.log", size: 8, lastModified: 100 },
  }]);
  await page.goto("/");
  const recent = page.getByRole("region", { name: "Recent files" });
  await recent.getByRole("button", { name: /upload.log Uploaded files Select the file again/ }).click();
  const dialog = page.getByRole("dialog", { name: "Upload file", exact: true });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "upload.log", mimeType: "text/plain", buffer: Buffer.from("uploaded"),
  });
  await dialog.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["uploaded"]);
  await expect(recent).toHaveCount(0);
});

test("invalid stored history is reported without blocking ordinary file selection", async ({ page }) => {
  await seedHistory(page, [{}]);
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Could not restore the file history");
  await expect(page.getByRole("region", { name: "Recent files" })).toHaveCount(0);
  await page.getByText("Application logs", { exact: true }).click();
  await page.getByRole("button", { name: /application\.log/ }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
  expect(await history(page)).toEqual([{}]);
});

test("successful opens persist labels and references, reorder on reopen, and survive reload", async ({ page }) => {
  await page.goto("/?location=application&file=application.log");
  const application = {
    location: "Application logs", filename: "application.log",
    reference: { kind: "location", locationId: "application", filename: "application.log" },
  };
  await expect.poll(() => history(page)).toEqual([application]);
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect.poll(async () => (await history(page))?.map((item) => item.filename))
    .toEqual(["other.log", "application.log"]);
  await page.getByRole("button", { name: /application\.log/ }).click();
  await expect.poll(async () => (await history(page))?.map((item) => item.filename))
    .toEqual(["application.log", "other.log"]);
  await page.reload();
  await expect(page.locator(".log-line")).toHaveCount(2);
  expect((await history(page))[0]).toEqual(application);
  expect(await history(page)).toHaveLength(2);

  await page.route("**/api/locations/application/log", (route) => route.fulfill({
    status: 404, json: { error: "The selected file is unavailable." },
  }));
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.getByRole("alert")).toContainText("unavailable");
  expect((await history(page))[0]).toEqual(application);
  expect(await history(page)).toHaveLength(2);

  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "upload.log", mimeType: "text/plain", buffer: Buffer.from("uploaded"),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText("upload.log");
  expect((await history(page))[0]).toEqual({
    location: "Uploaded files", filename: "upload.log",
    reference: { kind: "upload", filename: "upload.log", size: 8, lastModified: expect.any(Number) },
  });
});

test("storage errors are visible without failing a successful file load", async ({ page }) => {
  await page.addInitScript((key) => {
    const setItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (name, value) {
      if (name === key) throw new DOMException("Quota exceeded", "QuotaExceededError");
      return setItem.call(this, name, value);
    };
  }, FILE_HISTORY_KEY);
  await page.goto("/?location=application&file=application.log");
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(page.getByRole("alert")).toContainText("Could not store the file history");
  await expect(page.getByRole("button", { name: /application\.log/ })).toHaveAttribute("aria-current", "true");
});

test("remote rolled history entries open and retain the exact configured reference", async ({ page }) => {
  await seedHistory(page, [configuredEntry("service.log.2.tar.gz", "remote", "Remote agent")]);
  await page.route("**/api/locations/remote/log", (route) => route.fulfill({
    json: {
      filename: "archive.log", location: { id: "remote", name: "Remote agent" },
      lines: [{ number: 1, text: "remote archive", parsed: null }],
      parser_format: "default", line_buffer_size: 10000, total_lines: 1, truncated: false,
    },
  }));
  await page.goto("/");
  await page.getByRole("region", { name: "Recent files" })
    .getByRole("button", { name: "service.log.2.tar.gz Remote agent" }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["remote archive"]);
  await expect(page).toHaveURL(/\?location=remote&file=service\.log\.2\.tar\.gz$/);
  await expect.poll(() => history(page)).toEqual([{
    location: "Remote agent", filename: "service.log.2.tar.gz",
    reference: { kind: "location", locationId: "remote", filename: "service.log.2.tar.gz" },
  }]);
});
