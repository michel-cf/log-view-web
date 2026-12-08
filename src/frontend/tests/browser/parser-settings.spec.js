import { expect, test } from "./fixtures.js";

const formatSelect = (page) => page.getByLabel("Parsing format for this file");
const saveButton = (page) => page.getByRole("button", { name: "Save and apply settings" });
const alternate = "2026-04-10T15:31:35,693 [worker-1] INFO  example.Job.SysOut - \tmessage";

async function openSettings(page) {
  await page.getByRole("button", { name: "Configure current log file" }).click();
}

async function upload(page, name, text = alternate) {
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name, mimeType: "text/plain", buffer: Buffer.from(text),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText(name);
}

async function openServerFile(page) {
  await page.goto("/");
  const locations = page.getByRole("complementary", { name: "Log file locations" });
  await locations.getByText("Application logs", { exact: true }).click();
  await locations.getByRole("button", { name: /alternative\.log/ }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText(/alternative\.log$/);
}

test.beforeEach(async ({ page, request }) => {
  page.on("pageerror", (error) => { throw error; });
  const response = await request.post("/api/locations/application/log", {
    data: { filename: "alternative.log", parser_format: "default" },
  });
  expect(response.ok()).toBe(true);
});

test("server format is saved, restored after reload, filters parsed fields, and resets to default", async ({ page }) => {
  await openServerFile(page);
  await openSettings(page);
  await expect(formatSelect(page)).toHaveValue("default");
  await expect(page.locator(".log-level")).toHaveCount(0);
  await formatSelect(page).selectOption("without_database");
  await expect(page.locator(".log-level")).toHaveCount(0);
  await saveButton(page).click();
  await expect(page.getByRole("dialog", { name: "Log file configuration" })).toHaveCount(0);
  await expect(page.locator(".log-level--info")).toHaveCount(1);
  await expect(page.locator(".log-level--error")).toHaveCount(1);
  await expect(page.locator(".log-field--database")).toHaveCount(0);
  await expect(page.locator(".log-field--class").first()).toHaveText("example.jobs.RefreshJob.SysOut");
  await expect(page.locator(".log-line__text").first()).toContainText(
    "example.jobs.RefreshJob.SysOut - Started refresh",
  );
  await expect(page.locator(".log-line__text").last()).toHaveText("    at example.Helper.run(Helper.java:82)");
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByRole("combobox", { name: "Field", exact: true }).selectOption("level");
  await page.locator(".filter-editor").getByRole("combobox", { name: "Operator", exact: true }).selectOption("equals");
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("ERROR");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3"]);
  await openServerFile(page);
  await openSettings(page);
  await expect(formatSelect(page)).toHaveValue("without_database");
  await expect(page.locator(".log-level")).toHaveCount(2);
  await formatSelect(page).selectOption("default");
  await saveButton(page).click();
  await expect(page.locator(".log-level")).toHaveCount(0);
  await openServerFile(page);
  await openSettings(page);
  await expect(formatSelect(page)).toHaveValue("default");
});

test("upload format uses the loaded file, persists by name, and preserves tabs without empty parentheses", async ({ page }) => {
  await page.goto("/");
  await upload(page, "parser-upload.log");
  // Selecting a different draft upload must not change which file is reparsed.
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "not-loaded.log", mimeType: "text/plain", buffer: Buffer.from("different"),
  });
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await openSettings(page);
  await formatSelect(page).selectOption("without_database");
  await saveButton(page).click();
  await expect(page.locator(".viewer__header h2")).toHaveText("parser-upload.log");
  await expect(page.locator(".log-field--database")).toHaveCount(0);
  expect(await page.locator(".log-line__text").textContent()).toContain("- \tmessage");
  await page.reload();
  await upload(page, "parser-upload.log");
  await openSettings(page);
  await expect(formatSelect(page)).toHaveValue("without_database");
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.locator(".log-level--info")).toHaveCount(1);
  await upload(page, "different-upload.log");
  await openSettings(page);
  await expect(formatSelect(page)).toHaveValue("default");
  await expect(page.locator(".log-level")).toHaveCount(0);
});

test("upload buffer size is applied and restored by filename", async ({ page }) => {
  await page.goto("/");
  await upload(page, "buffer-upload.log", "one\ntwo\nthree\n");
  await openSettings(page);
  await page.getByLabel("Buffered lines for this file").fill("2");
  await saveButton(page).click();
  await expect(page.locator(".log-line__text")).toHaveText(["one", "two"]);
  await upload(page, "buffer-upload.log", "one\ntwo\nthree\n");
  await openSettings(page);
  await expect(page.getByLabel("Buffered lines for this file")).toHaveValue("2");
});

test("save failure preserves filtered view and selection; retry clears filters only on success", async ({ page }) => {
  await openServerFile(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("Started");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await openSettings(page);
  await formatSelect(page).selectOption("without_database");
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/locations/application/log", async (route) => {
    await gate;
    await route.fulfill({ status: 503, json: { error: "Could not save the parser setting." } });
  });
  await saveButton(page).click();
  await expect(formatSelect(page)).toBeDisabled();
  await expect(page.getByRole("button", { name: "Refresh files" })).toBeDisabled();
  release();
  await expect(page.getByRole("alert")).toContainText("Could not save");
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await expect(page.locator(".log-level")).toHaveCount(0);
  await expect(page.locator(".filter-tree__item")).toHaveCount(1);
  await expect(page.getByRole("complementary", { name: "Log file locations" })
    .getByRole("button", { name: /alternative\.log/ })).toHaveAttribute("aria-current", "true");
  await expect(saveButton(page)).toBeEnabled();
  await page.unroute("**/api/locations/application/log");
  await saveButton(page).click();
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await expect(page.locator(".log-line")).toHaveCount(3);
  await expect(page.locator(".log-level")).toHaveCount(2);
});

test("format discovery failure is visible and retry recovers", async ({ page }) => {
  await page.route("**/api/parser-formats", (route) => route.fulfill({ status: 503, body: "unavailable" }));
  await openServerFile(page);
  await openSettings(page);
  await expect(page.getByRole("alert")).toContainText("Parser formats could not be loaded");
  await expect(saveButton(page)).toBeDisabled();
  await page.unroute("**/api/parser-formats");
  await page.getByRole("button", { name: "Retry formats" }).click();
  await expect(formatSelect(page)).toBeEnabled();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
