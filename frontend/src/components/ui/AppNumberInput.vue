<script setup>
import { useTemplateRef } from 'vue'
import AppButton from './AppButton.vue'

const value = defineModel({ type: Number, required: true })

const props = defineProps({
  label: { type: String, required: true },
  unit: String,
  min: Number,
  max: Number,
  step: { type: Number, default: 1 },
  disabled: Boolean,
})

const input = useTemplateRef('input')

// Manual entry. Restore the last accepted value on invalid input.
function handleChange(field) {
  if (Number.isFinite(field.valueAsNumber) && field.validity.valid) {
    value.value = field.valueAsNumber
  } else {
    field.value = value.value
  }
}

// Decrease and Increase buttons use the input's native step and limits.
function handleStep(direction) {
  const field = input.value
  field.value = value.value
  if (direction < 0) field.stepDown()
  else field.stepUp()
  handleChange(field)
}
</script>

<template>
  <div class="flex min-w-0 items-center gap-1">
    <AppButton variant="outline" icon-only :aria-label="'Decrease ' + label"
      :disabled="disabled || value <= (props.min ?? -Infinity)" @click="handleStep(-1)">−</AppButton>
    <label class="number-field flex min-w-0 flex-1 items-center gap-1">
      <input
        ref="input"
        class="min-w-0 flex-1 bg-transparent text-right tabular-nums"
        type="number"
        :aria-label="unit ? label + ' (' + unit + ')' : label"
        :value="value"
        :min="min"
        :max="max"
        :step="step"
        :disabled="disabled"
        @change="handleChange($event.currentTarget)"
      />
      <span v-if="unit" aria-hidden="true">{{ unit }}</span>
    </label>
    <AppButton variant="outline" icon-only :aria-label="'Increase ' + label"
      :disabled="disabled || value >= (props.max ?? Infinity)" @click="handleStep(1)">+</AppButton>
  </div>
</template>

<style scoped>
.number-field {
  min-height: var(--hk-compact-control-height);
  padding-inline: 4px;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  font-size: .875rem;
}
.number-field:focus-within { outline: 2px solid var(--hk-accent-ink); }
input { appearance: textfield; outline: none; }
input::-webkit-inner-spin-button, input::-webkit-outer-spin-button { appearance: none; margin: 0; }
</style>
