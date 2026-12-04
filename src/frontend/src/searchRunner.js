export class SearchCancelledError extends Error {
  constructor() {
    super("Search cancelled.");
  }
}

export function createSearchRunner(
  createWorker = () => new Worker(new URL("./search.worker.js", import.meta.url), { type: "module" }),
) {
  let cancelPending = null;

  function cancel() {
    cancelPending?.();
  }

  function run(lines, expression) {
    cancel();
    return new Promise((resolve, reject) => {
      const worker = createWorker();
      let settled = false;
      let started = false;
      let timer;
      function finish(error, indices) {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        worker.terminate();
        cancelPending = null;
        if (error) reject(error);
        else resolve(indices);
      }

      cancelPending = () => finish(new SearchCancelledError());
      timer = setTimeout(() => finish(new Error("Search worker could not start. Try again.")), 10000);
      worker.onerror = (event) => {
        event.preventDefault();
        finish(new Error("Search worker failed. Try again."));
      };
      worker.onmessageerror = () => finish(new Error("Search worker response could not be read."));
      worker.onmessage = ({ data }) => {
        if (settled) return;
        if (data.ready && !started) {
          started = true;
          clearTimeout(timer);
          timer = setTimeout(
            () => finish(new Error("Search exceeded the 1,000 ms limit. Simplify the pattern and try again.")),
            1000,
          );
          try {
            worker.postMessage({ lines, expression });
          } catch (error) {
            finish(new Error(`Search could not start: ${error.message}`));
          }
        } else if (data.error) {
          finish(new Error(data.error));
        } else if (Array.isArray(data.indices)) {
          finish(null, data.indices);
        } else {
          finish(new Error("Search worker returned an invalid response."));
        }
      };
    });
  }

  return { run, cancel };
}
