export const FILE_HISTORY_KEY = "log-view-web:file-history:v1";
export const FILE_HISTORY_LIMIT = 50;

function isEntry(entry) {
  if (!entry || typeof entry.location !== "string" || !entry.location
    || typeof entry.filename !== "string" || !entry.filename) return false;
  const reference = entry.reference;
  if (!reference || reference.filename !== entry.filename) return false;
  if (reference.kind === "location") {
    return typeof reference.locationId === "string" && Boolean(reference.locationId);
  }
  return reference.kind === "upload"
    && Number.isSafeInteger(reference.size) && reference.size >= 0
    && Number.isSafeInteger(reference.lastModified) && reference.lastModified >= 0;
}

function sameFile(left, right) {
  const a = left.reference;
  const b = right.reference;
  return a.kind === b.kind && a.filename === b.filename
    && (a.kind === "location"
      ? a.locationId === b.locationId
      : a.size === b.size && a.lastModified === b.lastModified);
}

export function readFileHistory(storage = window.localStorage) {
  const stored = storage.getItem(FILE_HISTORY_KEY);
  const history = stored === null ? [] : JSON.parse(stored);
  if (!Array.isArray(history) || !history.every(isEntry)) {
    throw new Error("The stored file history is invalid.");
  }
  return history.slice(0, FILE_HISTORY_LIMIT);
}

export function recordFileHistory(entry, storage = window.localStorage) {
  if (!isEntry(entry)) throw new Error("The file history entry is invalid.");
  const history = readFileHistory(storage);
  const updated = [entry, ...history.filter((item) => !sameFile(item, entry))]
    .slice(0, FILE_HISTORY_LIMIT);
  storage.setItem(FILE_HISTORY_KEY, JSON.stringify(updated));
}
