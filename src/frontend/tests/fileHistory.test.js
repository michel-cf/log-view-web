import assert from "node:assert/strict";
import test from "node:test";
import { FILE_HISTORY_KEY, FILE_HISTORY_LIMIT, readFileHistory, recordFileHistory } from "../src/fileHistory.js";

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
}

function entry(filename, locationId = "app", location = "Application logs") {
  return { location, filename, reference: { kind: "location", locationId, filename } };
}

function read(storage) {
  return JSON.parse(storage.getItem(FILE_HISTORY_KEY));
}

test("reads existing history in order, bounded to 50, without changing storage", () => {
  const storage = memoryStorage();
  assert.deepEqual(readFileHistory(storage), []);
  const entries = Array.from({ length: 53 }, (_, i) => entry(`${i}.log`));
  storage.setItem(FILE_HISTORY_KEY, JSON.stringify(entries));
  assert.deepEqual(readFileHistory(storage), entries.slice(0, 50));
  assert.deepEqual(read(storage), entries);
});

test("persists display labels and complete source references newest first", () => {
  const storage = memoryStorage();
  const first = entry("app.log");
  const second = entry("app.log.2.tar.gz", "remote", "Remote logs");
  recordFileHistory(first, storage);
  recordFileHistory(second, storage);
  assert.deepEqual(read(storage), [second, first]);
});

test("reopening moves the file to the top and refreshes its display label", () => {
  const storage = memoryStorage();
  recordFileHistory(entry("app.log"), storage);
  recordFileHistory(entry("other.log"), storage);
  const reopened = entry("app.log", "app", "Renamed location");
  recordFileHistory(reopened, storage);
  assert.deepEqual(read(storage), [reopened, entry("other.log")]);
});

test("retains exactly the newest 50 entries and removes the oldest on overflow", () => {
  const storage = memoryStorage();
  for (let i = 0; i < 53; i += 1) recordFileHistory(entry(`${i}.log`), storage);
  const history = read(storage);
  assert.equal(FILE_HISTORY_LIMIT, 50);
  assert.equal(history.length, 50);
  assert.deepEqual(history.map((item) => item.filename),
    Array.from({ length: 50 }, (_, i) => `${52 - i}.log`));
  recordFileHistory(entry("3.log"), storage);
  assert.equal(read(storage).length, 50);
  assert.equal(read(storage)[0].filename, "3.log");
  assert.equal(read(storage).at(-1).filename, "4.log");
});

test("distinguishes locations and upload metadata, without retaining upload contents", () => {
  const storage = memoryStorage();
  const upload = {
    location: "Uploaded files", filename: "app.log",
    reference: { kind: "upload", filename: "app.log", size: 12, lastModified: 100 },
  };
  const changedUpload = { ...upload, reference: { ...upload.reference, lastModified: 200 } };
  recordFileHistory(entry("app.log"), storage);
  recordFileHistory(entry("app.log", "other"), storage);
  recordFileHistory(upload, storage);
  recordFileHistory(changedUpload, storage);
  recordFileHistory(upload, storage);
  assert.deepEqual(read(storage), [
    upload, changedUpload, entry("app.log", "other"), entry("app.log"),
  ]);
});

test("reports corrupt history without overwriting it", () => {
  const storage = memoryStorage();
  for (const invalid of ["{", "null", "{}", "[{}]", JSON.stringify([
    { ...entry("app.log"), reference: { kind: "location", filename: "app.log" } },
  ])]) {
    storage.setItem(FILE_HISTORY_KEY, invalid);
    assert.throws(() => readFileHistory(storage));
    assert.throws(() => recordFileHistory(entry("new.log"), storage));
    assert.equal(storage.getItem(FILE_HISTORY_KEY), invalid);
  }
});

test("rejects invalid new entries and propagates storage failures", () => {
  const storage = memoryStorage();
  assert.throws(() => recordFileHistory({}, storage), /entry is invalid/);
  assert.equal(storage.getItem(FILE_HISTORY_KEY), null);
  assert.throws(() => readFileHistory({
    getItem() { throw new Error("Access denied"); },
  }), /Access denied/);
  assert.throws(() => recordFileHistory(entry("app.log"), {
    getItem() { throw new Error("Access denied"); },
  }), /Access denied/);
  assert.throws(() => recordFileHistory(entry("app.log"), {
    getItem: () => null,
    setItem() { throw new Error("Quota exceeded"); },
  }), /Quota exceeded/);
});
