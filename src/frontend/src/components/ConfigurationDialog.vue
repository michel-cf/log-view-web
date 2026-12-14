<script setup>
import { apiFetch as fetch } from "../auth.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

const props = defineProps({
  logView: { type: Object, default: null },
  loading: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "saved"]);
const dialog = ref(null);
const formats = ref([]);
const selected = ref("");
const editingId = ref(null);
const name = ref("");
const pattern = ref("");
const timestampFormat = ref("");
const testText = ref("");
const customText = ref(false);
const busy = ref(false);
const errorMessage = ref("");
const status = ref("");
const previewError = ref("");
const previewLines = ref([]);
const previewPending = ref(false);
const matched = computed(() => previewLines.value.filter((line) => line.parsed).length);
let previewTimer;
let previewController;
let previewVersion = 0;

function definition() {
  return { name: name.value, pattern: pattern.value, timestamp_format: timestampFormat.value };
}

async function api(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Parser configuration request failed.");
  return payload;
}

function resetSample() {
  const lines = (props.logView?.lines ?? []).slice(0, 10);
  testText.value = lines.map((line) => `${line.text}\n`).join("");
  customText.value = false;
}

watch([() => props.logView?.filename, () => props.logView?.parser_format], () => {
  if (!customText.value) resetSample();
});

function populate(parser, id) {
  editingId.value = id;
  name.value = parser.name;
  pattern.value = parser.pattern;
  timestampFormat.value = parser.timestamp_format;
  status.value = "";
  errorMessage.value = "";
}

function newParser() {
  selected.value = "";
  populate({ name: "", pattern: "", timestamp_format: "" }, null);
}

function cloneParser() {
  const source = definition();
  selected.value = "";
  populate({ ...source, name: `${source.name} (copy)` }, null);
}

async function selectParser() {
  if (!selected.value) return;
  busy.value = true;
  errorMessage.value = "";
  try {
    const parser = await api(`/api/parser-formats/${encodeURIComponent(selected.value)}`);
    populate(parser, parser.id);
  } catch (error) {
    errorMessage.value = error.message;
    selected.value = editingId.value ?? "";
  } finally {
    busy.value = false;
  }
}

async function fetchFormats() {
  busy.value = true;
  errorMessage.value = "";
  try {
    formats.value = (await api("/api/parser-formats")).formats;
    selected.value = props.logView?.parser_format ?? formats.value[0]?.id ?? "";
    if (selected.value) await selectParser();
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    busy.value = false;
  }
}

function schedulePreview() {
  clearTimeout(previewTimer);
  previewController?.abort();
  const version = ++previewVersion;
  previewLines.value = [];
  previewError.value = "";
  previewPending.value = true;
  previewTimer = setTimeout(async () => {
    const controller = new AbortController();
    previewController = controller;
    try {
      const payload = await api("/api/parser-formats/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          parser: { ...definition(), name: name.value.trim() || "Preview" },
          text: testText.value,
        }),
        signal: controller.signal,
      });
      if (version === previewVersion) previewLines.value = payload.lines;
    } catch (error) {
      if (version === previewVersion && error.name !== "AbortError") previewError.value = error.message;
    } finally {
      if (version === previewVersion) previewPending.value = false;
    }
  }, 250);
}

watch([name, pattern, timestampFormat, testText], schedulePreview);

async function saveParser() {
  busy.value = true;
  errorMessage.value = "";
  status.value = "";
  try {
    const parser = await api(
      editingId.value ? `/api/parser-formats/${encodeURIComponent(editingId.value)}` : "/api/parser-formats",
      {
        method: editingId.value ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(definition()),
      },
    );
    const index = formats.value.findIndex((item) => item.id === parser.id);
    if (index === -1) formats.value.push(parser);
    else formats.value[index] = parser;
    selected.value = parser.id;
    populate(parser, parser.id);
    status.value = "Parser saved globally. Open the current log file configuration to use it.";
    emit("saved", parser.id);
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    busy.value = false;
  }
}

onMounted(() => {
  dialog.value.showModal();
  resetSample();
  fetchFormats();
});

onBeforeUnmount(() => {
  clearTimeout(previewTimer);
  previewVersion += 1;
  previewController?.abort();
});
</script>

<template>
  <dialog ref="dialog" class="configuration-dialog" aria-labelledby="configuration-title" @close="emit('close')">
    <div class="configuration-dialog__heading">
      <h2 id="configuration-title">Configuration</h2>
      <button type="button" autofocus @click="dialog.close()">Close configuration</button>
    </div>
    <h3>Parser formats</h3>
    <p class="filter-help">
      Global definitions shared by all files. Editing a format affects every file using it;
      clone it to keep the original unchanged. Saves reload the current file if it uses this format.
    </p>
    <div class="configuration-dialog__toolbar">
      <label for="global-parser">Saved parser</label>
      <select id="global-parser" v-model="selected" :disabled="busy" @change="selectParser">
        <option value="" disabled>Unsaved parser</option>
        <option v-for="format in formats" :key="format.id" :value="format.id">{{ format.name }}</option>
      </select>
      <button type="button" :disabled="busy" @click="newParser">New parser</button>
      <button type="button" :disabled="busy || !editingId" @click="cloneParser">Clone parser</button>
    </div>
    <p v-if="errorMessage" class="message message--error" role="alert">{{ errorMessage }}</p>
    <button v-if="!formats.length && errorMessage" type="button" :disabled="busy" @click="fetchFormats">
      Retry configuration
    </button>
    <div class="configuration-dialog__body">
      <form class="parser-editor" @submit.prevent="saveParser">
        <fieldset :disabled="busy || loading">
          <label for="parser-name">Parser name</label>
          <input id="parser-name" v-model="name" required maxlength="100" />
          <label for="parser-pattern">Line regular expression</label>
          <textarea id="parser-pattern" v-model="pattern" required maxlength="10000" rows="5" spellcheck="false" />
          <p class="filter-help">
            Matches the entire line. Use Python-style named groups: <code>(?P&lt;message&gt;.*)</code>
            is required. <code>date_time</code>, <code>level</code>, and <code>message</code> are
            standard fields. Give any other named group the field name you want to display and filter.
            Use regex literals, alternatives, optional groups and inline flags such as <code>(?i)</code>
            for other layouts. Lines that do not match remain plain text.
          </p>
          <label for="timestamp-format">Timestamp format</label>
          <input id="timestamp-format" v-model="timestampFormat" maxlength="200" spellcheck="false"
            placeholder="%Y/%m/%d %H:%M:%S,%f CEST" />
          <p class="filter-help">
            Use strptime directives: %Y year, %m month, %d day, %H hour, %M minute, %S second,
            %f fraction, %z numeric offset. The built-in format is
            <code>%Y-%m-%dT%H:%M:%S,%f</code>. For <code>2026/05/27 13:12:04,014 CEST</code>, use
            <code>%Y/%m/%d %H:%M:%S,%f CEST</code> and capture the full timestamp in
            <code>date_time</code>. For variable zone names, match them outside that capture.
            Dates normalize to milliseconds for filtering; wall-clock time is preserved, not converted.
            Invalid dates do not match.
          </p>
          <button type="submit" :disabled="!name.trim() || !pattern">Save parser</button>
        </fieldset>
        <p v-if="status" role="status">{{ status }}</p>
      </form>
      <section class="parser-preview" aria-labelledby="preview-title">
        <h3 id="preview-title">Live parser test</h3>
        <div class="configuration-dialog__toolbar">
          <label for="parser-test-text">Test text</label>
          <button type="button" :disabled="!logView" @click="resetSample">Use first 10 file lines</button>
        </div>
        <p class="filter-help">
          Starts with the first 10 physical lines of the loaded file, regardless of filters.
          Edit or replace this text freely (up to 100 lines / 100,000 characters).
          Testing never saves settings or changes the log. Test text is not stored.
        </p>
        <textarea id="parser-test-text" v-model="testText" rows="8" maxlength="100000"
          spellcheck="false" @input="customText = true" />
        <p v-if="previewPending" role="status">Testing parser...</p>
        <p v-else-if="previewError" class="message message--error" role="alert">{{ previewError }}</p>
        <p v-else role="status">{{ matched }} of {{ previewLines.length }} test lines matched</p>
        <div class="parser-preview__results">
          <div v-for="line in previewLines" :key="line.number" class="parser-preview__line">
            <strong>
              Line {{ line.number }}:
              {{
                line.parsed && line.suggested_timestamp_format
                  ? "Matched, invalid timestamp format"
                  : line.parsed
                    ? "Matched"
                    : line.diagnostic
                      ? "Regex matched, timestamp invalid"
                      : "No match"
              }}
            </strong>
            <pre v-if="line.parsed">{{ JSON.stringify(line.parsed, null, 2) }}</pre>
            <p v-else-if="line.diagnostic" class="parser-preview__diagnostic">{{ line.diagnostic }}</p>
            <pre v-else>{{ line.text }}</pre>
            <p v-if="line.suggested_timestamp_format" class="parser-preview__suggestion">
              Suggested Timestamp format: <code>{{ line.suggested_timestamp_format }}</code>
              <button
                type="button"
                :disabled="busy || loading"
                @click="timestampFormat = line.suggested_timestamp_format"
              >
                Use suggested format
              </button>
            </p>
          </div>
        </div>
      </section>
    </div>
  </dialog>
</template>
