<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";

defineProps({
  loading: {
    type: Boolean,
    required: true,
  },
  error: { type: String, default: "" },
});

const emit = defineEmits(["load", "close"]);
const dialog = ref(null);
const selectedFile = ref(null);

onMounted(() => dialog.value.showModal());
onBeforeUnmount(() => dialog.value.close());

function onFileSelected(event) {
  selectedFile.value = event.target.files?.[0] ?? null;
}

function submitSelection() {
  if (selectedFile.value) {
    emit("load", selectedFile.value);
  }
}
</script>

<template>
  <dialog
    ref="dialog"
    class="upload-dialog"
    aria-labelledby="upload-title"
    @cancel="loading && $event.preventDefault()"
    @close="emit('close')"
  >
    <div class="configuration-dialog__heading">
      <h2 id="upload-title">Upload file</h2>
      <button type="button" :disabled="loading" @click="dialog.close()">Close</button>
    </div>
    <form class="file-controls" @submit.prevent="submitSelection">
      <label for="log-file">Choose a UTF-8 text log</label>
      <div class="file-controls__actions">
        <input
          id="log-file"
          type="file"
          accept=".log,.txt,.gz,.tgz,text/plain,application/gzip"
          :disabled="loading"
          autofocus
          @change="onFileSelected"
        >
        <button type="submit" :disabled="!selectedFile || loading">
          {{ loading ? "Loading..." : "Load log" }}
        </button>
      </div>
      <p class="filter-help">Plain text, .gz, or .tar.gz with one log file; compressed input is limited to 256 MiB after decompression.</p>
      <p v-if="error" class="message message--error" role="alert">{{ error }}</p>
    </form>
  </dialog>
</template>
