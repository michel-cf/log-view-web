import { expect, test } from "@playwright/test";

const id = "0e75bd46-f33f-489b-a7b1-ddd0a96b8ff1";
const className = "com.graco.serp.rest.RestRequestLoggingFilter";
const content = [
  `2026-05-29T11:07:53,483 [main] INFO  txId=${id} ${className} - REST request start: method=GET, uri=/rest/pricing, remoteAddr=127.0.0.1, forwardedFor=null`,
  `2026-05-29T11:07:53,497 [main] ERROR txId=${id} ${className} - REST request failed: method=GET, uri=/rest/pricing, elapsedMs=37, remoteAddr=127.0.0.1, forwardedFor=null, message=boom`,
  `2026-05-29T11:10:36,870 [main] INFOtxId=${id}${className} - Compact transaction line`,
  "2026-05-29T11:11:04,244 [main] INFO  txId= org.springframework.test.context.support.DefaultTestContextBootstrapper - Blank transaction",
  `unparsed txId=${id}`,
].join("\n");

async function upload(page) {
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "transaction-browser.log", mimeType: "text/plain", buffer: Buffer.from(content),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText("transaction-browser.log");
}

async function apply(page) {
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("status")).toHaveCount(0);
}

async function openSettings(page) {
  await page.getByRole("button", { name: "Configure current log file" }).click();
}

test("transaction format renders IDs and exact filtering isolates one transaction through the worker", async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
  await page.goto("/");
  await upload(page);
  await expect(page.locator(".log-field--transaction")).toHaveCount(0);
  await openSettings(page);
  await page.getByLabel("Parsing format for this file").selectOption("with_transaction_id");
  await page.getByRole("button", { name: "Save and apply settings" }).click();
  await expect(page.locator(".log-field--transaction")).toHaveText([
    `txId=${id}`, `txId=${id}`, `txId=${id}`, "txId=",
  ]);
  await expect(page.locator(".log-field--class")).toHaveText([
    className, className, className,
    "org.springframework.test.context.support.DefaultTestContextBootstrapper",
  ]);
  await expect(page.locator(".log-field--database")).toHaveCount(0);
  await expect(page.locator(".log-level--error")).toHaveCount(1);
  const transactionBox = await page.locator(".log-field--transaction").first().boundingBox();
  const classBox = await page.locator(".log-field--class").first().boundingBox();
  expect(classBox.x).toBeGreaterThan(transactionBox.x + transactionBox.width);

  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  const editor = page.locator(".filter-editor");
  await editor.getByRole("combobox", { name: "Field", exact: true }).selectOption("transaction_id");
  await expect(editor.getByRole("combobox", { name: "Operator", exact: true })).toHaveValue("equals");
  await expect(editor.getByText(/Enter the ID without txId=/)).toBeVisible();
  await editor.getByLabel("Value", { exact: true }).fill(id);
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "3"]);
  await expect(page.getByText("Showing 3 of 5 buffered lines")).toBeVisible();
  await expect(page.getByRole("button", { name: `Transaction ID equals ${id}`, exact: true })).toBeVisible();

  await editor.getByLabel("Value", { exact: true }).fill(id.slice(0, 8));
  await apply(page);
  await expect(page.getByText("No matching lines. Change or clear the filters.")).toBeVisible();
  await editor.getByRole("combobox", { name: "Operator", exact: true }).selectOption("contains");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2", "3"]);
  await editor.getByRole("combobox", { name: "Operator", exact: true }).selectOption("equals");
  await editor.getByLabel("Value", { exact: true }).fill(id);
  await page.getByRole("button", { name: "Add child (AND)", exact: true }).click();
  await editor.getByRole("combobox", { name: "Field", exact: true }).selectOption("level");
  await editor.getByLabel("Value", { exact: true }).fill("ERROR");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["2"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(5);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await editor.getByRole("combobox", { name: "Field", exact: true }).selectOption("transaction_id");
  await editor.getByLabel("Value", { exact: true }).fill("");
  await apply(page);
  await expect(page.locator(".log-line__number")).toHaveText(["4", "5"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();

  await page.reload();
  await upload(page);
  await openSettings(page);
  await expect(page.getByLabel("Parsing format for this file")).toHaveValue("with_transaction_id");
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.locator(".log-field--transaction")).toHaveCount(4);

  await openSettings(page);
  await page.getByLabel("Parsing format for this file").selectOption("without_database");
  await page.getByRole("button", { name: "Save and apply settings" }).click();
  await expect(page.locator(".log-field--transaction")).toHaveCount(0);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await editor.getByRole("combobox", { name: "Field", exact: true }).selectOption("transaction_id");
  await editor.getByRole("combobox", { name: "Operator", exact: true }).selectOption("contains");
  await editor.getByLabel("Value", { exact: true }).fill("");
  await apply(page);
  await expect(page.getByText("No matching lines. Change or clear the filters.")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
