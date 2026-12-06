<script setup>
import { apiFetch as fetch } from "../auth.js";
import { computed, onMounted, ref, watch } from "vue";
import SourceFileButton from "@/components/SourceFileButton.vue";

const props = defineProps({
  loading: { type: Boolean, required: true },
  selected: { type: Object, default: null },
});
const emit = defineEmits(["load", "upload"]);
const locations = ref([]);
const refreshing = ref(false);
const errorMessage = ref("");
const searchQuery = ref("");
const openLocations = ref(new Set());

const normalizedSearch = computed(() => searchQuery.value.trim().toLocaleLowerCase());
const filteredLocations = computed(() => {
  if (!normalizedSearch.value) return locations.value;

  return locations.value.map((location) => ({
    ...location,
    files: location.files.flatMap((file) => {
      if (file.name.toLocaleLowerCase().includes(normalizedSearch.value)) return [file];

      const rolledFiles = file.rolled_files?.filter((rolled) =>
        rolled.name.toLocaleLowerCase().includes(normalizedSearch.value)
      ) ?? [];
      return rolledFiles.length ? [{ ...file, rolled_files: rolledFiles }] : [];
    }),
  }));
});

function containsSelectedFile(location) {
  return selectedLocation(location.id) && location.files.some((file) =>
    file.name === selectedFilename() ||
    file.rolled_files?.some((rolled) => rolled.name === selectedFilename())
  );
}

function selectedLocation(locationId) {
  return props.selected?.locationId === locationId;
}

function selectedFilename() {
  return props.selected?.filename;
}

async function loadLocationFiles(location) {
  const target = locations.value.find((l) => l.id === location.id);
  if (!target || target.loading) return;
  target.loading = true;
  target.error = null;
  target.failed = false;
  try {
    const response = await fetch(`/api/locations/${encodeURIComponent(target.id)}/files`);
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    if (!response.ok) {
      const fallback = target.is_remote
        ? "This remote location could not be listed."
        : "This location could not be listed. Check its path and read permissions.";
      throw new Error(payload?.error || fallback);
    }
    const current = locations.value.find((l) => l.id === target.id);
    if (current) {
      current.files = payload?.files || [];
      current.error = payload?.error || null;
      current.loaded = true;
      current.failed = Boolean(payload?.error);
    }
  } catch (error) {
    const current = locations.value.find((l) => l.id === target.id);
    if (current) {
      current.error = error instanceof Error ? error.message : "This location could not be listed.";
      current.loaded = true;
      current.failed = true;
    }
  } finally {
    const current = locations.value.find((l) => l.id === target.id);
    if (current) {
      current.loading = false;
    }
  }
}

function checkImmediateLoads() {
  if (props.selected?.locationId) {
    const loc = locations.value.find((l) => l.id === props.selected.locationId);
    if (loc && loc.is_remote && !loc.loaded && !loc.loading && !loc.failed) {
      loadLocationFiles(loc);
    }
  }
  if (normalizedSearch.value) {
    for (const loc of locations.value) {
      if (loc.is_remote && !loc.loaded && !loc.loading && !loc.failed) {
        loadLocationFiles(loc);
      }
    }
  }
  for (const locationId of openLocations.value) {
    const loc = locations.value.find((l) => l.id === locationId);
    if (loc && loc.is_remote && !loc.loaded && !loc.loading && !loc.failed) {
      loadLocationFiles(loc);
    }
  }
}

function onDetailsToggle(location, event) {
  const target = locations.value.find((l) => l.id === location.id);
  if (!target) return;
  if (event.target.open) {
    openLocations.value.add(target.id);
    if (target.is_remote && (!target.loaded || target.failed) && !target.loading) {
      target.failed = false;
      loadLocationFiles(target);
    }
  } else {
    openLocations.value.delete(target.id);
  }
}

async function refresh() {
  refreshing.value = true;
  errorMessage.value = "";
  try {
    const response = await fetch("/api/locations");
    if (!response.ok) throw new Error("Log locations could not be listed.");
    const payload = await response.json();
    const previousLocationsById = new Map(locations.value.map((loc) => [loc.id, loc]));
    locations.value = payload.locations.map((loc) => {
      const prev = previousLocationsById.get(loc.id);
      const isRemote = Boolean(loc.is_remote);
      if (isRemote) {
        if (prev && prev.loading) {
          return {
            ...loc,
            is_remote: true,
            files: prev.files,
            loaded: prev.loaded,
            loading: true,
            failed: false,
            error: prev.error,
          };
        }
        return {
          ...loc,
          is_remote: true,
          files: [],
          loaded: false,
          loading: false,
          failed: false,
          error: null,
        };
      }
      return {
        ...loc,
        is_remote: false,
        loaded: true,
        loading: false,
        failed: false,
        error: loc.error || null,
      };
    });
    checkImmediateLoads();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Log locations could not be listed.";
  } finally {
    refreshing.value = false;
  }
}

watch(() => props.selected, () => {
  checkImmediateLoads();
}, { immediate: true });

watch(normalizedSearch, (search) => {
  if (search) {
    checkImmediateLoads();
  }
});

onMounted(refresh);
</script>

<template>
  <aside class="file-locations" aria-label="Log file locations" :aria-busy="refreshing">
    <div class="file-locations__heading">
      <h2>Files</h2>
      <div class="file-locations__actions">
        <button type="button" class="button--secondary" :disabled="loading" @click="emit('upload')">
          Upload file
        </button>
        <button
          type="button"
          class="button--secondary"
          :disabled="refreshing || loading"
          @click="refresh"
        >
          Refresh files
        </button>
      </div>
    </div>
    <input
      v-model="searchQuery"
      type="search"
      class="file-locations__search"
      aria-label="Search files"
      placeholder="Search files"
    >
    <p v-if="refreshing" class="file-locations__notice" role="status">Listing files...</p>
    <p v-if="errorMessage" class="message message--error" role="alert">
      {{ errorMessage }} Refresh to try again.
    </p>
    <p
      v-if="!refreshing && !errorMessage && !locations.length"
      class="file-locations__notice"
    >
      No log locations configured. Add locations to log-view-web.yaml and restart the server.
      You can still upload a file.
    </p>
    <details
      v-for="location in filteredLocations"
      :key="location.id"
      class="file-location"
      :open="normalizedSearch || containsSelectedFile(location) || (selectedLocation(location.id) && !location.loaded) ? true : undefined"
      @toggle="onDetailsToggle(location, $event)"
    >
      <summary>
        <span class="file-location__name">{{ location.name }}</span>
        <span class="file-location__path">{{ location.base_path }}</span>
        <span v-if="location.error" class="file-location__unavailable">Unavailable</span>
      </summary>
      <p v-if="location.loading" class="file-locations__notice" role="status">Listing files...</p>
      <p v-else-if="location.error" class="message message--error" role="alert">{{ location.error }}</p>
      <p v-else-if="location.loaded && !location.files.length" class="file-locations__notice">
        {{ normalizedSearch ? "No files match your search." : "No matching files." }}
      </p>
      <ul v-else-if="location.files.length" class="file-location__files">
        <li v-for="file in location.files" :key="file.name">
          <SourceFileButton
            :file="file"
            :disabled="loading || refreshing || location.loading"
            :selected="selected?.locationId === location.id && selected?.filename === file.name"
            @load="emit('load', { locationId: location.id, filename: file.name })"
          />
          <details
            v-if="file.rolled_files?.length"
            class="rolled-files"
            :open="normalizedSearch || file.rolled_files.some((rolled) =>
              selected?.locationId === location.id && selected?.filename === rolled.name
            ) ? true : undefined"
          >
            <summary :aria-label="`Rolled files for ${file.name}`">
              Rolled files ({{ file.rolled_files.length }})
            </summary>
            <ul class="file-location__files">
              <li v-for="rolled in file.rolled_files" :key="rolled.name">
                <SourceFileButton
                  :file="rolled"
                  :disabled="loading || refreshing || location.loading"
                  :selected="selected?.locationId === location.id && selected?.filename === rolled.name"
                  @load="emit('load', { locationId: location.id, filename: rolled.name })"
                />
              </li>
            </ul>
          </details>
        </li>
      </ul>
    </details>
  </aside>
</template>
