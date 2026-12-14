export const baseFields = {
  date_time: {
    label: "Date-time",
    operators: { equals: "Equals", after: "On or after", before: "On or before", between: "Between" },
  },
  level: { label: "Log level", operators: { equals: "Equals" } },
  message: {
    label: "Message",
    operators: { equals: "Equals", contains: "Contains", wildcard: "Wildcard", regex: "Regular expression" },
  },
};
const customOperators = {
  equals: "Equals", contains: "Contains", wildcard: "Wildcard", regex: "Regular expression",
};
const knownLabels = {
  thread: "Thread",
  class_name: "Class",
  database: "Database",
  transaction_id: "Transaction ID",
};

export function fieldDefinitions(parserFields = [], selectedField = "") {
  const definitions = { ...baseFields };
  for (const name of [...parserFields, selectedField]) {
    if (name && !Object.hasOwn(definitions, name)) {
      definitions[name] = { label: knownLabels[name] ?? name, operators: customOperators };
    }
  }
  return definitions;
}

export function operatorsFor(field) {
  return baseFields[field]?.operators ?? customOperators;
}

let nextConditionId = 0;

export function newCondition() {
  nextConditionId += 1;
  return {
    id: `filter-${Date.now().toString(36)}-${nextConditionId.toString(36)}`,
    enabled: true,
    field: "message",
    operator: "contains",
    value: "",
    case_sensitive: true,
    children: [],
  };
}

export function newGroup() {
  return { operator: "OR", children: [] };
}

export function isValidDateTime(value) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}(?::\d{2}(?::\d{2}(?:,\d{3})?)?)?$/.test(value)) return false;
  const [year, month, day, hour, minute = 0, second = 0] = value.match(/\d+/g).map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return year >= 1 && month >= 1 && month <= 12
    && day >= 1 && day <= days[month - 1]
    && hour <= 23 && minute <= 59 && second <= 59;
}

function dateTimeBounds(value) {
  if (value.length === 13) {
    return { start: `${value}:00:00,000`, end: `${value}:59:59,999` };
  }
  if (value.length === 16) {
    return { start: `${value}:00,000`, end: `${value}:59,999` };
  }
  if (value.length === 19) {
    return { start: `${value},000`, end: `${value},999` };
  }
  return { start: value, end: value };
}

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function wildcardPattern(value, caseSensitive) {
  let pattern = "";
  const characters = [...value];
  for (let index = 0; index < characters.length; index += 1) {
    const character = characters[index];
    if (character === "\\") {
      const next = characters[++index];
      if (!["*", "?", "\\"].includes(next)) {
        throw new Error("Wildcard escapes must be \\*, \\?, or \\\\; a trailing backslash is invalid.");
      }
      pattern += escapeRegex(next);
    } else {
      pattern += character === "*" ? "[\\s\\S]*" : character === "?" ? "[\\s\\S]" : escapeRegex(character);
    }
  }
  // Unlike $, this end assertion cannot match before a final line break.
  return new RegExp(`^${pattern}(?![\\s\\S])`, caseSensitive ? "u" : "iu");
}

function compileCondition(condition) {
  const { field, operator, value, end } = condition;
  const operators = operatorsFor(field);
  if (typeof field !== "string" || field === "" || !Object.hasOwn(operators, operator)) {
    throw new Error("Select a supported field and operator.");
  }
  if (typeof value !== "string") throw new Error("Enter a text value.");
  if (condition.case_sensitive !== undefined && typeof condition.case_sensitive !== "boolean") {
    throw new Error("Case-sensitive matching must be enabled or disabled.");
  }
  const caseSensitive = condition.case_sensitive !== false;

  let matches;
  if (field === "date_time") {
    if (!isValidDateTime(value) || (operator === "between" && !isValidDateTime(end))) {
      throw new Error("Enter a valid date-time as YYYY-MM-DDTHH[:MM[:SS[,mmm]]].");
    }
    const valueBounds = dateTimeBounds(value);
    const endBounds = operator === "between" ? dateTimeBounds(end) : null;
    if (operator === "between" && valueBounds.start > endBounds.end) {
      throw new Error("The start date-time must not be later than the end.");
    }
    matches = (text) => isValidDateTime(text) && (
      operator === "equals" ? text >= valueBounds.start && text <= valueBounds.end
        : operator === "after" ? text >= valueBounds.start
          : operator === "before" ? text <= valueBounds.end
            : text >= valueBounds.start && text <= endBounds.end
    );
  } else if (operator === "regex") {
    if (value === "") throw new Error("Enter a non-empty regular expression.");
    let pattern;
    try {
      pattern = new RegExp(value, caseSensitive ? "" : "i");
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      throw new Error(`Invalid regular expression: ${error.message}`);
    }
    matches = (text) => pattern.test(text);
  } else if (operator === "wildcard") {
    const pattern = wildcardPattern(value, caseSensitive);
    matches = (text) => pattern.test(text);
  } else {
    const expected = caseSensitive ? value : value.toLowerCase();
    matches = operator === "equals"
      ? (text) => (caseSensitive ? text : text.toLowerCase()) === expected
      : (text) => (caseSensitive ? text : text.toLowerCase()).includes(expected);
  }

  return (line) => {
    if (field !== "message" && line.parsed === null) return false;
    const text = field === "message" ? (line.parsed?.message ?? line.text) : line.parsed[field];
    return typeof text === "string" && matches(text);
  };
}

function compileNode(node) {
  if (node.enabled === false) return null;
  if (Object.hasOwn(node, "field")) {
    const own = compileCondition(node);
    const children = (node.children ?? []).map(compileNode).filter((child) => child !== null);
    if (children.length === 0) return own;
    return (line) => own(line) && children.some((matches) => matches(line));
  }
  if (!Array.isArray(node.children)) return compileCondition(node);
  if (!["AND", "OR"].includes(node.operator)) throw new Error("Select AND or OR for each group.");
  // Compile every branch before evaluation, including branches that may short-circuit.
  const children = node.children.map(compileNode).filter((child) => child !== null);
  if (children.length === 0) return null;
  return node.operator === "AND"
    ? (line) => children.every((matches) => matches(line))
    : (line) => children.some((matches) => matches(line));
}

export function validationError(expression) {
  try {
    compileNode(expression);
    return "";
  } catch (error) {
    return error.message;
  }
}

export function matchingIndices(lines, expression) {
  const matches = compileNode(expression);
  if (matches === null) return lines.map((_, index) => index);

  const entries = [];
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (line.parsed !== null) {
      entries.push({ line, indices: [index], continuation: [] });
    } else {
      const previous = entries.at(-1);
      if (previous && previous.line.parsed !== null) {
        previous.indices.push(index);
        previous.continuation.push(line.text);
      } else {
        entries.push({ line, indices: [index], continuation: [] });
      }
    }
  }

  const indices = [];
  for (const entry of entries) {
    let searchable = entry.line;
    if (entry.line.parsed !== null && entry.continuation.length > 0) {
      searchable = {
        ...entry.line,
        parsed: {
          ...entry.line.parsed,
          message: [entry.line.parsed.message, ...entry.continuation].join("\n"),
        },
      };
    }
    if (matches(searchable)) indices.push(...entry.indices);
  }
  return indices;
}
