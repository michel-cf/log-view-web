import { expect, test } from "./fixtures.js";

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

async function openApplication(page) {
  await page.goto("/");
  await page.getByText("Application logs", { exact: true }).click();
  return page.locator('.source-file[title="application.log"]');
}

test("configured locations expand, show sizes, load parsed files, and preserve filters on failure", async ({ page }) => {
  const file = await openApplication(page);
  await expect(page.locator(".file-location")).toHaveCount(3);
  await expect(file).toHaveCount(1);
  await expect(file.locator(".source-file__size")).toHaveText(/\d+ B/);
  await file.click();
  await expect(page).toHaveURL(/\?location=application&file=application\.log$/);
  await expect(file).toHaveAttribute("aria-current", "true");
  await expect(page.locator(".viewer__header h2")).toHaveText(/application\.log$/);
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(page.locator(".log-level--warn")).toHaveCount(1);
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("plain");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2"]);

  await page.route("**/api/locations/application/log", (route) => route.fulfill({
    status: 404, json: { error: "The selected file is unavailable." },
  }));
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.getByRole("alert")).toContainText("unavailable");
  await expect(file).toHaveAttribute("aria-current", "true");
  await expect(page.locator(".log-line__number")).toHaveText(["1", "2"]);
  await expect(page.locator(".filter-tree__item")).toHaveCount(1);
  await expect(page).toHaveURL(/\?location=application&file=application\.log$/);
  await page.unroute("**/api/locations/application/log");

  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.locator(".filter-tree__item")).toHaveCount(0);
  await expect(page.locator(".log-line__text")).toHaveText(["replacement content"]);
  await expect(page.getByRole("button", { name: /other\.log/ })).toHaveAttribute("aria-current", "true");
  await expect(file).not.toHaveAttribute("aria-current");
  await expect(page).toHaveURL(/\?location=application&file=other\.log$/);

  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  await page.getByLabel("Choose a UTF-8 text log").setInputFiles({
    name: "upload.log", mimeType: "text/plain", buffer: Buffer.from("uploaded"),
  });
  await page.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText("upload.log");
  await expect(page.locator(".source-file[aria-current]")).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
});

test("configured file URLs auto-load on reload and can be opened directly", async ({ page, context }) => {
  await page.goto("/?location=application&file=application.log");
  await expect(page.locator(".viewer__header h2")).toHaveText(/application\.log$/);
  await expect(page.locator('.source-file[title="application.log"]')).toHaveAttribute("aria-current", "true");

  await page.reload();
  await expect(page.locator(".log-line")).toHaveCount(2);

  const sharedPage = await context.newPage();
  await sharedPage.goto(page.url());
  await expect(sharedPage.locator(".viewer__header h2")).toHaveText(/application\.log$/);
});

test("file tabs switch without reloading and only the active tab survives refresh", async ({ page }) => {
  let logRequests = 0;
  await page.route("**/api/locations/application/log", async (route) => {
    logRequests += 1;
    await route.continue();
  });
  const application = await openApplication(page);
  await application.click();
  await page.getByRole("button", { name: "Add filter", exact: true }).click();
  await page.locator(".filter-editor").getByLabel("Value", { exact: true }).fill("plain");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page.getByRole("button", { name: /other\.log/ }).click();

  await expect(page.getByRole("tab")).toHaveCount(2);
  await expect(page.getByRole("tab", { name: "other.log", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL(/\?location=application&file=other\.log$/);
  expect(logRequests).toBe(2);

  await application.click();
  await expect(page.locator(".viewer__header h2")).toHaveText(/application\.log$/);
  await expect(application).toHaveAttribute("aria-current", "true");
  await expect(page.locator(".filter-tree__item")).toHaveCount(1);
  await expect(page).toHaveURL(/\?location=application&file=application\.log$/);
  expect(logRequests).toBe(2);

  await page.getByRole("tab", { name: "other.log", exact: true }).click();
  await page.getByRole("tab", { name: "application.log", exact: true }).click();
  await expect(page.locator(".filter-tree__item")).toHaveCount(1);
  await page.reload();
  await expect(page.getByRole("tab")).toHaveCount(1);
  await expect(page.getByRole("tab", { name: "application.log", exact: true })).toHaveAttribute("aria-selected", "true");
  expect(logRequests).toBe(3);
});

test("tabs support individual close, close others, and close all", async ({ page }) => {
  const application = await openApplication(page);
  await application.click();
  const other = page.getByRole("button", { name: /other\.log/ });
  await other.click();
  await page.getByRole("tab", { name: "application.log", exact: true }).click();

  await page.getByRole("tab", { name: "application.log", exact: true })
    .locator("..").getByRole("button", { name: "Close tab", exact: true }).click();
  await expect(page.getByRole("tab")).toHaveCount(1);
  await expect(page.getByRole("tab", { name: "other.log", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL(/\?location=application&file=other\.log$/);
  await expect(page.getByRole("button", { name: "Close others", exact: true })).toBeDisabled();

  await application.click();
  await expect(page.getByRole("tab")).toHaveCount(2);
  await page.getByRole("button", { name: "Close others", exact: true }).click();
  await expect(page.getByRole("tab")).toHaveCount(1);
  await expect(page.getByRole("tab", { name: "application.log", exact: true })).toHaveAttribute("aria-selected", "true");

  await other.click();
  await page.getByRole("button", { name: "Close all", exact: true }).click();
  await expect(page.getByRole("tab")).toHaveCount(0);
  await expect(page.locator(".viewer__header h2")).toHaveText("No log loaded");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("button", { name: "Close all", exact: true })).toBeDisabled();
});

test("new tab is unique and the next new file replaces it", async ({ page }) => {
  const application = await openApplication(page);
  await application.click();
  const newTabButton = page.getByRole("button", { name: "New tab", exact: true });

  await newTabButton.click();
  await expect(page.getByRole("tab", { name: "New tab", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { name: "No log loaded" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Recent files" })).toBeVisible();

  await page.getByRole("tab", { name: "application.log", exact: true }).click();
  await newTabButton.click();
  await expect(page.getByRole("tab", { name: "New tab", exact: true })).toHaveCount(1);
  await expect(page.getByRole("tab", { name: "New tab", exact: true })).toHaveAttribute("aria-selected", "true");

  await page.locator('aside[aria-label="Log file locations"]')
    .getByText("Application logs", { exact: true }).click();
  await page.getByRole("button", { name: /other\.log/ }).click();
  await expect(page.getByRole("tab")).toHaveCount(2);
  await expect(page.getByRole("tab", { name: "New tab", exact: true })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "other.log", exact: true })).toHaveAttribute("aria-selected", "true");
});

test("empty and unavailable locations, refresh errors, and configuration guidance", async ({ page }) => {
  await page.goto("/");
  await page.getByText("No matches", { exact: true }).click();
  await expect(page.getByText("No matching files.", { exact: true })).toBeVisible();
  await page.getByText("Unavailable logs", { exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("could not be listed");

  await page.route("**/api/locations", (route) => route.fulfill({ status: 503, body: "Offline" }));
  await page.getByRole("button", { name: "Refresh files" }).click();
  await expect(page.getByText("Log locations could not be listed. Refresh to try again.")).toBeVisible();
  await page.unroute("**/api/locations");
  await page.route("**/api/locations", (route) => route.fulfill({ json: { locations: [] } }));
  await page.getByRole("button", { name: "Refresh files" }).click();
  await expect(page.getByText(/No log locations configured/)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("refresh updates filenames and sizes while keeping expanded locations", async ({ page }) => {
  await openApplication(page);
  const response = await page.request.get("/api/locations");
  const listing = await response.json();
  listing.locations[0].files = [{ name: "new.log", size: 2048 }];
  await page.route("**/api/locations", (route) => route.fulfill({ json: listing }));
  await page.getByRole("button", { name: "Refresh files" }).click();
  await expect(page.getByRole("button", { name: "new.log 2.0 KB" })).toBeVisible();
  await expect(page.getByRole("button", { name: /application\.log/ })).toHaveCount(0);
});

test("file search filters normal and rolled filenames without losing their groups", async ({ page }) => {
  await page.route("**/api/locations", (route) => route.fulfill({
    json: {
      locations: [{
        id: "busy",
        name: "Busy logs",
        base_path: "C:\\logs",
        error: null,
        files: [
          {
            name: "application.log",
            size: 100,
            rolled_files: [
              { name: "application.log.2026-12-02.gz", size: 80 },
              { name: "application.log.2026-12-01.gz", size: 70 },
            ],
          },
          { name: "worker.log", size: 50, rolled_files: [] },
        ],
      }],
    },
  }));
  await page.goto("/");

  const search = page.getByRole("searchbox", { name: "Search files" });
  await search.fill("2026-12-02");
  await expect(page.getByRole("button", { name: /application\.log 100 B/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /application\.log\.2026-12-02\.gz/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /application\.log\.2026-12-01\.gz/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /worker\.log/ })).toHaveCount(0);

  await search.fill("WORKER");
  await expect(page.getByRole("button", { name: /worker\.log/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /application\.log 100 B/ })).toHaveCount(0);

  await search.fill("missing");
  await expect(page.getByText("No files match your search.")).toBeVisible();
});

test("file controls disable during loading and keyboard navigation works on small screens", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const file = await openApplication(page);
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/locations/application/log", async (route) => {
    await gate;
    await route.continue();
  });
  await file.focus();
  await page.keyboard.press("Enter");
  await expect(file).toBeDisabled();
  await expect(page.getByRole("button", { name: "Refresh files" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Upload file", exact: true })).toBeDisabled();
  release();
  await expect(file).toBeEnabled();
  await expect(page.locator(".log-line")).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("uploads stay out of the workspace and open beside refresh with keyboard dismissal", async ({ page }) => {
  await page.goto("/");
  const upload = page.getByRole("button", { name: "Upload file", exact: true });
  const dialog = page.getByRole("dialog", { name: "Upload file", exact: true });
  await expect(page.getByLabel("Choose a UTF-8 text log")).toHaveCount(0);
  const uploadBounds = await upload.boundingBox();
  const refreshBounds = await page.getByRole("button", { name: "Refresh files" }).boundingBox();
  expect(uploadBounds.y).toBe(refreshBounds.y);
  expect(uploadBounds.x + uploadBounds.width).toBeLessThan(refreshBounds.x);
  const filtersBounds = await page.locator(".search-controls").boundingBox();
  const filesBounds = await page.locator(".file-locations").boundingBox();
  const tabsBounds = await page.locator(".log-tabs").boundingBox();
  expect(tabsBounds.y).toBe(filesBounds.y);
  expect(filtersBounds.y).toBeGreaterThan(tabsBounds.y);

  await upload.focus();
  await page.keyboard.press("Enter");
  await expect(dialog).toBeVisible();
  await expect(page.getByLabel("Choose a UTF-8 text log")).toBeFocused();
  await expect(dialog.getByRole("button", { name: "Load log", exact: true })).toBeDisabled();
  await expect(dialog).toContainText("256 MiB");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(upload).toBeFocused();

  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await upload.click();
    expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(upload).toBeFocused();
  }
});

test("upload popup shows failures, prevents duplicate loads, and closes after a successful retry", async ({ page }) => {
  const file = await openApplication(page);
  await file.click();
  await expect(page.locator(".log-line")).toHaveCount(2);
  await page.getByRole("button", { name: "Upload file", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Upload file", exact: true });
  const input = dialog.getByLabel("Choose a UTF-8 text log");
  await input.setInputFiles({
    name: "popup-upload.log", mimeType: "text/plain", buffer: Buffer.from("popup upload"),
  });
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/log", async (route) => {
    await gate;
    await route.fulfill({ status: 503, json: { error: "Upload temporarily unavailable." } });
  });
  await dialog.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(input).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Loading..." })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Close", exact: true })).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  release();
  await expect(dialog.getByRole("alert")).toHaveText("Upload temporarily unavailable.");
  await expect(page.locator(".log-line")).toHaveCount(2);
  await expect(file).toHaveAttribute("aria-current", "true");
  await expect(input).toBeEnabled();
  await page.unroute("**/api/log");
  await dialog.getByRole("button", { name: "Load log", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".log-line__text")).toHaveText(["popup upload"]);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("tab", { name: "popup-upload.log", exact: true })).toHaveAttribute("aria-selected", "true");

  await page.reload();
  await expect(page.getByRole("tab")).toHaveCount(0);
  await expect(page.locator(".viewer__header h2")).toHaveText("No log loaded");
});
