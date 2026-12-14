<script setup>
import { filterSummary } from "@/filterTree.js";

defineProps({
  node: { type: Object, required: true },
  selectedId: { type: String, default: null },
  level: { type: Number, default: 1 },
  parserFields: { type: Array, default: () => [] },
});
const emit = defineEmits(["select", "toggle"]);
</script>

<template>
  <li
    class="filter-tree__item"
    role="treeitem"
    :aria-level="level"
    :aria-selected="node.id === selectedId"
  >
    <div class="filter-tree__row" :class="{ 'filter-tree__row--selected': node.id === selectedId }">
      <span class="filter-tree__branch" aria-hidden="true">{{ level === 1 ? "OR" : "AND" }}</span>
      <input
        :id="`enabled-${node.id}`"
        class="filter-tree__enabled"
        type="checkbox"
        :checked="node.enabled !== false"
        :aria-label="`${node.enabled === false ? 'Enable' : 'Disable'} ${filterSummary(node, parserFields)}`"
        @change="emit('toggle', node.id)"
      >
      <button
        type="button"
        class="filter-tree__label"
        :class="{ 'filter-tree__label--disabled': node.enabled === false }"
        @click="emit('select', node.id)"
      >
        {{ filterSummary(node, parserFields) }}
      </button>
    </div>
    <ul v-if="node.children?.length" class="filter-tree__children" role="group">
      <FilterTreeNode
        v-for="child in node.children"
        :key="child.id"
        :node="child"
        :selected-id="selectedId"
        :level="level + 1"
        :parser-fields="parserFields"
        @select="emit('select', $event)"
        @toggle="emit('toggle', $event)"
      />
    </ul>
  </li>
</template>
