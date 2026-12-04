import { io } from "socket.io-client";

export function mergeTail(view, update) {
  const retained = update.reset ? [] : view.lines.filter((line) => line.number < update.replace_from);
  return {
    ...view,
    lines: [...retained, ...update.lines].slice(-view.line_buffer_size),
    total_lines: update.total_lines,
    truncated: update.truncated,
  };
}

export function createLiveTail({ onUpdate, onStatus, onError }, connect = io) {
  let socket = null;
  let subscription = 0;

  function stop() {
    subscription += 1;
    const previous = socket;
    socket = null;
    previous?.disconnect();
  }

  function start(source, parserFormat, lineBufferSize) {
    stop();
    const id = subscription;
    const current = connect({ transports: ["websocket"], autoConnect: false });
    socket = current;
    const active = () => socket === current;
    onStatus("Connecting to live log...");
    current.on("connect", () => {
      if (!active()) return;
      onStatus("Synchronizing live log...");
      current.emit("tail_subscribe", {
        ...source,
        parser_format: parserFormat,
        line_buffer_size: lineBufferSize,
        subscription: id,
      });
    });
    current.on("tail_update", (update) => {
      if (!active() || update.subscription !== id) return;
      onStatus("Live");
      onUpdate(update);
    });
    current.on("tail_status", (status) => {
      if (active() && status.subscription === id) onStatus("Live");
    });
    current.on("tail_error", (error) => {
      if (active() && error.subscription === id) onError(error.error);
    });
    current.on("disconnect", () => {
      if (active()) onStatus("Live connection lost. Reconnecting...");
    });
    current.on("connect_error", () => {
      if (active()) onError("Live connection unavailable. Retrying via WebSocket...");
    });
    current.connect();
  }

  return { start, stop };
}
