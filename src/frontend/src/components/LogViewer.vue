<script setup>
import { ref, watch } from "vue";

const output = ref(null);
const autoScroll = ref(true);
const levelClasses = {
  TRACE: "log-level--trace",
  DEBUG: "log-level--debug",
  INFO: "log-level--info",
  WARN: "log-level--warn",
  WARNING: "log-level--warn",
  ERROR: "log-level--error",
  FATAL: "log-level--error",
};

function levelClass(level) {
  return levelClasses[level] ?? "";
}

function additionalFields(line) {
  const reserved = new Set(["date_time", "level", "message", "thread", "class_name", "database", "transaction_id"]);
  return (props.logView?.parser_fields ?? [])
    .filter((name) => !reserved.has(name) && line.parsed[name] != null)
    .map((name) => [name, line.parsed[name]]);
}

const props = defineProps({
  logView: {
    type: Object,
    default: null,
  },
  loading: {
    type: Boolean,
    required: true,
  },
  visibleLines: {
    type: Array,
    required: true,
  },
  liveStatus: { type: String, default: "" },
  liveError: { type: String, default: "" },
  fullscreen: { type: Boolean, default: false },
});
defineEmits(["configure", "toggle-fullscreen"]);

watch([() => props.visibleLines, autoScroll], () => {
  if (props.logView?.live && autoScroll.value && output.value) {
    output.value.scrollTop = output.value.scrollHeight;
  }
}, { flush: "post" });
</script>

<template>
  <section class="viewer" aria-live="polite">
    <div class="viewer__header">
      <div class="viewer__summary">
        <h2>{{ logView?.filename || "No log loaded" }}</h2>
        <p v-if="logView">
          {{ logView.total_lines.toLocaleString() }}
          {{ logView.total_lines === 1 ? "line" : "lines" }}
        </p>
        <p v-if="logView">
          Showing {{ visibleLines.length.toLocaleString() }} of {{ logView.lines.length.toLocaleString() }} buffered lines
        </p>
        <p v-if="logView && loading" role="status">
          Reading selected file... Keeping the current view until loading succeeds.
        </p>
        <p v-if="!logView">
          {{ loading ? "Reading selected file..." : "Select a file to begin." }}
        </p>
        <p v-if="logView?.live" aria-label="Live tail status">{{ liveStatus }}</p>
      </div>
      <div class="viewer__actions">
        <button
          v-if="logView"
          type="button"
          class="viewer__icon-action"
          :title="fullscreen ? 'Exit full screen' : 'View full screen'"
          :aria-label="fullscreen ? 'Exit full screen' : 'View full screen'"
          :aria-pressed="fullscreen"
          @click="$emit('toggle-fullscreen')"
        >
          <svg v-if="fullscreen" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" />
          </svg>
          <svg v-else viewBox="0 0 24 24" aria-hidden="true">
            <path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5" />
          </svg>
        </button>
        <button v-if="logView?.live" type="button" :aria-pressed="autoScroll"
          :disabled="loading" @click="autoScroll = !autoScroll">
          Auto-scroll: {{ autoScroll ? "On" : "Off" }}
        </button>
        <button
          v-if="logView"
          type="button"
          class="viewer__icon-action"
          :disabled="loading"
          title="Configure current log file"
          aria-label="Configure current log file"
          @click="$emit('configure')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z" />
            <path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-1.42 1.42-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V20h-2v-.08A1.7 1.7 0 0 0 12.38 18a1.7 1.7 0 0 0-1.88.34l-.06.06-1.42-1.42.06-.06A1.7 1.7 0 0 0 9.42 15a1.7 1.7 0 0 0-1.56-1.03H7.8v-2h.08A1.7 1.7 0 0 0 9.42 11a1.7 1.7 0 0 0-.34-1.88l-.06-.06 1.42-1.42.06.06a1.7 1.7 0 0 0 1.88.34A1.7 1.7 0 0 0 13.41 6.5V6h2v.08A1.7 1.7 0 0 0 16.44 8a1.7 1.7 0 0 0 1.88-.34l.06-.06 1.42 1.42-.06.06A1.7 1.7 0 0 0 19.4 11a1.7 1.7 0 0 0 1.56 1.03H21v2h-.08A1.7 1.7 0 0 0 19.4 15Z" />
          </svg>
        </button>
      </div>
    </div>

    <slot v-if="!logView" name="empty" />

    <p v-if="liveError" class="message message--error" role="alert">{{ liveError }}</p>
    <p v-if="logView?.truncated" class="message message--warning">
      Only the {{ logView.live ? "latest" : "first" }}
      {{ logView.line_buffer_size.toLocaleString() }} lines are buffered. The remaining lines are not searched.
    </p>

    <div v-if="logView" ref="output" class="log-output" tabindex="0">
      <div v-for="line in visibleLines" :key="line.number" class="log-line">
        <span class="log-line__number">{{ line.number }}</span>
        <span v-if="line.parsed" class="log-line__text">
          <span class="log-field--date">{{ line.parsed.date_time }}</span>
          <template v-if="line.parsed.thread">
            <span> [</span><span class="log-field--thread">{{ line.parsed.thread }}</span><span>] </span>
          </template>
          <span class="log-level" :class="levelClass(line.parsed.level)">{{ line.parsed.level }}</span>
          <template v-if="line.parsed.transaction_id != null">
            <span class="log-field--transaction" title="Transaction ID">txId={{ line.parsed.transaction_id }}</span>
          </template>
          <span v-if="line.parsed.class_name != null" class="log-field--class">{{ line.parsed.class_name }}</span>
          <template v-if="line.parsed.database != null">
            <span> (</span><span class="log-field--database">{{ line.parsed.database }}</span><span>)</span>
          </template>
          <template v-for="[name, value] in additionalFields(line)" :key="name">
            <span> </span><span class="log-field--custom">{{ name }}={{ value }}</span>
          </template>
          <span> - </span>
          <span>{{ line.parsed.message }}</span>
        </span>
        <span v-else class="log-line__text">{{ line.text }}</span>
      </div>
      <p v-if="logView.lines.length === 0" class="empty-file">
        This file is empty.
      </p>
      <p v-else-if="visibleLines.length === 0" class="empty-file">
        No matching lines. Change or clear the filters.
      </p>
    </div>
  </section>
</template>
