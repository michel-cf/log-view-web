<script setup>
import { computed, useId } from "vue";

import { fields, validationError } from "@/search.js";

const props = defineProps({
  modelValue: { type: Object, required: true },
  removable: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue", "remove"]);
const id = useId();
const error = computed(() => validationError(props.modelValue));

function update(changes) {
  emit("update:modelValue", { ...props.modelValue, ...changes });
}

function changeField(field) {
  emit("update:modelValue", {
    ...props.modelValue,
    field,
    operator: Object.keys(fields[field].operators)[0],
    value: "",
    end: undefined,
  });
}
</script>

<template>
  <div class="filter-condition">
    <div class="filter-condition__inputs">
      <label>
        Field
        <select :value="modelValue.field" @change="changeField($event.target.value)">
          <option v-for="(field, key) in fields" :key="key" :value="key">{{ field.label }}</option>
        </select>
      </label>
      <label>
        Operator
        <select :value="modelValue.operator" @change="update({ operator: $event.target.value })">
          <option v-for="(label, key) in fields[modelValue.field].operators" :key="key" :value="key">
            {{ label }}
          </option>
        </select>
      </label>
      <label class="filter-condition__value">
        {{ modelValue.operator === "between" ? "Start" : "Value" }}
        <input
          type="text"
          :value="modelValue.value"
          :placeholder="modelValue.field === 'date_time' ? 'YYYY-MM-DDTHH[:MM[:SS[,mmm]]]' : ''"
          :list="modelValue.field === 'level' ? `${id}-levels` : undefined"
          :aria-invalid="Boolean(error)"
          :aria-describedby="`${id}-help ${id}-error`"
          @input="update({ value: $event.target.value })"
        >
      </label>
      <label v-if="modelValue.operator === 'between'" class="filter-condition__value">
        End
        <input
          type="text"
          :value="modelValue.end ?? ''"
          placeholder="YYYY-MM-DDTHH[:MM[:SS[,mmm]]]"
          :aria-invalid="Boolean(error)"
          :aria-describedby="`${id}-help ${id}-error`"
          @input="update({ end: $event.target.value })"
        >
      </label>
      <button v-if="removable" type="button" class="button--secondary" @click="emit('remove')">Remove condition</button>
    </div>
    <datalist :id="`${id}-levels`">
      <option v-for="level in ['TRACE', 'DEBUG', 'INFO', 'WARN', 'WARNING', 'ERROR', 'FATAL']" :key="level" :value="level" />
    </datalist>
    <p :id="`${id}-help`" class="filter-help">
      <template v-if="modelValue.field === 'date_time'">
        Local date-time; minutes, seconds, and milliseconds are optional. Range endpoints are inclusive.
      </template>
      <template v-else-if="modelValue.field === 'transaction_id'">
        Enter the ID without txId=. Equals matches the complete ID, case-sensitively.
        Lines without a parsed transaction ID do not match.
      </template>
      <template v-else-if="modelValue.operator === 'wildcard'">
        Whole-message match: * = any text, ? = one character. Escape literals with \*, \?, or \\.
      </template>
      <template v-else-if="modelValue.operator === 'regex'">
        JavaScript regex, without / delimiters or flags. Use ^ and $ for anchors.
      </template>
      <template v-else-if="modelValue.field === 'message'">
        Case-sensitive literal text. Continuation lines and stack traces are part of the preceding parsed message.
      </template>
      <template v-else>Case-sensitive literal text; spaces are preserved.</template>
    </p>
    <p :id="`${id}-error`" class="filter-error" :role="error ? 'alert' : undefined">{{ error }}</p>
  </div>
</template>
