<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  entries: { type: Array, required: true },
  loading: { type: Boolean, required: true },
});
const emit = defineEmits(["load"]);
const expanded = ref(false);
const visibleEntries = computed(() => expanded.value ? props.entries : props.entries.slice(0, 10));
</script>

<template>
  <section v-if="entries.length" class="file-history" aria-labelledby="file-history-heading">
    <h3 id="file-history-heading">Recent files</h3>
    <ol id="file-history-list" class="file-history__list">
      <li v-for="(entry, index) in visibleEntries" :key="index">
        <button type="button" class="source-file file-history__file" :disabled="loading"
          @click="emit('load', entry)">
          <span class="source-file__name">{{ entry.filename }}</span>
          <span class="file-history__location">{{ entry.location }}</span>
          <span v-if="entry.reference.kind === 'upload'" class="file-history__hint">
            Select the file again to open
          </span>
        </button>
      </li>
    </ol>
    <button v-if="entries.length > 10" type="button" class="button--secondary"
      :aria-expanded="expanded" aria-controls="file-history-list" @click="expanded = !expanded">
      {{ expanded ? "Show fewer" : `Show all ${entries.length} files` }}
    </button>
  </section>
</template>
