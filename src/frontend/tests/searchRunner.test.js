import assert from "node:assert/strict";
import { test } from "node:test";

import { createSearchRunner, SearchCancelledError } from "../src/searchRunner.js";

function setup(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const workers = [];
  const runner = createSearchRunner(() => {
    const worker = {
      terminated: false,
      sent: null,
      postMessage(data) { this.sent = data; },
      terminate() { this.terminated = true; },
      receive(data) { this.onmessage({ data }); },
    };
    workers.push(worker);
    return worker;
  });
  return { runner, workers };
}

test("execution timer starts after initialization and permits the full 1,000 ms", async (t) => {
  const { runner, workers } = setup(t);
  const result = runner.run([], { operator: "AND", children: [] });
  const worker = workers[0];
  t.mock.timers.tick(5000);
  assert.equal(worker.sent, null);
  worker.receive({ ready: true });
  t.mock.timers.tick(999);
  assert.equal(worker.terminated, false);
  worker.receive({ indices: [] });
  assert.deepEqual(await result, []);
  assert.equal(worker.terminated, true);
  t.mock.timers.tick(10000);
});

test("exact execution deadline terminates the worker and rejects instead of returning partial results", async (t) => {
  const { runner, workers } = setup(t);
  const result = runner.run([], {});
  const rejected = assert.rejects(result, /1,000 ms limit/);
  workers[0].receive({ ready: true });
  t.mock.timers.tick(999);
  assert.equal(workers[0].terminated, false);
  t.mock.timers.tick(1);
  assert.equal(workers[0].terminated, true);
  workers[0].receive({ indices: [123] });
  await rejected;
});

test("Clear and a new Apply cancel pending work, and stale responses cannot settle a new search", async (t) => {
  const { runner, workers } = setup(t);
  const first = runner.run([], {});
  const firstCancelled = assert.rejects(first, SearchCancelledError);
  workers[0].receive({ ready: true });
  const second = runner.run([], {});
  const secondCancelled = assert.rejects(second, SearchCancelledError);
  workers[0].receive({ indices: [999] });
  workers[1].receive({ ready: true });
  assert.equal(workers[1].terminated, false);
  runner.cancel();
  await Promise.all([firstCancelled, secondCancelled]);
  assert.equal(workers[0].terminated, true);
  assert.equal(workers[1].terminated, true);
  const third = runner.run([], {});
  workers[2].receive({ ready: true });
  workers[2].receive({ indices: [0] });
  assert.deepEqual(await third, [0]);
});

test("worker startup, runtime, compilation, message, and cloning failures are explicit", async (t) => {
  const { runner, workers } = setup(t);
  let result = runner.run([], {});
  let rejected = assert.rejects(result, /could not start/);
  t.mock.timers.tick(10000);
  await rejected;

  result = runner.run([], {});
  rejected = assert.rejects(result, /worker failed/);
  let prevented = false;
  workers[1].onerror({ preventDefault() { prevented = true; } });
  await rejected;
  assert.equal(prevented, true);

  result = runner.run([], {});
  rejected = assert.rejects(result, /Invalid regex/);
  workers[2].receive({ ready: true });
  workers[2].receive({ error: "Invalid regex" });
  await rejected;

  result = runner.run([], {});
  rejected = assert.rejects(result, /could not be read/);
  workers[3].onmessageerror();
  await rejected;

  result = runner.run([], {});
  rejected = assert.rejects(result, /could not start: clone failed/);
  workers[4].postMessage = () => { throw new Error("clone failed"); };
  workers[4].receive({ ready: true });
  await rejected;
  assert.equal(workers.every((worker) => worker.terminated), true);

  const unavailable = createSearchRunner(() => { throw new Error("Worker unavailable"); });
  await assert.rejects(unavailable.run([], {}), /Worker unavailable/);
});
