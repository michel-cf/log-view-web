<script setup>
const emit = defineEmits(["select", "close", "open", "close-others", "close-all"]);

function selectWithKeyboard(event, destination) {
  const tabs = [...event.currentTarget.closest('[role="tablist"]').querySelectorAll('[role="tab"]')];
  const current = tabs.indexOf(event.currentTarget);
  let index;
  if (destination === "first") index = 0;
  else if (destination === "last") index = tabs.length - 1;
  else index = (current + destination + tabs.length) % tabs.length;
  tabs[index]?.focus();
  if (tabs[index]) emit("select", tabs[index].dataset.tabId);
}

defineProps({
  tabs: { type: Array, required: true },
  activeId: { type: String, default: null },
  disabled: { type: Boolean, required: true },
});

</script>

<template>
  <nav class="log-tabs" aria-label="Open log files">
    <div class="log-tabs__list" role="tablist" aria-label="Open log files">
      <div
        v-for="tab in tabs"
        :key="tab.id"
        class="log-tabs__item"
        :class="{ 'log-tabs__item--active': tab.id === activeId }"
      >
        <button
          type="button"
          role="tab"
          class="log-tabs__select"
          :aria-selected="tab.id === activeId"
          :tabindex="tab.id === activeId ? 0 : -1"
          :data-tab-id="tab.id"
          :title="`Open log tab: ${tab.label}`"
          :disabled="disabled"
          @click="$emit('select', tab.id)"
          @keydown.left.prevent="selectWithKeyboard($event, -1)"
          @keydown.right.prevent="selectWithKeyboard($event, 1)"
          @keydown.home.prevent="selectWithKeyboard($event, 'first')"
          @keydown.end.prevent="selectWithKeyboard($event, 'last')"
        >
          {{ tab.label }}
        </button>
        <button
          type="button"
          class="log-tabs__close"
          aria-label="Close tab"
          :title="`Close ${tab.label}`"
          :disabled="disabled"
          @click="$emit('close', tab.id)"
        >
          &times;
        </button>
      </div>
    </div>
    <div class="log-tabs__actions">
      <button
        type="button"
        class="button--secondary"
        :disabled="disabled || tabs.length === 0"
        title="Open a new tab"
        @click="$emit('open')"
      >
        New tab
      </button>
      <button
        type="button"
        class="button--secondary"
        :disabled="disabled || tabs.length <= 1"
        @click="$emit('close-others')"
      >
        Close others
      </button>
      <button
        type="button"
        class="button--secondary"
        :disabled="disabled || tabs.length === 0"
        @click="$emit('close-all')"
      >
        Close all
      </button>
    </div>
  </nav>
</template>
