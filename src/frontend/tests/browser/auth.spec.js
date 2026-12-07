import { expect, test } from "@playwright/test";

async function login(page) {
  await page.getByLabel("Username", { exact: true }).fill("browser-test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
}

test("login protects the viewer, persists across reload, and logout revokes access", async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Configuration", exact: true })).toHaveCount(0);
  expect((await page.request.get("/api/locations")).status()).toBe(401);
  await page.getByLabel("Username", { exact: true }).fill("browser-test");
  await page.getByLabel("Password", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Invalid username or password.");
  await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
  await login(page);
  await expect(page.getByRole("button", { name: "Configuration", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
  expect((await page.request.get("/api/locations")).status()).toBe(401);
});

test("expired session unmounts the viewer and permits signing back in", async ({ page }) => {
  await page.goto("/");
  await login(page);
  const session = await (await page.request.get("/api/auth/session")).json();
  expect((await page.request.post("/api/auth/logout", {
    headers: { "X-CSRF-Token": session.csrf_token },
  })).ok()).toBeTruthy();
  await page.getByRole("button", { name: "Refresh files", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("session has ended");
  await login(page);
  await expect(page.getByRole("button", { name: "Configuration", exact: true })).toBeVisible();
});

test("logout from another tab ends a live socket and hides its log", async ({ page }) => {
  await page.goto("/?location=application&file=application.log");
  await login(page);
  await expect(page.locator(".viewer__header h2")).toContainText("application.log");
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  const session = await (await page.request.get("/api/auth/session")).json();
  await page.request.post("/api/auth/logout", { headers: { "X-CSRF-Token": session.csrf_token } });
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.locator(".log-line")).toHaveCount(0);
});
