import assert from "node:assert/strict";
import { test } from "node:test";

import {
  addChildFilter,
  addRootFilter,
  cloneFilter,
  findFilter,
  moveFilter,
  removeFilter,
  updateFilter,
} from "../src/filterTree.js";
import { matchingIndices, newGroup, validationError } from "../src/search.js";

const line = (message, level = "INFO") => ({
  text: message,
  parsed: {
    date_time: "2026-12-01T04:55:01,238",
    thread: "worker-1",
    level,
    class_name: "example.Service",
    message,
  },
});

function configured(expression, id, changes) {
  return updateFilter(expression, id, { ...findFilter(expression, id), ...changes });
}

test("tree nodes evaluate siblings as OR and children as AND", () => {
  let expression = newGroup();
  let result = addRootFilter(expression);
  expression = result.expression;
  const parentId = result.selectedId;
  expression = configured(expression, parentId, { field: "message", operator: "contains", value: "timeout" });

  result = addChildFilter(expression, parentId);
  expression = configured(result.expression, result.selectedId, { field: "level", operator: "equals", value: "ERROR" });
  result = cloneFilter(expression, result.selectedId);
  expression = configured(result.expression, result.selectedId, { field: "level", operator: "equals", value: "WARN" });

  assert.deepEqual(matchingIndices([
    line("timeout", "ERROR"),
    line("timeout", "WARN"),
    line("timeout", "INFO"),
    line("success", "ERROR"),
  ], expression), [0, 1]);
});

test("disabled branches are ignored by validation and matching", () => {
  let result = addRootFilter(newGroup());
  let expression = configured(result.expression, result.selectedId, {
    field: "message", operator: "regex", value: "[", enabled: false,
  });
  assert.equal(validationError(expression), "");
  assert.deepEqual(matchingIndices([line("anything")], expression), [0]);

  expression = configured(expression, result.selectedId, { enabled: true });
  assert.match(validationError(expression), /Invalid regular expression/);
});

test("clone, reorder, indent, outdent, and remove preserve selectable nodes", () => {
  let first = addRootFilter(newGroup());
  let second = cloneFilter(first.expression, first.selectedId);
  assert.notEqual(second.selectedId, first.selectedId);
  assert.equal(second.expression.children.length, 2);

  let expression = moveFilter(second.expression, second.selectedId, "up");
  assert.equal(expression.children[0].id, second.selectedId);
  expression = moveFilter(expression, first.selectedId, "indent");
  assert.equal(expression.children.length, 1);
  assert.equal(expression.children[0].children[0].id, first.selectedId);
  expression = moveFilter(expression, first.selectedId, "outdent");
  assert.equal(expression.children.length, 2);

  const removed = removeFilter(expression, first.selectedId);
  assert.equal(removed.expression.children.length, 1);
  assert.equal(findFilter(removed.expression, first.selectedId), null);
  assert.equal(removed.selectedId, second.selectedId);
});
