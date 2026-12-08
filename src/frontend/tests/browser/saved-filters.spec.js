import { expect, test } from "./fixtures.js";
import { writeFile, unlink } from "node:fs/promises";
import { resolve } from "node:path";

const filenames = ["saved-filter-demo.log", "saved-filter-demo.log.1", "saved-filter-demo.log.2"];
const logs = resolve("..", "..", "tests", "fixtures", "logs");
const source = { locationId: "application", filename: filenames[0] };
const tree = {
  operator: "OR", children: [
    { id: "saved-one", enabled: true, field: "message", operator: "contains", value: "keep", children: [] },
  ],
};
let ids = [];

test.beforeAll(async () => {
  await Promise.all(filenames.map((name) => writeFile(resolve(logs, name), "keep\nother")));
});
test.afterAll(async () => {
  await Promise.all(filenames.map((name) => unlink(resolve(logs, name))));
});
test.beforeEach(async ({ page }) => {
  ids = [];
  page.on("pageerror", (error) => { throw error; });
});
test.afterEach(async ({ request }) => {
  for (const id of ids) await request.delete(`/api/saved-filters/${id}`);
});

async function create(request, name, scope = "all", target = source) {
  const response = await request.post("/api/saved-filters", { data: { name, scope, source: target, expression: tree } });
  expect(response.ok()).toBe(true);
  const saved = await response.json();
  ids.push(saved.id);
  return saved;
}

async function open(page, filename = filenames[0], filter = "") {
  await page.goto(`/?location=application&file=${filename}${filter ? `&filter=${filter}` : ""}`);
  await expect(page.locator(".viewer__header h2")).toHaveText(new RegExp(`${filename.replaceAll(".", "\\.")}$`));
}

async function saveDraft(page, name, action = "Save as new filter") {
  await page.getByRole("button", { name: "Save filter tree", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Filter name", { exact: true }).fill(name);
  const responsePromise = page.waitForResponse((response) =>
    response.url().includes("/api/saved-filters") && ["POST", "PUT"].includes(response.request().method()));
  await dialog.getByRole("button", { name: action, exact: true }).click();
  const response = await responsePromise;
  expect(response.ok()).toBe(true);
  const saved = await response.json();
  if (!ids.includes(saved.id)) ids.push(saved.id);
  await expect(dialog).toHaveCount(0);
  return saved;
}

test("named selection and saving share the compact filter toolbar", async ({ page, request }) => {
  const saved = await create(request, "Compact toolbar tree with a long descriptive name");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, filenames[0], saved.id);
  const toolbar = page.locator(".search-controls__toolbar");
  const selection = toolbar.getByLabel("Named filter tree");
  const add = toolbar.getByRole("button", { name: "Add filter", exact: true });
  const save = toolbar.getByRole("button", { name: "Save filter tree", exact: true });
  await expect(selection).toHaveValue(saved.id);
  await expect(page.locator(".saved-filter-controls")).toHaveCount(0);
  const selectionBox = await selection.boundingBox();
  const addBox = await add.boundingBox();
  const saveBox = await save.boundingBox();
  expect(selectionBox.x + selectionBox.width).toBeLessThanOrEqual(addBox.x);
  expect(addBox.x + addBox.width).toBeLessThanOrEqual(saveBox.x);
  expect(Math.abs(selectionBox.y - addBox.y)).toBeLessThan(5);
  expect(saveBox.y).toBe(addBox.y);
  await save.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Filter name", { exact: true })).toHaveValue(saved.name);
  await expect(dialog.getByText(/Bookmarks restore this browser's draft/)).toBeVisible();
  await dialog.getByRole("button", { name: "Close filters", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(selection).toBeVisible();
  await expect(save).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("optional saving, bookmarks, draft edits, update, copy and confirmed deletion", async ({ page, context, request }) => {
  await open(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(1);
  expect(new URL(page.url()).searchParams.has("filter")).toBe(false);
  const saved = await saveDraft(page, "Browser saved tree");
  await expect(page.getByLabel("Named filter tree")).toHaveValue(saved.id);
  expect(new URL(page.url()).searchParams.get("filter")).toBe(saved.id);

  const shared = await context.newPage();
  await shared.goto(page.url());
  await expect(shared.locator(".log-line__text")).toHaveText(["keep"]);
  await shared.close();

  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("other");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await expect(page.getByText(/Unsaved changes/)).toBeVisible();
  const stored = (await (await request.get("/api/saved-filters")).json()).filters.find((item) => item.id === saved.id);
  expect(stored.expression.children[0].value).toBe("keep");
  await page.reload();
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await expect(page.getByText(/Unsaved changes/)).toBeVisible();
  const updated = await saveDraft(page, "Browser updated tree", "Update saved filter");
  expect(updated.id).toBe(saved.id);
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  const copy = await saveDraft(page, "Browser copied tree");
  expect(copy.id).not.toBe(saved.id);

  await page.getByRole("button", { name: "Manage saved filters", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("All saved filter trees").selectOption(copy.id);
  page.once("dialog", (confirmation) => confirmation.dismiss());
  await dialog.getByRole("button", { name: "Delete saved filter", exact: true }).click();
  await expect(dialog.getByLabel("All saved filter trees")).toHaveValue(copy.id);
  page.once("dialog", (confirmation) => confirmation.accept());
  await dialog.getByRole("button", { name: "Delete saved filter", exact: true }).click();
  await expect(dialog.getByText("Filter deleted.", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Close filters", exact: true }).click();
  await expect(page.getByLabel("Named filter tree")).toHaveValue("");
  expect(new URL(page.url()).searchParams.has("filter")).toBe(false);
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
});

test("revert is available only for modified saved filters and persists across refresh", async ({ page, request }) => {
  const saved = await create(request, "Revert draft");
  const revert = page.getByRole("button", { name: "Revert to saved version", exact: true });
  await open(page);
  await expect(revert).toHaveCount(0);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("other");
  await expect(revert).toHaveCount(0);
  await page.getByLabel("Named filter tree").selectOption(saved.id);
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await expect(revert).toHaveCount(0);
  await page.getByRole("button", { name: "Message contains keep", exact: true }).click();
  const editor = page.locator(".filter-editor");
  await editor.getByLabel("Value", { exact: true }).fill("other");
  await expect(revert).toBeVisible();
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await page.reload();
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await revert.click();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await expect(revert).toHaveCount(0);
  await expect(page.getByText("Unsaved changes.", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Named filter tree")).toHaveValue(saved.id);
  expect(new URL(page.url()).searchParams.get("filter")).toBe(saved.id);
  await page.reload();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await expect(revert).toHaveCount(0);

  await page.getByRole("button", { name: "Message contains keep", exact: true }).click();
  await editor.getByRole("combobox", { name: "Operator", exact: true }).selectOption("regex");
  await editor.getByLabel("Value", { exact: true }).fill("[");
  await expect(page.getByRole("button", { name: "Apply", exact: true })).toBeDisabled();
  await expect(revert).toBeEnabled();
  await revert.click();
  await expect(editor.getByLabel("Value", { exact: true })).toHaveValue("keep");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(revert).toHaveCount(0);
  const stored = (await (await request.get("/api/saved-filters")).json()).filters.find((item) => item.id === saved.id);
  expect(stored.expression).toEqual(saved.expression);
});

test("each edit survives refresh without Apply, including invalid drafts and Clear", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await expect(page.locator(".log-line")).toHaveCount(2);
  await page.reload();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await page.getByRole("button", { name: "Message contains keep", exact: true }).click();
  await page.locator(".filter-editor").getByRole("combobox", { name: "Operator", exact: true }).selectOption("regex");
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("[");
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Invalid regular expression");
  await page.getByRole("button", { name: "Message regular expression [", exact: true }).click();
  await expect(page.locator(".filter-editor").getByLabel("Value", { exact: true })).toHaveValue("[");
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await page.reload();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
});

test("tabs isolate drafts by file and named filter, and URL order does not matter", async ({ page, context, request }) => {
  const saved = await create(request, "Draft isolation");
  await open(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("other");
  const other = await context.newPage();
  await open(other, filenames[1]);
  await expect(other.locator(".filter-tree__item")).toHaveCount(0);
  await other.getByRole("button", { name: "Add filter", exact: true }).click();
  await other.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  const named = await context.newPage();
  await open(named, filenames[0], saved.id);
  await expect(named.locator(".log-line__text")).toHaveText(["keep"]);
  await named.getByRole("button", { name: "Message contains keep", exact: true }).click();
  await named.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("missing");
  await page.goto(`/?file=${filenames[0]}&location=application`);
  await expect(page.locator(".log-line__text")).toHaveText(["other"]);
  await other.reload();
  await expect(other.locator(".log-line__text")).toHaveText(["keep"]);
  await named.reload();
  await expect(named.getByText("No matching lines. Change or clear the filters.")).toBeVisible();
  await expect(named.getByLabel("Named filter tree")).toHaveValue(saved.id);
  await other.close();
  await named.close();
});

test("storage failures and malformed drafts are visible without breaking the editor", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await page.evaluate(() => {
    const key = Object.keys(localStorage).find((key) => key.startsWith("log-view-web:filter-draft:"));
    localStorage.setItem(key, '{"operator":"OR","children":[null]}');
  });
  await page.reload();
  await expect(page.getByRole("alert").filter({ hasText: "Could not restore the filter draft" })).toBeVisible();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.evaluate(() => {
    Storage.prototype.setItem = () => { throw new DOMException("Storage full", "QuotaExceededError"); };
  });
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await expect(page.getByRole("alert").filter({ hasText: "Could not store the filter draft" })).toBeVisible();
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await page.addInitScript(() => {
    Storage.prototype.getItem = () => { throw new DOMException("Storage denied", "SecurityError"); };
  });
  await page.reload();
  await expect(page.getByRole("alert").filter({ hasText: "Could not restore the filter draft" })).toBeVisible();
  await expect(page.locator(".log-line")).toHaveCount(2);
});

test("the same filename in different locations has separate drafts", async ({ page, context, request }) => {
  const response = await request.post("/api/locations/application/log", { data: { filename: filenames[0] } });
  expect(response.ok()).toBe(true);
  const payload = await response.json();
  await context.route("**/api/locations/alternate/log", (route) => route.fulfill({ json: payload }));
  await open(page);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  const other = await context.newPage();
  await other.goto(`/?location=alternate&file=${filenames[0]}`);
  await expect(other.locator(".log-line")).toHaveCount(2);
  await expect(other.locator(".filter-tree__item")).toHaveCount(0);
  await other.getByRole("button", { name: "Add filter", exact: true }).click();
  await other.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("other");
  await page.reload();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await other.reload();
  await expect(other.locator(".log-line__text")).toHaveText(["other"]);
  await other.close();
});

test("file, family, global and upload scopes restrict selection and URL restoration", async ({ page, request }) => {
  const exact = await create(request, "Browser exact", "file");
  const family = await create(request, "Browser family", "family", { ...source, filename: filenames[1] });
  const global = await create(request, "Browser global");
  const upload = await create(request, "Browser upload", "file", { kind: "upload", filename: filenames[0] });
  await open(page);
  const options = page.locator("#saved-filter option");
  await expect(options).toHaveCount(4);
  await page.getByLabel("Named filter tree").selectOption(family.id);
  await expect(page.locator(".log-line")).toHaveCount(1);
  await page.getByLabel(`Rolled files for ${filenames[0]}`, { exact: true }).click();
  await page.locator(`.source-file[title="${filenames[1]}"]`).click();
  await expect(page.getByLabel("Named filter tree")).toHaveValue(family.id);
  await expect(options).toHaveCount(3);
  await expect(page.locator(".log-line")).toHaveCount(1);
  await page.locator(`.source-file[title="${filenames[2]}"]`).click();
  await expect(page.getByLabel("Named filter tree")).toHaveValue(family.id);

  await open(page, filenames[1], exact.id);
  await expect(page.getByRole("alert")).toContainText("not available");
  await expect(page.locator(".log-line")).toHaveCount(2);
  await page.getByLabel("Named filter tree").selectOption(global.id);
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.getByLabel("Named filter tree")).toHaveValue(global.id);
  await expect(options).toHaveCount(2);
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: filenames[0], mimeType: "text/plain", buffer: Buffer.from("keep\nother"),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(options).toHaveCount(3);
  await page.getByLabel("Named filter tree").selectOption(upload.id);
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await page.getByRole("button", { name: "Save filter tree", exact: true }).click();
  await expect(page.getByRole("dialog").locator('option[value="family"]')).toBeDisabled();
});

test("manager edits out-of-scope trees without a file and reports save/delete errors", async ({ page, request }) => {
  const saved = await create(request, "Browser managed", "file");
  await page.goto("/");
  await page.getByRole("button", { name: "Manage saved filters", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("All saved filter trees").selectOption(saved.id);
  await dialog.getByRole("button", { name: "Message contains keep", exact: true }).click();
  await dialog.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("edited");
  await dialog.getByLabel("Filter name", { exact: true }).fill("Browser managed renamed");
  await dialog.getByRole("button", { name: "Update saved filter", exact: true }).click();
  await expect(dialog.getByText("Filter saved.", { exact: true })).toBeVisible();
  let stored = (await (await request.get("/api/saved-filters")).json()).filters.find((item) => item.id === saved.id);
  expect(stored.target).toEqual(saved.target);
  expect(stored.expression.children[0].value).toBe("edited");
  await dialog.getByLabel("Available for").selectOption("all");
  await dialog.getByRole("button", { name: "Update saved filter", exact: true }).click();
  await expect(dialog.getByText("Filter saved.", { exact: true })).toBeVisible();
  stored = (await (await request.get("/api/saved-filters")).json()).filters.find((item) => item.id === saved.id);
  expect(stored.scope).toBe("all");

  await page.route(`**/api/saved-filters/${saved.id}`, (route) =>
    route.fulfill({ status: 503, json: { error: "Database unavailable." } }));
  await dialog.getByRole("button", { name: "Update saved filter", exact: true }).click();
  await expect(dialog.getByRole("alert")).toHaveText("Database unavailable.");
  page.once("dialog", (confirmation) => confirmation.accept());
  await dialog.getByRole("button", { name: "Delete saved filter", exact: true }).click();
  await expect(dialog.getByRole("alert")).toHaveText("Database unavailable.");
  await expect(dialog.getByLabel("All saved filter trees")).toHaveValue(saved.id);
});

test("missing bookmarks and failed saves report errors without losing a draft", async ({ page }) => {
  await open(page, filenames[0], "missing-filter");
  await expect(page.getByRole("alert")).toContainText("no longer exists");
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("keep");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page.getByRole("button", { name: "Save filter tree", exact: true }).click();
  await page.route("**/api/saved-filters", (route) => route.request().method() === "POST"
    ? route.fulfill({ status: 503, json: { error: "Cannot save filters." } }) : route.continue());
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Filter name", { exact: true }).fill("Unstored draft");
  await dialog.getByRole("button", { name: "Save as new filter", exact: true }).click();
  await expect(dialog.getByRole("alert")).toHaveText("Cannot save filters.");
  await dialog.getByRole("button", { name: "Close filters", exact: true }).click();
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await expect(page.locator(".filter-editor").getByLabel("Value", { exact: true })).toHaveValue("keep");
});

test("bookmarks retry after storage failure; parser reloads and failed file loads preserve selection", async ({ page, request }) => {
  const saved = await create(request, "Browser retry", "file");
  await page.route("**/api/saved-filters", (route) =>
    route.fulfill({ status: 503, json: { error: "Storage offline." } }));
  await open(page, filenames[0], saved.id);
  await expect(page.getByRole("alert")).toHaveText("Storage offline.");
  expect(new URL(page.url()).searchParams.get("filter")).toBe(saved.id);
  await page.unroute("**/api/saved-filters");
  await page.getByRole("button", { name: "Retry saved filters", exact: true }).click();
  await expect(page.getByLabel("Named filter tree")).toHaveValue(saved.id);
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await page.getByRole("button", { name: "Configure current log file" }).click();
  const parser = page.getByLabel("Parsing format for this file");
  await expect(parser).toBeEnabled();
  await parser.selectOption(await parser.inputValue() === "default" ? "without_database" : "default");
  await page.getByRole("button", { name: "Save and apply settings", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByLabel("Named filter tree")).toHaveValue(saved.id);
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await page.getByRole("button", { name: "Message contains keep", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("other");
  await page.route("**/api/locations/application/log", (route) =>
    route.fulfill({ status: 404, json: { error: "File unavailable." } }));
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.getByRole("alert")).toHaveText("File unavailable.");
  await expect(page.locator(".log-line__text")).toHaveText(["keep"]);
  await expect(page.locator(".filter-editor").getByLabel("Value", { exact: true })).toHaveValue("other");
  await expect(page.getByLabel("Named filter tree")).toHaveValue(saved.id);
  await page.getByLabel("Named filter tree").selectOption("");
  expect(new URL(page.url()).searchParams.has("filter")).toBe(false);
  await expect(page.locator(".filter-editor").getByLabel("Value", { exact: true })).toHaveValue("other");
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".log-line")).toHaveCount(2);
});
