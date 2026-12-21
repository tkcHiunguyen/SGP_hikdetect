<script setup>
const value = defineModel({ type: Number, required: true })

defineProps({
  label: { type: String, required: true },
  min: { type: Number, default: 0 },
  max: { type: Number, default: 100 },
  step: { type: Number, default: 1 },
  disabled: Boolean,
})
</script>

<template>
  <input
    v-model.number="value"
    class="block w-full min-w-0 accent-[var(--hk-primary)]"
    type="range"
    :aria-label="label"
    :min="min"
    :max="max"
    :step="step"
    :disabled="disabled"
  />
</template>
