import { fieldDefinitions, newCondition } from "./search.js";

function clone(value) {
  return structuredClone(value);
}

function pathTo(nodes, id, prefix = []) {
  for (let index = 0; index < nodes.length; index += 1) {
    const path = [...prefix, index];
    if (nodes[index].id === id) return path;
    const childPath = pathTo(nodes[index].children ?? [], id, path);
    if (childPath) return childPath;
  }
  return null;
}

function containerAt(expression, path) {
  let children = expression.children;
  for (const index of path.slice(0, -1)) {
    children = children[index].children;
  }
  return children;
}

function freshIds(node) {
  const copy = clone(node);
  copy.id = newCondition().id;
  copy.children = (copy.children ?? []).map(freshIds);
  return copy;
}

export function findFilter(expression, id) {
  const path = pathTo(expression.children, id);
  if (!path) return null;
  const container = containerAt(expression, path);
  return container[path.at(-1)];
}

export function updateFilter(expression, id, replacement) {
  const next = clone(expression);
  const path = pathTo(next.children, id);
  if (!path) return expression;
  const container = containerAt(next, path);
  container[path.at(-1)] = replacement;
  return next;
}

export function addRootFilter(expression) {
  const next = clone(expression);
  const node = newCondition();
  next.children.push(node);
  return { expression: next, selectedId: node.id };
}

export function addChildFilter(expression, id) {
  const next = clone(expression);
  const parent = findFilter(next, id);
  if (!parent) return { expression, selectedId: id };
  const node = newCondition();
  parent.children.push(node);
  return { expression: next, selectedId: node.id };
}

export function cloneFilter(expression, id) {
  const next = clone(expression);
  const path = pathTo(next.children, id);
  if (!path) return { expression, selectedId: id };
  const container = containerAt(next, path);
  const copy = freshIds(container[path.at(-1)]);
  container.splice(path.at(-1) + 1, 0, copy);
  return { expression: next, selectedId: copy.id };
}

export function removeFilter(expression, id) {
  const next = clone(expression);
  const path = pathTo(next.children, id);
  if (!path) return { expression, selectedId: null };
  const container = containerAt(next, path);
  const index = path.at(-1);
  container.splice(index, 1);
  const fallback = container[index] ?? container[index - 1] ?? null;
  if (fallback) return { expression: next, selectedId: fallback.id };
  if (path.length === 1) return { expression: next, selectedId: null };
  const parentPath = path.slice(0, -1);
  return {
    expression: next,
    selectedId: containerAt(next, parentPath)[parentPath.at(-1)].id,
  };
}

export function moveFilter(expression, id, direction) {
  const next = clone(expression);
  const path = pathTo(next.children, id);
  if (!path) return expression;
  const container = containerAt(next, path);
  const index = path.at(-1);

  if (direction === "up" && index > 0) {
    [container[index - 1], container[index]] = [container[index], container[index - 1]];
  } else if (direction === "down" && index < container.length - 1) {
    [container[index], container[index + 1]] = [container[index + 1], container[index]];
  } else if (direction === "indent" && index > 0) {
    const [node] = container.splice(index, 1);
    container[index - 1].children.push(node);
  } else if (direction === "outdent" && path.length > 1) {
    const [node] = container.splice(index, 1);
    const parentPath = path.slice(0, -1);
    const parentContainer = containerAt(next, parentPath);
    parentContainer.splice(parentPath.at(-1) + 1, 0, node);
  }
  return next;
}

export function availableMoves(expression, id) {
  const path = pathTo(expression.children, id);
  if (!path) return { up: false, down: false, indent: false, outdent: false };
  const container = containerAt(expression, path);
  const index = path.at(-1);
  return {
    up: index > 0,
    down: index < container.length - 1,
    indent: index > 0,
    outdent: path.length > 1,
  };
}

export function filterSummary(node, parserFields = []) {
  const fields = fieldDefinitions(parserFields, node.field);
  const field = fields[node.field]?.label ?? "Unknown field";
  const operator = fields[node.field]?.operators[node.operator] ?? "Unknown operator";
  const value = node.operator === "between"
    ? `${node.value || "(empty)"} to ${node.end || "(empty)"}`
    : node.value || "(empty)";
  return `${field} ${operator.toLocaleLowerCase()} ${value}`;
}
