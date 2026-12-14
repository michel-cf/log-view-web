import { expect, test } from "./fixtures.js";

const line = "2026/05/27 13:12:04,014 CEST [worker] INFO example.Logger - hello";
const pattern = String.raw`(?P<date_time>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2},\d+ CEST) \[(?P<thread>[^]]+)\] (?P<level>\w+) (?P<class_name>\S+) - (?P<message>.*)`;
const timestamp = "%Y/%m/%d %H:%M:%S,%f CEST";

async function upload(page, name, text) {
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name, mimeType: "text/plain", buffer: Buffer.from(text),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText(name);
}

async function openConfiguration(page) {
  await page.getByRole("button", { name: "Configuration", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Configuration", exact: true })).toBeVisible();
  await expect(page.getByLabel("Saved parser")).toBeEnabled();
  await expect(page.getByLabel("Line regular expression")).not.toHaveValue("");
}

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
  await page.goto("/");
});

test("global popup clones, previews first ten lines, accepts custom text and applies a persisted parser", async ({ page }) => {
  const text = Array.from({ length: 12 }, (_, i) => `${line} ${i + 1}`).join("\n");
  await upload(page, "user-formats.log", text);
  await expect(page.getByLabel("Line regular expression")).toHaveCount(0);
  const heading = await page.getByRole("heading", { name: "Log View Web", exact: true }).boundingBox();
  const button = await page.getByRole("button", { name: "Configuration", exact: true }).boundingBox();
  expect(button.x).toBeGreaterThan(heading.x + heading.width);
  expect(button.y).toBeLessThan(heading.y + heading.height);
  await openConfiguration(page);
  const editor = await page.getByLabel("Line regular expression").boundingBox();
  const preview = await page.getByLabel("Test text", { exact: true }).boundingBox();
  expect(preview.x).toBeGreaterThan(editor.x + editor.width);
  const sample = text.split("\n").slice(0, 10).join("\n") + "\n";
  await expect(page.getByLabel("Test text", { exact: true })).toHaveValue(sample);
  await page.getByLabel("Saved parser").selectOption("without_database");
  await expect(page.getByLabel("Parser name")).toHaveValue("Without database");
  await page.getByRole("button", { name: "Clone parser", exact: true }).click();
  await expect(page.getByLabel("Parser name")).toHaveValue("Without database (copy)");
  await page.getByLabel("Parser name").fill("Slash date with CEST");
  await page.getByLabel("Line regular expression").fill(pattern);
  await page.getByLabel("Timestamp format", { exact: true }).fill(timestamp);
  await expect(page.locator(".parser-preview").getByRole("status")).toHaveText("10 of 10 test lines matched");
  await expect(page.locator(".parser-preview__line").first()).toContainText('"date_time": "2026-05-27T13:12:04,014"');
  await page.getByLabel("Test text", { exact: true }).fill(`${line}\nnot representative`);
  await expect(page.locator(".parser-preview").getByRole("status")).toHaveText("1 of 2 test lines matched");
  await expect(page.locator(".parser-preview__line").last()).toContainText("No match");
  await page.getByRole("button", { name: "Use first 10 file lines" }).click();
  await expect(page.getByLabel("Test text", { exact: true })).toHaveValue(sample);
  const saved = page.waitForResponse((response) => response.url().endsWith("/api/parser-formats")
    && response.request().method() === "POST");
  await page.getByRole("button", { name: "Save parser", exact: true }).click();
  const definition = await (await saved).json();
  await expect(page.getByRole("status").filter({ hasText: "Parser saved globally" })).toBeVisible();
  await page.getByRole("button", { name: "Close configuration" }).click();
  await page.getByRole("button", { name: "Configure current log file" }).click();
  await page.getByLabel("Parsing format for this file").selectOption(definition.id);
  await page.getByRole("button", { name: "Save and apply settings" }).click();
  await expect(page.locator(".log-field--date")).toHaveCount(12);
  await expect(page.locator(".log-field--date").first()).toHaveText("2026-05-27T13:12:04,014");
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByRole("combobox", { name: "Field", exact: true }).selectOption("date_time");
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("2026-05-27T13");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(12);
  await openConfiguration(page);
  await expect(page.getByLabel("Saved parser")).toHaveValue(definition.id);
  await page.getByLabel("Line regular expression").fill(pattern.replace("(?P<message>.*)", "hello (?P<message>.*)"));
  await page.getByRole("button", { name: "Save parser", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Parser saved globally" })).toBeVisible();
  await page.getByRole("button", { name: "Close configuration" }).click();
  await expect(page.locator(".log-line__text").first()).toContainText(" - 1");
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await page.reload();
  await upload(page, "user-formats.log", text);
  await page.getByRole("button", { name: "Configure current log file" }).click();
  await expect(page.getByLabel("Parsing format for this file")).toHaveValue(definition.id);
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.locator(".log-line__text").first()).toContainText(" - 1");
  await openConfiguration(page);
  await page.getByLabel("Saved parser").selectOption("without_database");
  await expect(page.getByLabel("Parser name")).toHaveValue("Without database");
  await expect(page.getByLabel("Timestamp format", { exact: true }))
    .toHaveValue("%Y-%m-%dT%H:%M:%S,%f");
  await page.getByLabel("Saved parser").selectOption("with_transaction_id");
  await expect(page.getByLabel("Timestamp format", { exact: true }))
    .toHaveValue("%Y-%m-%dT%H:%M:%S,%f");
});

test("new parser works without a file, validates immediately and renders test content as text", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openConfiguration(page);
  expect(await page.getByRole("dialog").evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.getByRole("button", { name: "New parser", exact: true }).click();
  await expect(page.getByLabel("Parser name")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Save parser", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Use first 10 file lines" })).toBeDisabled();
  await page.getByLabel("Line regular expression").fill("(?P<message>.*)");
  await page.getByLabel("Test text", { exact: true }).fill("<script>throw Error('unsafe')</script>");
  await expect(page.locator(".parser-preview").getByRole("status")).toHaveText("1 of 1 test lines matched");
  await expect(page.locator(".parser-preview__results")).toContainText("<script>throw Error('unsafe')</script>");
  await expect(page.getByRole("button", { name: "Save parser", exact: true })).toBeDisabled();
  await page.getByLabel("Line regular expression").fill("(");
  await expect(page.locator(".parser-preview").getByRole("alert")).toContainText("Invalid parser regular expression");
  await expect(page.locator(".parser-preview__line")).toHaveCount(0);
  await page.getByLabel("Line regular expression").fill("(?P<message>.*)");
  await page.getByLabel("Parser name").fill("Messages only");
  await page.getByRole("button", { name: "Save parser", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Parser saved globally" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Configuration", exact: true })).toBeFocused();
});

test("preview distinguishes a timestamp format failure from a regex failure", async ({ page }) => {
  await openConfiguration(page);
  await page.getByRole("button", { name: "New parser", exact: true }).click();
  await page.getByLabel("Line regular expression").fill(
    String.raw`(?P<date_time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) (?P<message>.*)`,
  );
  await page.getByLabel("Test text", { exact: true }).fill("2024-08-06 13:52:12,048 hello");
  const result = page.locator(".parser-preview__line");
  await expect(result).toContainText("Line 1: Matched, invalid timestamp format");
  await expect(result).toContainText("Suggested Timestamp format: %Y-%m-%d %H:%M:%S,%f");
  await page.getByLabel("Timestamp format", { exact: true }).fill("%Y-%m-%dT%H:%M:%S,%f");
  await expect(result).toContainText("Regex matched, timestamp invalid");
  await expect(result).toContainText("does not match Timestamp format");
  await result.getByRole("button", { name: "Use suggested format" }).click();
  await expect(page.getByLabel("Timestamp format", { exact: true }))
    .toHaveValue("%Y-%m-%d %H:%M:%S,%f");
  await expect(result).toContainText("Line 1: Matched");
});

test("sample preserves blank physical lines and ignores active filters", async ({ page }) => {
  await upload(page, "sample-blank-lines.log", "keep\n\nother\n\n");
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(1);
  await openConfiguration(page);
  await expect(page.getByLabel("Test text", { exact: true })).toHaveValue("keep\n\nother\n\n");
  await expect(page.locator(".parser-preview").getByRole("status")).toHaveText("0 of 4 test lines matched");
  await page.getByLabel("Test text", { exact: true }).fill("custom");
  await page.getByRole("button", { name: "Use first 10 file lines" }).click();
  await expect(page.locator(".parser-preview").getByRole("status")).toHaveText("0 of 4 test lines matched");
});

test("failed global save retains the draft and original definition", async ({ page }) => {
  await openConfiguration(page);
  await page.getByRole("button", { name: "Clone parser", exact: true }).click();
  await page.getByLabel("Parser name").fill("Keep this draft");
  await page.route("**/api/parser-formats", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({ status: 503, json: { error: "Could not save the parser definition." } });
    } else await route.continue();
  });
  await page.getByRole("button", { name: "Save parser", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Could not save");
  await expect(page.getByLabel("Parser name")).toHaveValue("Keep this draft");
  await expect(page.getByRole("button", { name: "Save parser", exact: true })).toBeEnabled();
  await page.unroute("**/api/parser-formats");
  await page.getByRole("button", { name: "Save parser", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Parser saved globally" })).toBeVisible();
});

test("preview responses from older drafts cannot replace the latest result", async ({ page }) => {
  await openConfiguration(page);
  await page.getByRole("button", { name: "New parser", exact: true }).click();
  await page.getByLabel("Line regular expression").fill("(?P<message>.*)");
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/parser-formats/preview", async (route) => {
    if (route.request().postDataJSON().text === "older") {
      await gate;
      await route.fulfill({ json: { lines: [{ number: 1, text: "stale", parsed: null }] } });
    } else await route.continue();
  });
  const older = page.waitForRequest((request) => request.url().endsWith("/preview")
    && request.postDataJSON().text === "older");
  await page.getByLabel("Test text", { exact: true }).fill("older");
  await older;
  await page.getByLabel("Test text", { exact: true }).fill("latest");
  await expect(page.locator(".parser-preview__results")).toContainText('"message": "latest"');
  release();
  await expect(page.locator(".parser-preview__results")).not.toContainText("stale");
});
