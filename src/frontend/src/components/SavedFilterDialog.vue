<script setup>
import { computed, onMounted, ref, shallowRef } from "vue";
import SearchFilters from "@/components/SearchFilters.vue";
import { newGroup, validationError } from "@/search.js";
import { copyTree, filterApi, scopeLabels } from "@/savedFilters.js";

const props = defineProps({
  filters: { type: Array, required: true },
  initialFilter: { type: Object, default: null },
  expression: { type: Object, required: true },
  source: { type: Object, default: null },
  manage: { type: Boolean, default: false },
  parserFields: { type: Array, default: () => [] },
});
const emit = defineEmits(["close", "saved", "deleted"]);
const dialog = ref(null);
const editing = shallowRef(props.initialFilter);
const tree = shallowRef(copyTree(props.expression));
const name = ref(props.initialFilter?.name ?? "");
const scope = ref(props.initialFilter?.scope ?? (props.source ? "file" : "all"));
const busy = ref(false);
const errorMessage = ref("");
const status = ref("");
const selectedId = ref(props.initialFilter?.id ?? "");
const canSave = computed(() => name.value.trim() && !validationError(tree.value));
const changedScope = computed(() => scope.value !== editing.value?.scope);

function selectFilter() {
  const filter = props.filters.find((item) => item.id === selectedId.value);
  if (!filter) return;
  editing.value = filter;
  tree.value = copyTree(filter.expression);
  name.value = filter.name;
  scope.value = filter.scope;
  errorMessage.value = "";
  status.value = "";
}

async function save(create) {
  busy.value = true;
  errorMessage.value = "";
  status.value = "";
  try {
    const payload = { name: name.value, scope: scope.value, expression: tree.value };
    if (scope.value !== "all" && (create || changedScope.value)) payload.source = props.source;
    const saved = await filterApi(create ? "" : `/${encodeURIComponent(editing.value.id)}`, {
      method: create ? "POST" : "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    editing.value = saved;
    selectedId.value = saved.id;
    name.value = saved.name;
    emit("saved", saved, !props.manage);
    if (!props.manage) dialog.value.close();
    else status.value = "Filter saved.";
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    busy.value = false;
  }
}

async function remove() {
  if (!window.confirm(`Delete saved filter "${editing.value.name}"? This cannot be undone.`)) return;
  busy.value = true;
  errorMessage.value = "";
  status.value = "";
  try {
    const id = editing.value.id;
    await filterApi(`/${encodeURIComponent(id)}`, { method: "DELETE" });
    emit("deleted", id);
    editing.value = null;
    selectedId.value = "";
    name.value = "";
    tree.value = newGroup();
    status.value = "Filter deleted.";
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    busy.value = false;
  }
}

onMounted(() => dialog.value.showModal());
</script>

<template>
  <dialog ref="dialog" class="configuration-dialog" aria-labelledby="saved-filter-title"
    @cancel="busy && $event.preventDefault()" @close="emit('close')">
    <div class="configuration-dialog__heading">
      <h2 id="saved-filter-title">{{ manage ? "Manage saved filter trees" : "Save filter tree" }}</h2>
      <button type="button" :disabled="busy" autofocus @click="dialog.close()">Close filters</button>
    </div>
    <p v-if="!manage" class="filter-help">
      {{ initialFilter ? `Selected tree: ${initialFilter.name}.` : "Unsaved tree." }}
      Bookmarks restore this browser's draft when available, otherwise the saved tree. Saving is optional.
    </p>
    <fieldset class="saved-filter-editor" :disabled="busy">
      <template v-if="manage">
        <label for="managed-filter">All saved filter trees</label>
        <select id="managed-filter" v-model="selectedId" @change="selectFilter">
          <option value="" disabled>Select a filter to manage</option>
          <option v-for="filter in filters" :key="filter.id" :value="filter.id">
            {{ filter.name }} - {{ scopeLabels[filter.scope] }}{{ filter.target ? ` (${filter.target.key})` : "" }}
          </option>
        </select>
        <p v-if="!filters.length">No saved filter trees.</p>
      </template>
      <template v-if="!manage || editing">
        <label for="filter-name">Filter name</label>
        <input id="filter-name" v-model="name" maxlength="100" required />
        <label for="filter-scope">Available for</label>
        <select id="filter-scope" v-model="scope">
          <option value="file" :disabled="!source && editing?.scope !== 'file'">{{ scopeLabels.file }}</option>
          <option value="family" :disabled="!source?.locationId && editing?.scope !== 'family'">{{ scopeLabels.family }}</option>
          <option value="all">{{ scopeLabels.all }}</option>
        </select>
        <p class="filter-help">
          {{ editing && !changedScope && editing.target
            ? `Saved target: ${editing.target.key}`
            : scope === "all" ? "Available for every log file." : `Target: ${source?.filename ?? "Load a file first."}` }}
          Changing to a file scope or saving a new filter uses the currently loaded file.
          Family scope uses configured rolled-file rules and is unavailable for uploads.
        </p>
        <SearchFilters v-if="manage" v-model="tree" :disabled="false" :searching="false"
          :parser-fields="parserFields" editor-only @clear="tree = newGroup()" />
        <div class="filter-actions">
          <button v-if="editing" type="button" :disabled="!canSave" @click="save(false)">Update saved filter</button>
          <button v-if="!manage" type="button" :disabled="!canSave" @click="save(true)">Save as new filter</button>
          <button v-if="manage && editing" type="button" class="button--danger" @click="remove">Delete saved filter</button>
        </div>
      </template>
    </fieldset>
    <p v-if="errorMessage" class="message message--error" role="alert">{{ errorMessage }}</p>
    <p v-if="status" role="status">{{ status }}</p>
  </dialog>
</template>
