import { expect, test } from "@playwright/test";

const transactionId = "bc39c016-2019-414f-9297-42ba1862d867";
const className = "com.graco.serp.rest.RestRequestLoggingFilter";
const content = [
  "unparsed preamble",
  `2026-05-29T11:10:36,854 [main] ERRORtxId=${transactionId}${className} - REST request failed: message=boom`,
  "java.io.IOException: boom",
  `\tat ${className}.doFilter(RestRequestLoggingFilter.java:60) [classes/:?]`,
  "\tat org.junit.runners.ParentRunner.run(ParentRunner.java:413) [junit.jar:?]",
  `2026-05-29T11:10:36,870 [main] INFOtxId=4e97903d-b99f-4f2e-8925-d0c9b635b8f5${className} - REST request end: status=200`,
  "completion detail",
].join("\n");

async function setCondition(editor, field, operator, value) {
  await editor.getByRole("combobox", { name: "Field", exact: true }).selectOption(field);
  await editor.getByRole("combobox", { name: "Operator", exact: true }).selectOption(operator);
  await editor.getByLabel("Value", { exact: true }).fill(value);
}

async function apply(page) {
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toHaveCount(0);
}

test("filters show complete multiline entries and message search includes continuations", async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
  await page.goto("/");
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "multiline-browser.log", mimeType: "text/plain", buffer: Buffer.from(content),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await page.getByRole("button", { name: "Configure current log file" }).click();
  const format = page.getByLabel("Parsing format for this file");
  if (await format.inputValue() !== "with_transaction_id") {
    await format.selectOption("with_transaction_id");
    await page.getByRole("button", { name: "Save and apply settings" }).click();
  } else {
    await page.getByRole("button", { name: "Close", exact: true }).click();
  }
  await expect(page.locator(".log-line")).toHaveCount(7);

  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  const editor = page.locator(".filter-editor");
  await setCondition(editor, "transaction_id", "equals", transactionId);
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);
  await expect(page.getByText("Showing 4 of 7 buffered lines")).toBeVisible();
  await expect(page.locator(".log-level--error")).toHaveCount(1);
  await expect(page.getByText("java.io.IOException: boom", { exact: true })).toBeVisible();

  await setCondition(editor, "message", "contains", "ParentRunner.java:413");
  await expect(editor.getByText(/Continuation lines and stack traces/)).toBeVisible();
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);

  await setCondition(editor, "message", "regex", "IOException:[\\s\\S]*ParentRunner\\.run");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);

  await setCondition(editor, "transaction_id", "equals", transactionId);
  await page.getByRole("button", { name: "Add child (AND)", exact: true }).click();
  await setCondition(editor, "message", "contains", "IOException");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2", "3", "4", "5"]);

  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await setCondition(editor, "message", "contains", "unparsed preamble");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1"]);

  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await setCondition(editor, "level", "equals", "INFO");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["6", "7"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "3", "4", "5", "6", "7"]);
});
