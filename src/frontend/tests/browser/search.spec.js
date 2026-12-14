import { expect, test } from "./fixtures.js";

const logLine = (level, message, thread = "worker-1", className = "example.Service", date = "2026-12-01T04:55:01,238") =>
  `${date} [${thread}] ${level} ${className} (Applications) - ${message}`;
const fixture = [
  logLine("ERROR", "request timeout", "worker-2"),
  logLine("WARN", "timeout"),
  logLine("INFO", "timeout", "worker-3", "example.Emailer"),
  logLine("ERROR", "success"),
  "    at example.Service.timeout",
].join("\n");

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

async function upload(page, content = fixture, name = "application.log") {
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name, mimeType: "text/plain", buffer: Buffer.from(content),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
}

async function setCondition(row, field, operator, value) {
  await row.getByRole("combobox", { name: "Field", exact: true }).selectOption(field);
  await row.getByRole("combobox", { name: "Operator", exact: true }).selectOption(operator);
  await row.getByLabel("Value", { exact: true }).fill(value);
}

async function addFilter(page) {
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  return page.locator(".filter-editor");
}

async function apply(page) {
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toHaveCount(0);
}

test("filter tree AND/OR branches, draft/apply, clear, counts, numbering and colors", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Apply", exact: true })).toBeDisabled();
  await expect(page.getByRole("heading", { name: "No log loaded" })).toBeVisible();
  await upload(page);
  await addFilter(page);
  await setCondition(page.locator(".filter-editor"), "message", "contains", "timeout");
  await page.getByRole("button", { name: "Add child (AND)", exact: true }).click();
  await setCondition(page.locator(".filter-editor"), "level", "equals", "ERROR");
  await page.getByRole("button", { name: "Clone", exact: true }).click();
  await setCondition(page.locator(".filter-editor"), "level", "equals", "WARN");
  await expect(page.locator(".filter-tree__item")).toHaveCount(3);
  await expect(page.locator(".filter-tree__branch")).toHaveText(["OR", "AND", "AND"]);
  await apply(page);
  await expect(page.getByText("Showing 4 of 5 buffered lines")).toBeVisible();
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "4", "5"]);
  await expect(page.locator(".log-level--error")).toHaveCount(2);
  await expect(page.locator(".log-level--warn")).toHaveCount(1);

  await page.getByRole("button", { name: /Message contains timeout/ }).click();
  await page.locator(".filter-editor").getByLabel("Value").fill("missing");
  await expect(page.locator(".log-line")).toHaveCount(4);
  await apply(page);
  await expect(page.getByText("No matching lines. Change or clear the filters.")).toBeVisible();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(5);
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "3", "4", "5"]);
  await expect(page.locator(".log-line__text").last()).toHaveText("    at example.Service.timeout");
});

test("full-screen view fills the browser and keeps the filter tree available", async ({ page }) => {
  await page.goto("/");
  await upload(page);
  await addFilter(page);
  await page.getByRole("button", { name: "View full screen" }).click();

  const panel = page.locator(".log-view-panel--fullscreen");
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Filter tree" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: "application.log" })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Exit full screen" })).toBeVisible();
  await expect(panel).toHaveCSS("position", "fixed");
  await expect(panel).toHaveCSS("inset", "0px");
  const headingBox = await panel.getByRole("heading", { name: "application.log" }).boundingBox();
  const countBox = await panel.getByText("5 lines", { exact: true }).boundingBox();
  expect(Math.abs(headingBox.y - countBox.y)).toBeLessThan(12);

  const filterPanel = panel.locator(".search-controls");
  const resizeHandle = panel.getByRole("separator", { name: "Resize filter tree" });
  const initialHeight = (await filterPanel.boundingBox()).height;
  const contentHeight = await filterPanel.evaluate((element) => element.scrollHeight);
  expect(Math.abs(initialHeight - contentHeight)).toBeLessThan(4);
  const handleBox = await resizeHandle.boundingBox();
  await page.mouse.move(handleBox.x + handleBox.width / 2, handleBox.y + handleBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(handleBox.x + handleBox.width / 2, handleBox.y + 100);
  await page.mouse.up();
  expect((await filterPanel.boundingBox()).height).toBeGreaterThan(initialHeight + 40);

  await page.keyboard.press("Escape");
  await expect(page.locator(".log-view-panel--fullscreen")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "View full screen" })).toBeVisible();
});

test("date range validation, literal/regex/wildcard modes, and unmatched lines", async ({ page }) => {
  await page.goto("/");
  await upload(page);
  await addFilter(page);
  const row = page.locator(".filter-editor");
  await setCondition(row, "date_time", "equals", "2026-02-30T04:55:01,238");
  await expect(row.getByRole("alert")).toContainText("valid date-time");
  await expect(page.getByRole("button", { name: "Apply", exact: true })).toBeDisabled();
  await row.getByLabel("Value").fill("2026-12-01T04:55:01,238");
  await row.getByRole("combobox", { name: "Operator", exact: true }).selectOption("between");
  await row.getByLabel("End", { exact: true }).fill("2026-12-01T04:55:01,237");
  await expect(row.getByRole("alert")).toContainText("start date-time");
  await row.getByLabel("End", { exact: true }).fill("2026-12-01T04:55:01,238");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(5);
  await row.getByRole("combobox", { name: "Operator", exact: true }).selectOption("equals");
  await row.getByLabel("Value").fill("2026-12-01T04:55");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(5);
  await row.getByLabel("Value").fill("2026-12-01T04");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(5);
  await setCondition(row, "message", "wildcard", "*timeout*");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(5);
  await row.getByLabel("Value").fill("\\x");
  await expect(row.getByRole("alert")).toContainText("Wildcard escapes");
  await expect(page.getByRole("button", { name: "Apply", exact: true })).toBeDisabled();
  await setCondition(row, "message", "regex", "^timeout$|success");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);
  await row.getByLabel("Value").fill("[");
  await expect(row.getByRole("alert")).toContainText("Invalid regular expression");
  await expect(page.locator(".log-line")).toHaveCount(4);
  await setCondition(row, "message", "contains", "*timeout*");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(0);
  await row.getByLabel("Value").fill("REQUEST TIMEOUT");
  await row.getByLabel("Case sensitive").uncheck();
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
});

test("OR siblings can be cloned, disabled, indented, moved out, and keyboard-applied", async ({ page }) => {
  await page.goto("/");
  await upload(page);
  await addFilter(page);
  await setCondition(page.locator(".filter-editor"), "thread", "equals", "worker-1");
  await page.getByRole("button", { name: "Clone", exact: true }).click();
  await setCondition(page.locator(".filter-editor"), "class_name", "contains", "Emailer");
  await page.locator(".filter-editor").getByLabel("Value").press("Enter");
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);

  await page.getByRole("button", { name: "Make child", exact: true }).click();
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(0);
  await page.getByRole("button", { name: "Move out", exact: true }).click();
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(4);

  await page.locator(".filter-tree__enabled").first().uncheck();
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["3"]);
  await page.locator(".filter-tree__enabled").first().check();

  await upload(page, logLine("CUSTOM", "new file"), "replacement.log");
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await addFilter(page);
  await setCondition(page.locator(".filter-editor"), "level", "equals", "CUSTOM");
  await apply(page);
  await expect(page.locator(".log-line")).toHaveCount(1);
});

test("large files search only the buffer, preserve totals, and distinguish empty files", async ({ page }) => {
  await page.goto("/");
  await upload(page, `${"ordinary\n".repeat(10000)}outside-buffer`, "large.log");
  await expect(page.getByText("Showing 10,000 of 10,000 buffered lines")).toBeVisible();
  await expect(page.locator(".viewer__header")).toContainText("10,001 lines");
  await expect(page.getByText("The remaining lines are not searched.", { exact: false })).toBeVisible();
  await addFilter(page);
  await setCondition(page.locator(".filter-editor"), "message", "contains", "outside-buffer");
  await apply(page);
  await expect(page.getByText("Showing 0 of 10,000 buffered lines")).toBeVisible();
  await expect(page.locator(".viewer__header")).toContainText("10,001 lines");
  await upload(page, "", "empty.log");
  await expect(page.getByText("This file is empty.")).toBeVisible();
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
});

test("expensive regex times out without freezing UI or replacing successful results; Clear recovers", async ({ page }) => {
  await page.goto("/");
  await upload(page, `keep\n${"a".repeat(100)}!`, "expensive.log");
  await addFilter(page);
  const row = page.locator(".filter-editor");
  await setCondition(row, "message", "contains", "keep");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await setCondition(row, "message", "regex", "^(a+)+$");
  await page.evaluate(() => {
    window.searchHeartbeats = 0;
    window.searchHeartbeatTimer = setInterval(() => { window.searchHeartbeats += 1; }, 25);
  });
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("1,000 ms limit", { timeout: 5000 });
  expect(await page.evaluate(() => window.searchHeartbeats)).toBeGreaterThan(10);
  await page.evaluate(() => clearInterval(window.searchHeartbeatTimer));
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("new Apply, Clear, and uploads invalidate pending worker results, including failed uploads", async ({ page }) => {
  await page.goto("/");
  await upload(page, `keep\n${"a".repeat(100)}!`, "pending.log");
  await addFilter(page);
  const row = page.locator(".filter-editor");
  await setCondition(row, "message", "regex", "^(a+)+$");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await row.getByLabel("Value").fill("^keep$");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);
  await row.getByLabel("Value").fill("^(a+)+$");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await addFilter(page);
  await setCondition(row, "message", "regex", "^(a+)+$");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "invalid.log", mimeType: "text/plain", buffer: Buffer.from([255]),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("not valid UTF-8");
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.getByRole("heading", { name: "pending.log", exact: true })).toBeVisible();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(page.locator(".filter-tree__item")).toHaveCount(1);
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await upload(page, "replacement", "replacement.log");
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await expect(page.locator(".log-line__text")).toHaveText(["replacement"]);
  await expect(page.getByRole("alert")).toHaveCount(0);
});
