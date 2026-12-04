<script setup>
defineProps({
  file: { type: Object, required: true },
  disabled: { type: Boolean, required: true },
  selected: { type: Boolean, required: true },
});
const emit = defineEmits(["load"]);

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}
</script>

<template>
  <button
    type="button"
    class="source-file"
    :disabled="disabled || file.size === null"
    :aria-current="selected ? 'true' : undefined"
    :title="file.name"
    @click="emit('load')"
  >
    <svg class="source-file__icon" viewBox="0 0 16 20" aria-hidden="true">
      <path d="M2 1h8l4 4v14H2z M10 1v5h4" />
    </svg>
    <span class="source-file__name">{{ file.name }}</span>
    <span class="source-file__size">{{ file.size === null ? "Not present" : formatSize(file.size) }}</span>
  </button>
</template>
