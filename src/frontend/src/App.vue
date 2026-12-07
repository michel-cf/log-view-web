<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { apiFetch as fetch } from "./auth.js";

import FileSelector from "@/components/FileSelector.vue";
import FileLocations from "@/components/FileLocations.vue";
import FileHistory from "@/components/FileHistory.vue";
import FileConfigurationDialog from "@/components/FileConfigurationDialog.vue";
import LogViewer from "@/components/LogViewer.vue";
import SearchFilters from "@/components/SearchFilters.vue";
import ConfigurationDialog from "@/components/ConfigurationDialog.vue";
import SavedFilterDialog from "@/components/SavedFilterDialog.vue";
import { appliesTo, copyTree, filterApi, scopeLabels } from "@/savedFilters.js";
import { fields, newGroup, validationError } from "@/search.js";
import { createSearchRunner, SearchCancelledError } from "@/searchRunner.js";
import { createLiveTail, mergeTail } from "@/liveTail.js";
import { readFileHistory, recordFileHistory } from "@/fileHistory.js";

const props = defineProps({
  authControls: { type: Boolean, default: false },
  authBusy: { type: Boolean, default: false },
  authError: { type: String, default: "" },
});
const emit = defineEmits(["signout"]);

const logView = shallowRef(null);
const errorMessage = ref("");
const historyError = ref("");
const fileHistory = shallowRef([]);
const isLoading = ref(false);
const selectedSource = shallowRef(null);
const loadedUpload = shallowRef(null);
const uploadOpen = ref(false);
const configurationOpen = ref(false);
const fileConfigurationOpen = ref(false);
const formatsRevision = ref(0);
const expression = shallowRef(newGroup());
const savedFilters = shallowRef([]);
const selectedFilter = shallowRef(null);
const filtersError = ref("");
const draftError = ref("");
let initializing = true;
const filterDialog = ref("");
const filtersLoading = ref(false);
const filterSource = computed(() => selectedSource.value
  ?? (loadedUpload.value ? { kind: "upload", filename: loadedUpload.value.name } : null));
const availableFilters = computed(() => savedFilters.value.filter((item) => appliesTo(item, logView.value?.filter_context)));
const filterModified = computed(() => selectedFilter.value
  && JSON.stringify(expression.value) !== JSON.stringify(selectedFilter.value.expression));
const matchedLines = shallowRef(null);
let appliedExpression = null;
let dataVersion = 0;
let loadVersion = 0;
let disposed = false;
const searchError = ref("");
const isSearching = ref(false);
const runner = createSearchRunner();
let searchVersion = 0;
const visibleLines = computed(() => {
  const lines = logView.value?.lines ?? [];
  return matchedLines.value ?? lines;
});
const liveStatus = ref("");
const liveError = ref("");
const liveTail = createLiveTail({
  onUpdate(update) {
    logView.value = mergeTail(logView.value, update);
    dataVersion += 1;
    if (appliedExpression && !isSearching.value && !isLoading.value) runAppliedSearch();
  },
  onStatus(status) {
    liveStatus.value = status;
    liveError.value = "";
  },
  onError(error) {
    liveStatus.value = "Live updates interrupted";
    liveError.value = error;
  },
});

function startLive() {
  if (disposed) return;
  liveStatus.value = "";
  liveError.value = "";
  if (selectedSource.value && logView.value?.live) {
    liveTail.start(
      selectedSource.value, logView.value.parser_format, logView.value.line_buffer_size,
    );
  }
}

function cancelSearch() {
  searchVersion += 1;
  runner.cancel();
  isSearching.value = false;
}

function draftKey() {
  const url = new URL(window.location.href);
  return `log-view-web:filter-draft:${JSON.stringify([
    url.pathname, ...["location", "file", "filter"].map((name) => url.searchParams.get(name)),
  ])}`;
}

function persistDraft() {
  try {
    window.localStorage.setItem(draftKey(), JSON.stringify(expression.value));
    draftError.value = "";
  } catch (error) {
    draftError.value = `Could not store the filter draft in this browser: ${error.message}`;
  }
}

function editExpression(tree) {
  expression.value = tree;
  persistDraft();
}

function isDraftNode(node) {
  return node && typeof node.id === "string" && typeof node.enabled === "boolean"
    && Object.hasOwn(fields, node.field) && Object.hasOwn(fields[node.field].operators, node.operator)
    && typeof node.value === "string" && (node.end === undefined || typeof node.end === "string")
    && Array.isArray(node.children) && node.children.every(isDraftNode);
}

async function restoreDraft(key = draftKey()) {
  try {
    const stored = window.localStorage.getItem(key);
    if (stored === null) return;
    const tree = JSON.parse(stored);
    if (!tree || tree.operator !== "OR" || !Array.isArray(tree.children)
      || !tree.children.every(isDraftNode)) {
      throw new Error("The stored filter tree is invalid.");
    }
    expression.value = tree;
    draftError.value = "";
  } catch (error) {
    draftError.value = `Could not restore the filter draft from this browser: ${error.message}`;
    return;
  }
  await applySearch();
}

function clearSearch(persist = true) {
  cancelSearch();
  expression.value = newGroup();
  matchedLines.value = null;
  appliedExpression = null;
  searchError.value = "";
  selectedFilter.value = null;
  updateFilterUrl(false);
  if (persist) persistDraft();
}

function updateFilterUrl(persist = true) {
  const url = new URL(window.location.href);
  if (selectedFilter.value) url.searchParams.set("filter", selectedFilter.value.id);
  else url.searchParams.delete("filter");
  window.history.replaceState(window.history.state, "", url);
  if (persist && !initializing) persistDraft();
}

async function fetchFilters() {
  filtersLoading.value = true;
  filtersError.value = "";
  try {
    savedFilters.value = (await filterApi()).filters;
    return true;
  } catch (error) {
    filtersError.value = error.message;
    return false;
  } finally {
    filtersLoading.value = false;
  }
}

async function retryFilters() {
  if (await fetchFilters()) {
    const id = new URLSearchParams(window.location.search).get("filter");
    if (id) await selectFilter(id, true);
  }
}

async function selectFilter(id, restore = false) {
  filtersError.value = "";
  if (!id) {
    selectedFilter.value = null;
    updateFilterUrl();
    return;
  }
  const filter = savedFilters.value.find((item) => item.id === id);
  if (!filter || !appliesTo(filter, logView.value?.filter_context)) {
    filtersError.value = filter
      ? "This saved filter is not available for the loaded file. Load a matching file and select it again."
      : "The saved filter no longer exists.";
    return;
  }
  selectedFilter.value = filter;
  expression.value = copyTree(filter.expression);
  updateFilterUrl(!restore);
  await applySearch();
  if (restore) await restoreDraft();
}

async function filterSaved(filter, useSaved) {
  const wasModified = filterModified.value;
  savedFilters.value = [...savedFilters.value.filter((item) => item.id !== filter.id), filter]
    .sort((a, b) => a.name.localeCompare(b.name));
  if (useSaved || (selectedFilter.value?.id === filter.id && !wasModified)) {
    if (appliesTo(filter, logView.value?.filter_context)) await selectFilter(filter.id);
    else {
      selectedFilter.value = null;
      updateFilterUrl();
    }
  } else if (selectedFilter.value?.id === filter.id) {
    selectedFilter.value = appliesTo(filter, logView.value?.filter_context) ? filter : null;
    updateFilterUrl();
  }
}

function filterDeleted(id) {
  savedFilters.value = savedFilters.value.filter((item) => item.id !== id);
  if (selectedFilter.value?.id === id) {
    selectedFilter.value = null;
    updateFilterUrl();
  }
}

async function openFilterDialog(mode) {
  if (await fetchFilters()) filterDialog.value = mode;
}

async function applySearch() {
  if (!logView.value || isLoading.value) return;
  cancelSearch();
  searchError.value = validationError(expression.value);
  if (searchError.value) return;
  await runAppliedSearch(copyTree(expression.value));
}

async function runAppliedSearch(tree = appliedExpression) {
  const version = searchVersion;
  isSearching.value = true;
  try {
    // Coalesce live updates while the worker runs, including multiline continuations.
    while (version === searchVersion) {
      const revision = dataVersion;
      const lines = logView.value.lines;
      const indices = await runner.run(lines, tree);
      if (version !== searchVersion) return;
      appliedExpression = tree;
      matchedLines.value = indices.map((index) => lines[index]);
      searchError.value = "";
      if (revision !== dataVersion) continue;
      break;
    }
  } catch (error) {
    if (version === searchVersion && !(error instanceof SearchCancelledError)) {
      searchError.value = error.message;
    }
  } finally {
    if (version === searchVersion) isSearching.value = false;
  }
}

onBeforeUnmount(() => {
  disposed = true;
  loadVersion += 1;
  cancelSearch();
  liveTail.stop();
});

function updateSourceUrl(source) {
  const url = new URL(window.location.href);
  if (source) {
    url.searchParams.set("location", source.locationId);
    url.searchParams.set("file", source.filename);
  } else {
    url.searchParams.delete("location");
    url.searchParams.delete("file");
  }
  window.history.replaceState(window.history.state, "", url);
}

function loadFile(file, settings = {}) {
  const body = new FormData();
  body.append("file", file);
  if (settings.parserFormat !== undefined) body.append("parser_format", settings.parserFormat);
  if (settings.lineBufferSize !== undefined) {
    body.append("line_buffer_size", settings.lineBufferSize);
  }
  return loadLog("/api/log", { method: "POST", body }, null, file);
}

function openUpload() {
  errorMessage.value = "";
  uploadOpen.value = true;
}

function openHistoryEntry(entry) {
  if (isLoading.value) return;
  if (entry.reference.kind === "upload") {
    openUpload();
  } else {
    loadSource({
      locationId: entry.reference.locationId,
      filename: entry.reference.filename,
    });
  }
}

async function uploadFile(file) {
  if (await loadFile(file)) uploadOpen.value = false;
}

function loadSource(source, settings = {}) {
  return loadLog(`/api/locations/${encodeURIComponent(source.locationId)}/log`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: source.filename,
      parser_format: settings.parserFormat,
      line_buffer_size: settings.lineBufferSize,
    }),
  }, source);
}

async function applyFileSettings(settings) {
  let applied = false;
  if (selectedSource.value) applied = await loadSource(selectedSource.value, settings);
  else if (loadedUpload.value) applied = await loadFile(loadedUpload.value, settings);
  if (applied) fileConfigurationOpen.value = false;
}

function parserSaved(parserId) {
  formatsRevision.value += 1;
  if (logView.value?.parser_format === parserId) {
    if (selectedSource.value) loadSource(selectedSource.value);
    else if (loadedUpload.value) loadFile(loadedUpload.value);
  }
}

function rememberFile(source, upload, payload) {
  try {
    recordFileHistory(source ? {
      location: payload.location.name,
      filename: source.filename,
      reference: { kind: "location", locationId: source.locationId, filename: source.filename },
    } : {
      location: "Uploaded files",
      filename: upload.name,
      reference: {
        kind: "upload", filename: upload.name, size: upload.size, lastModified: upload.lastModified,
      },
    });
    historyError.value = "";
  } catch (error) {
    historyError.value = `Could not store the file history in this browser: ${error.message}`;
  }
}

async function loadLog(url, options, source, upload = null) {
  if (disposed || isLoading.value) return;
  const version = ++loadVersion;
  let loaded = false;
  cancelSearch();
  liveTail.stop();
  errorMessage.value = "";
  isLoading.value = true;

  try {
    const response = await fetch(url, options);
    if (disposed) return false;
    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload.error || "The log file could not be loaded.");
    }

    const previousFilter = selectedFilter.value;
    clearSearch(false);
    logView.value = payload;
    dataVersion += 1;
    selectedSource.value = source;
    loadedUpload.value = upload;
    updateSourceUrl(source);
    if (previousFilter && appliesTo(previousFilter, payload.filter_context)) {
      selectedFilter.value = previousFilter;
      expression.value = copyTree(previousFilter.expression);
      updateFilterUrl(false);
    }
    if (!initializing) persistDraft();
    rememberFile(source, upload, payload);
    loaded = true;
    return true;
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : "The log file could not be loaded.";
    return false;
  } finally {
    isLoading.value = false;
    if (loaded && selectedFilter.value) await applySearch();
    else if (!loaded && appliedExpression) await runAppliedSearch();
    if (version === loadVersion && !isLoading.value) startLive();
  }
}

onMounted(async () => {
  try {
    fileHistory.value = readFileHistory();
  } catch (error) {
    historyError.value = `Could not restore the file history from this browser: ${error.message}`;
  }
  const key = draftKey();
  try {
    const params = new URLSearchParams(window.location.search);
    const locationId = params.get("location");
    const filename = params.get("file");
    const filterId = params.get("filter");
    const filtersReady = await fetchFilters();
    if (disposed) return;
    if (locationId && filename) {
      const loaded = await loadSource({ locationId, filename });
      if (!loaded) return;
    }
    if (filterId) {
      if (filtersReady) await selectFilter(filterId);
      else {
        const url = new URL(window.location.href);
        url.searchParams.set("filter", filterId);
        window.history.replaceState(window.history.state, "", url);
      }
    }
    if (key === draftKey()) await restoreDraft(key);
  } finally {
    initializing = false;
  }
});
</script>

<template>
  <main class="app-shell">
    <header class="app-header">
      <div>
        <p class="eyebrow">Local plain-text viewer</p>
        <h1>Log View Web</h1>
      </div>
      <div class="filter-actions">
        <button type="button" :disabled="isLoading || filtersLoading" @click="openFilterDialog('manage')">
          Manage saved filters
        </button>
        <button type="button" :disabled="isLoading" @click="configurationOpen = true">
          Configuration
        </button>
        <template v-if="props.authControls">
          <button type="button" :disabled="props.authBusy" @click="emit('signout')">Sign out</button>
          <p v-if="props.authError" class="message message--error" role="alert">{{ props.authError }}</p>
        </template>
      </div>
    </header>

    <ConfigurationDialog
      v-if="configurationOpen"
      :log-view="logView"
      :loading="isLoading"
      @close="configurationOpen = false"
      @saved="parserSaved"
    />

    <FileConfigurationDialog
      v-if="fileConfigurationOpen && logView"
      :log-view="logView"
      :loading="isLoading"
      :revision="formatsRevision"
      @apply="applyFileSettings"
      @close="fileConfigurationOpen = false"
    />

    <SavedFilterDialog
      v-if="filterDialog"
      :filters="savedFilters"
      :initial-filter="filterDialog === 'save' ? selectedFilter : null"
      :expression="expression"
      :source="filterSource"
      :manage="filterDialog === 'manage'"
      @close="filterDialog = ''"
      @saved="filterSaved"
      @deleted="filterDeleted"
    />

    <div class="workspace">
      <FileLocations :loading="isLoading" :selected="selectedSource" @load="loadSource" @upload="openUpload" />
      <div class="workspace__viewer">
        <FileSelector
          v-if="uploadOpen"
          :loading="isLoading"
          :error="errorMessage"
          @load="uploadFile"
          @close="uploadOpen = false"
        />

        <p v-if="errorMessage && !uploadOpen" class="message message--error" role="alert">
          {{ errorMessage }}
        </p>
        <p v-if="historyError" class="message message--error" role="alert">{{ historyError }}</p>

        <SearchFilters
          :model-value="expression"
          :disabled="!logView || isLoading"
          :searching="isSearching"
          :error="searchError"
          @update:model-value="editExpression"
          @apply="applySearch"
          @clear="clearSearch()"
        >
          <template #selection>
            <select id="saved-filter" class="saved-filter-select" aria-label="Named filter tree"
              :title="selectedFilter ? `${selectedFilter.name} - ${scopeLabels[selectedFilter.scope]}` : 'Named filter tree'"
              :value="selectedFilter?.id ?? ''"
              :disabled="isLoading || filtersLoading" @change="selectFilter($event.target.value)">
              <option value="">Unsaved tree</option>
              <option v-for="filter in availableFilters" :key="filter.id" :value="filter.id">
                {{ filter.name }} - {{ scopeLabels[filter.scope] }}
              </option>
            </select>
          </template>
          <template #save>
            <button type="button" :disabled="isLoading || filtersLoading || !!validationError(expression)"
              @click="openFilterDialog('save')">Save filter tree</button>
            <button v-if="filterModified" type="button" class="button--secondary"
              :disabled="isLoading || filtersLoading"
              @click="selectFilter(selectedFilter.id)">Revert to saved version</button>
          </template>
          <template #notice>
            <p v-if="filterModified" class="filter-help">Unsaved changes.</p>
            <p v-if="draftError" class="message message--error" role="alert">{{ draftError }}</p>
            <p v-if="filtersError" class="message message--error" role="alert">{{ filtersError }}</p>
            <button v-if="filtersError" type="button" :disabled="filtersLoading" @click="retryFilters">Retry saved filters</button>
          </template>
        </SearchFilters>

        <LogViewer
          :log-view="logView"
          :visible-lines="visibleLines"
          :loading="isLoading"
          :live-status="liveStatus"
          :live-error="liveError"
          @configure="fileConfigurationOpen = true"
        >
          <template #empty>
            <FileHistory :entries="fileHistory" :loading="isLoading" @load="openHistoryEntry" />
          </template>
        </LogViewer>
      </div>
    </div>
  </main>
</template>
