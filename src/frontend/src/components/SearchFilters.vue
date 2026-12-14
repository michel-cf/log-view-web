<script setup>
import { computed, ref, watch } from "vue";

import FilterCondition from "@/components/FilterCondition.vue";
import FilterTreeNode from "@/components/FilterTreeNode.vue";
import {
  addChildFilter,
  addRootFilter,
  availableMoves,
  cloneFilter,
  findFilter,
  moveFilter,
  removeFilter,
  updateFilter,
} from "@/filterTree.js";
import { validationError } from "@/search.js";

const props = defineProps({
  modelValue: { type: Object, required: true },
  disabled: { type: Boolean, required: true },
  searching: { type: Boolean, required: true },
  error: { type: String, default: "" },
  editorOnly: { type: Boolean, default: false },
  parserFields: { type: Array, default: () => [] },
});
const emit = defineEmits(["update:modelValue", "apply", "clear"]);
const invalid = computed(() => Boolean(validationError(props.modelValue)));
const selectedId = ref(null);
const selected = computed(() => selectedId.value ? findFilter(props.modelValue, selectedId.value) : null);
const moves = computed(() => availableMoves(props.modelValue, selectedId.value));

watch(() => props.modelValue, (expression) => {
  if (selectedId.value && !findFilter(expression, selectedId.value)) selectedId.value = null;
});

function commit(result) {
  emit("update:modelValue", result.expression);
  selectedId.value = result.selectedId;
}

function addRoot() {
  commit(addRootFilter(props.modelValue));
}

function toggle(id) {
  const node = findFilter(props.modelValue, id);
  if (node) emit("update:modelValue", updateFilter(props.modelValue, id, { ...node, enabled: node.enabled === false }));
}

function move(direction) {
  emit("update:modelValue", moveFilter(props.modelValue, selectedId.value, direction));
}
</script>

<template>
  <form class="search-controls" @submit.prevent="!editorOnly && !disabled && !invalid && emit('apply')">
    <div class="search-controls__heading">
      <div>
        <h2>Filter tree</h2>
        <p class="filter-help">Siblings are OR alternatives. Children are AND constraints.</p>
      </div>
      <div class="search-controls__toolbar">
        <slot name="selection" />
        <button type="button" @click="addRoot">Add filter</button>
        <slot name="save" />
      </div>
    </div>
    <slot name="notice" />

    <div class="filter-tree">
      <p v-if="modelValue.children.length === 0" class="filter-tree__empty">
        No filters. All buffered lines are shown.
      </p>
      <ul v-else class="filter-tree__root" role="tree" aria-label="Search filters">
        <FilterTreeNode
          v-for="node in modelValue.children"
          :key="node.id"
          :node="node"
          :parser-fields="parserFields"
          :selected-id="selectedId"
          @select="selectedId = $event"
          @toggle="toggle"
        />
      </ul>
    </div>

    <div v-if="selected" class="filter-toolbar" aria-label="Selected filter actions">
      <button type="button" @click="commit(addChildFilter(modelValue, selectedId))">Add child (AND)</button>
      <button type="button" class="button--secondary" @click="commit(cloneFilter(modelValue, selectedId))">Clone</button>
      <button type="button" class="button--secondary" :disabled="!moves.up" @click="move('up')">Move up</button>
      <button type="button" class="button--secondary" :disabled="!moves.down" @click="move('down')">Move down</button>
      <button type="button" class="button--secondary" :disabled="!moves.indent" @click="move('indent')">Make child</button>
      <button type="button" class="button--secondary" :disabled="!moves.outdent" @click="move('outdent')">Move out</button>
      <button type="button" class="button--danger" @click="commit(removeFilter(modelValue, selectedId))">Delete</button>
    </div>

    <section v-if="selected" class="filter-editor" aria-labelledby="filter-editor-title">
      <h3 id="filter-editor-title">Edit selected filter</h3>
      <FilterCondition
        :model-value="selected"
        :removable="false"
        :parser-fields="parserFields"
        @update:model-value="emit('update:modelValue', updateFilter(modelValue, selectedId, $event))"
      />
    </section>

    <div class="filter-actions">
      <button v-if="!editorOnly" type="submit" :disabled="disabled || invalid">Apply</button>
      <button type="button" class="button--secondary" @click="emit('clear')">Clear</button>
      <span v-if="searching" role="status">Searching... Apply restarts; Clear cancels.</span>
    </div>
    <p v-if="error" class="message message--error" role="alert">{{ error }}</p>
  </form>
</template>
