import { expect, test } from "./fixtures.js";
import { FILE_HISTORY_KEY } from "../../src/fileHistory.js";

async function history(page) {
  return page.evaluate((key) => JSON.parse(localStorage.getItem(key)), FILE_HISTORY_KEY);
}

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

test("remote rolled file URLs retain the exact configured reference", async ({ page }) => {
  await page.route("**/api/locations/remote/log", (route) => route.fulfill({
    json: {
      filename: "archive.log", location: { id: "remote", name: "Remote agent" },
      lines: [{ number: 1, text: "remote archive", parsed: null }],
      parser_format: "default", line_buffer_size: 10000, total_lines: 1, truncated: false,
    },
  }));
  await page.goto("/?location=remote&file=service.log.2.tar.gz");
  await expect.poll(() => history(page)).toEqual([{
    location: "Remote agent", filename: "service.log.2.tar.gz",
    reference: { kind: "location", locationId: "remote", filename: "service.log.2.tar.gz" },
  }]);
});
