<script setup>
import { onMounted, ref } from "vue";

import ParserSettings from "@/components/ParserSettings.vue";

defineProps({
  logView: { type: Object, required: true },
  loading: { type: Boolean, required: true },
  revision: { type: Number, default: 0 },
});
const emit = defineEmits(["apply", "close"]);
const dialog = ref(null);

onMounted(() => dialog.value.showModal());
</script>

<template>
  <dialog
    ref="dialog"
    class="file-configuration-dialog"
    aria-labelledby="file-configuration-title"
    @close="emit('close')"
  >
    <div class="configuration-dialog__heading">
      <div>
        <h2 id="file-configuration-title">Log file configuration</h2>
        <p>{{ logView.filename }}</p>
      </div>
      <button type="button" autofocus @click="dialog.close()">Close</button>
    </div>
    <ParserSettings
      :log-view="logView"
      :loading="loading"
      :revision="revision"
      @apply="emit('apply', $event)"
    />
  </dialog>
</template>
