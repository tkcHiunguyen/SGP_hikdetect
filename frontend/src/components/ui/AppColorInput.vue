<script setup>
import { computed } from 'vue'
import AppButton from './AppButton.vue'
import AppNumberInput from './AppNumberInput.vue'
import AppPopover from './AppPopover.vue'

defineProps({ label: { type: String, required: true }, disabled: Boolean, grayscale: Boolean })
const color = defineModel({ type: [String, Number, null], required: true })
const swatch = computed(() => Number.isInteger(color.value)
  ? `rgb(${color.value} ${color.value} ${color.value})` : undefined)

// The grayscale picker accepts only a single 8-bit gray value.
function handleGray(value) {
  color.value = value
}
</script>

<template>
  <AppPopover v-if="grayscale" :label="label" align="end">
    <template #trigger="{ triggerProps }">
      <AppButton v-bind="triggerProps" variant="parameter" :disabled="disabled"
        :aria-label="`Pick ${label}${color == null ? '' : ', ' + color}`">
        <span class="gray-swatch" :style="{ backgroundColor: swatch }" aria-hidden="true" />
        <span aria-hidden="true">{{ color ?? '—' }}</span>
      </AppButton>
    </template>
    <AppNumberInput class="w-32 max-w-full" :label="label" :model-value="color" compact :min="0" :max="255"
      :disabled="disabled" @update:model-value="handleGray" />
  </AppPopover>
  <label v-else class="flex items-center justify-between gap-3 text-sm">
    {{ label }}
    <input
      v-model="color"
      type="color"
      :disabled="disabled"
      class="h-7 w-10 cursor-pointer rounded-[var(--hk-radius)] border border-solid border-[var(--hk-hairline)] bg-transparent p-0"
    />
  </label>
</template>

<style scoped>
.gray-swatch {
  inline-size: 1rem;
  block-size: .75rem;
  border: 1px solid var(--hk-hairline);
  border-radius: 2px;
  background: var(--hk-hairline);
}
</style>
