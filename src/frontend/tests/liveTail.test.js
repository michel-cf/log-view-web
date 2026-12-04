import assert from "node:assert/strict";
import { test } from "node:test";

import { createLiveTail, mergeTail } from "../src/liveTail.js";

const line = (number, text = `${number}`) => ({ number, text, parsed: null });

test("tail merges partial replacements, resets and bounds the latest buffer", () => {
  const view = { lines: [line(1), line(2, "partial")], live: true, line_buffer_size: 3 };
  const updated = mergeTail(view, {
    lines: [line(2, "completed"), line(3)], replace_from: 2, total_lines: 3, truncated: false,
  });
  assert.deepEqual(updated.lines, [line(1), line(2, "completed"), line(3)]);
  assert.equal(updated.live, true);
  assert.deepEqual(mergeTail(updated, {
    reset: true, lines: [line(1, "new")], total_lines: 1, truncated: false,
  }).lines, [line(1, "new")]);
  const large = mergeTail(updated, {
    replace_from: 4, lines: Array.from({ length: 5 }, (_, i) => line(i + 4)), total_lines: 8,
    truncated: true,
  });
  assert.equal(large.lines.length, 3);
  assert.equal(large.lines[0].number, 6);
});

test("WebSocket connection resubscribes and ignores stopped or stale subscriptions", () => {
  const sockets = [];
  const updates = [];
  const statuses = [];
  const errors = [];
  function connect(options) {
    assert.deepEqual(options.transports, ["websocket"]);
    const handlers = {};
    const socket = {
      handlers, sent: [],
      on(event, handler) { handlers[event] = handler; },
      emit(event, payload) { this.sent.push({ event, payload }); },
      connect() { handlers.connect(); },
      disconnect() { handlers.disconnect(); },
    };
    sockets.push(socket);
    return socket;
  }
  const tail = createLiveTail({
    onUpdate: (update) => updates.push(update), onStatus: (status) => statuses.push(status),
    onError: (error) => errors.push(error),
  }, connect);
  tail.start({ locationId: "logs", filename: "app.log" }, "default", 250);
  const first = sockets[0];
  assert.equal(first.sent[0].payload.line_buffer_size, 250);
  const subscription = first.sent[0].payload.subscription;
  first.handlers.tail_update({ subscription, reset: true });
  assert.equal(updates.length, 1);
  first.handlers.disconnect();
  assert.match(statuses.at(-1), /Reconnecting/);
  first.handlers.connect_error();
  assert.match(errors.at(-1), /WebSocket/);
  first.handlers.connect();
  assert.equal(first.sent.length, 2);
  tail.start({ locationId: "logs", filename: "other.log" }, "without_database", 500);
  first.handlers.tail_update({ subscription });
  sockets[1].handlers.tail_update({ subscription });
  assert.equal(updates.length, 1);
  tail.stop();
  assert.notEqual(statuses.at(-1), "Live connection lost. Reconnecting...");
});
