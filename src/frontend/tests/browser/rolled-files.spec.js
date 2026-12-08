import { expect, test } from "./fixtures.js";
import { execFileSync } from "node:child_process";
import { writeFile, rm } from "node:fs/promises";
import { resolve } from "node:path";
import { gzipSync } from "node:zlib";
import { pythonBin } from "../python.js";

const logs = resolve("..", "..", "tests", "fixtures", "logs");
const base = "rolled-demo.log";
const gzipName = `${base}.1.gz`;
const tarName = `${base}.2.tar.gz`;
const plainName = `${base}.10`;
const dateName = "rolled-demo.2026-11-10.log";
const orphan = "rolled-orphan.log.1.gz";
const content = "2026-04-10T15:31:35,693 [worker] INFO example.Logger - rolled message";
const names = [base, gzipName, tarName, plainName, dateName, orphan];
let archive;

test.beforeAll(async () => {
  archive = execFileSync(pythonBin, ["-c", `
import io, sys, tarfile
data = b"tar archive content"
buffer = io.BytesIO()
with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
    member = tarfile.TarInfo("logs/archived.log")
    member.size = len(data)
    archive.addfile(member, io.BytesIO(data))
sys.stdout.buffer.write(buffer.getvalue())
`]);
  await Promise.all([
    writeFile(resolve(logs, base), content),
    writeFile(resolve(logs, gzipName), gzipSync(content)),
    writeFile(resolve(logs, tarName), archive),
    writeFile(resolve(logs, plainName), "numbered plain"),
    writeFile(resolve(logs, dateName), "dated plain"),
    writeFile(resolve(logs, orphan), gzipSync("orphan content")),
  ]);
});

test.afterAll(async () => {
  await Promise.all(names.map((name) => rm(resolve(logs, name), { force: true })));
});

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

async function openGroup(page) {
  await page.goto("/");
  await page.getByText("Application logs", { exact: true }).click();
  const toggle = page.getByLabel(`Rolled files for ${base}`, { exact: true });
  await toggle.focus();
  await page.keyboard.press("Enter");
  return toggle.locator("..");
}

test("rolls are nested once, naturally sorted, load gzip/tar/plain and inherit parser settings", async ({ page, request }) => {
  const saved = await request.post("/api/locations/application/log", {
    data: { filename: base, parser_format: "without_database" },
  });
  expect(saved.ok()).toBe(true);
  const group = await openGroup(page);
  await expect(group.locator(".source-file__name")).toHaveText([dateName, gzipName, tarName, plainName]);
  await expect(page.getByText("Rolled files (4)", { exact: true })).toBeVisible();
  await expect(page.locator(`.source-file[title="${gzipName}"]`)).toHaveCount(1);
  await group.getByRole("button", { name: new RegExp(gzipName.replaceAll(".", "\\.")) }).click();
  await expect(page.locator(".viewer__header h2")).toHaveText(new RegExp(`${gzipName.replaceAll(".", "\\.")}$`));
  await expect(page.locator(".log-level--info")).toHaveCount(1);
  await page.getByRole("button", { name: "Configure current log file" }).click();
  await expect(page.getByLabel("Parsing format for this file")).toHaveValue("without_database");
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(group.locator(`[title="${gzipName}"]`)).toHaveAttribute("aria-current", "true");
  await group.locator(`[title="${tarName}"]`).click();
  await expect(page.locator(".log-line__text")).toHaveText(["tar archive content"]);
  await group.locator(`[title="${plainName}"]`).click();
  await expect(page.locator(".log-line__text")).toHaveText(["numbered plain"]);
  await group.locator(`[title="${dateName}"]`).click();
  await expect(page.locator(".log-line__text")).toHaveText(["dated plain"]);
  await page.getByRole("button", { name: "Refresh files" }).click();
  await expect(group.locator(`[title="${dateName}"]`)).toBeVisible();
  await expect(group.locator(`[title="${dateName}"]`)).toHaveAttribute("aria-current", "true");
});

test("missing parents remain browsable and corrupt rolls preserve the loaded view", async ({ page }) => {
  const group = await openGroup(page);
  await expect(page.locator('[title="rolled-orphan.log"]')).toBeDisabled();
  await page.getByLabel("Rolled files for rolled-orphan.log", { exact: true }).click();
  await page.locator(`[title="${orphan}"]`).click();
  await expect(page.locator(".log-line__text")).toHaveText(["orphan content"]);
  await writeFile(resolve(logs, gzipName), Buffer.from("corrupt"));
  try {
    await group.locator(`[title="${gzipName}"]`).click();
    await expect(page.getByRole("alert")).toContainText("invalid, corrupt, or truncated");
    await expect(page.locator(".log-line__text")).toHaveText(["orphan content"]);
    await expect(page.locator(`[title="${orphan}"]`)).toHaveAttribute("aria-current", "true");
  } finally {
    await writeFile(resolve(logs, gzipName), gzipSync(content));
  }
});

test("compressed uploads work and nested groups fit narrow screens", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openGroup(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  for (const [name, buffer, expected] of [
    ["uploaded-roll.log.gz", gzipSync("gzip upload"), "gzip upload"],
    ["uploaded-roll.tar.gz", archive, "tar archive content"],
  ]) {
    await page.getByRole("button", { name: "Upload file", exact: true }).click();
    await page.getByLabel("Choose a UTF-8 text log").setInputFiles({ name, mimeType: "application/gzip", buffer });
    await page.getByRole("button", { name: "Load log", exact: true }).click();
    await expect(page.locator(".viewer__header h2")).toHaveText(name);
    await expect(page.locator(".log-line__text")).toHaveText([expected]);
  }
});
