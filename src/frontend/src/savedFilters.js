import { apiFetch as fetch } from "./auth.js";

export async function filterApi(path = "", options) {
  const response = await fetch(`/api/saved-filters${path}`, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Saved filter request failed.");
  return payload;
}

export function appliesTo(filter, context) {
  if (filter.scope === "all") return true;
  const target = context?.[filter.scope];
  return Boolean(target && target.kind === filter.target?.kind && target.key === filter.target?.key);
}

export function copyTree(tree) {
  return JSON.parse(JSON.stringify(tree));
}

export const scopeLabels = {
  file: "Only this file",
  family: "Main file and all rolled versions",
  all: "All log files",
};
