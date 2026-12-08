import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
import process from "node:process";

const defaultPython =
  process.platform === "win32"
    ? resolve("..", "..", ".venv", "Scripts", "python.exe")
    : resolve("..", "..", ".venv", "bin", "python");

const pythonBin = process.env.PYTHON_BIN || defaultPython;

export default defineConfig({
  testDir: "./tests/browser",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5057",
    browserName: "chromium",
  },
  webServer: {
    command: `"${pythonBin}" -m log_view_web --port 5057"`,
    url: "http://127.0.0.1:5057",
    reuseExistingServer: false,
    env: {
      LOG_VIEW_WEB_CONFIG: resolve("..", "..", "tests", "fixtures", "locations.yaml"),
      LOG_VIEW_WEB_DATABASE: resolve("test-results", "settings.sqlite3"),
      LOG_VIEW_WEB_USERS: resolve("..", "..", "tests", "fixtures", "users.yaml"),
      LOG_VIEW_WEB_AUTH_DATABASE: resolve("test-results", "auth.sqlite3"),
      LOG_VIEW_WEB_COOKIE_SECURE: "false",
    },
  },
});
