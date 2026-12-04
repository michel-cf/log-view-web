import assert from "node:assert/strict";
import test from "node:test";
import { appliesTo, copyTree } from "../src/savedFilters.js";

test("scope matches exact identity, configured family and upload namespace", () => {
  const context = {
    file: { kind: "server", key: "logs\\app.log.1" },
    family: { kind: "server", key: "logs\\app.log" },
  };
  assert.equal(appliesTo({ scope: "all" }, null), true);
  assert.equal(appliesTo({ scope: "file", target: context.file }, context), true);
  assert.equal(appliesTo({ scope: "file", target: context.family }, context), false);
  assert.equal(appliesTo({ scope: "family", target: context.family }, context), true);
  assert.equal(appliesTo({ scope: "file", target: { ...context.file, kind: "upload" } }, context), false);
  assert.equal(appliesTo({ scope: "family", target: context.family }, null), false);
});

test("editing a selected copy cannot mutate the saved tree", () => {
  const original = { operator: "OR", children: [{ id: "one", value: "before", children: [] }] };
  const draft = copyTree(original);
  draft.children[0].value = "after";
  assert.equal(original.children[0].value, "before");
});
