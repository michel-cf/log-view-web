<script setup>
import { apiFetch as fetch } from "../auth.js";
import { onMounted, ref, watch } from "vue";

const props = defineProps({
  logView: { type: Object, required: true },
  loading: { type: Boolean, required: true },
  revision: { type: Number, default: 0 },
});
const emit = defineEmits(["apply"]);
const formats = ref([]);
const draft = ref(props.logView.parser_format);
const lineBufferSize = ref(props.logView.line_buffer_size);
const fetching = ref(false);
const errorMessage = ref("");

watch(
  [
    () => props.logView.filename,
    () => props.logView.parser_format,
    () => props.logView.line_buffer_size,
  ],
  () => {
    draft.value = props.logView.parser_format;
    lineBufferSize.value = props.logView.line_buffer_size;
  },
);
watch(() => props.revision, fetchFormats);

async function fetchFormats() {
  fetching.value = true;
  errorMessage.value = "";
  try {
    const response = await fetch("/api/parser-formats");
    if (!response.ok) throw new Error("Parser formats could not be loaded.");
    const payload = await response.json();
    formats.value = payload.formats;
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Parser formats could not be loaded.";
  } finally {
    fetching.value = false;
  }
}

onMounted(fetchFormats);
</script>

<template>
  <form
    class="parser-settings"
    @submit.prevent="emit('apply', {
      parserFormat: draft,
      lineBufferSize: lineBufferSize,
    })"
  >
    <label for="parser-format">Parsing format for this file</label>
    <div class="file-controls__actions">
      <select
        id="parser-format"
        v-model="draft"
        :disabled="loading || fetching || !formats.length"
      >
        <option v-for="format in formats" :key="format.id" :value="format.id">
          {{ format.name }}
        </option>
      </select>
    </div>
    <label for="line-buffer-size">Buffered lines for this file</label>
    <input
      id="line-buffer-size"
      v-model.number="lineBufferSize"
      type="number"
      min="1"
      max="1000000"
      step="1"
      required
      :disabled="loading"
    />
    <button
      type="submit"
      :disabled="loading || fetching || !formats.length
        || (draft === logView.parser_format && lineBufferSize === logView.line_buffer_size)"
    >
      Save and apply settings
    </button>
    <p class="filter-help">
      Saved in SQLite for this local instance. Configured rolled files share their parent log's
      format and buffer size; uploads are saved per filename. Applying reloads the file and clears
      filters.
    </p>
    <p v-if="fetching" role="status">Loading parser formats...</p>
    <div v-if="errorMessage">
      <p class="message message--error" role="alert">{{ errorMessage }}</p>
      <button type="button" :disabled="loading || fetching" @click="fetchFormats">Retry formats</button>
    </div>
  </form>
</template>
