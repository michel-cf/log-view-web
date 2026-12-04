import { test as base, expect } from "@playwright/test";

export const test = base.extend({
  authenticatedSession: [async ({ playwright }, use) => {
    const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:5057" });
    const bootstrap = await (await request.get("/api/auth/session")).json();
    const response = await request.post("/api/auth/login", {
      headers: { "X-CSRF-Token": bootstrap.csrf_token },
      data: { username: "browser-test", password: "browser-test-password" },
    });
    expect(response.ok()).toBeTruthy();
    const session = await response.json();
    await use({ storageState: await request.storageState(), csrf: session.csrf_token });
    await request.dispose();
  }, { scope: "worker" }],
  storageState: async ({ authenticatedSession }, use) => use(authenticatedSession.storageState),
  extraHTTPHeaders: async ({ authenticatedSession }, use) => use({ "X-CSRF-Token": authenticatedSession.csrf }),
});

export { expect };
