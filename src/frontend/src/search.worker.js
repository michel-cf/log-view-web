import { matchingIndices } from "./search.js";

self.onmessage = ({ data }) => {
  try {
    self.postMessage({ indices: matchingIndices(data.lines, data.expression) });
  } catch (error) {
    self.postMessage({ error: error.message });
  }
};

self.postMessage({ ready: true });
