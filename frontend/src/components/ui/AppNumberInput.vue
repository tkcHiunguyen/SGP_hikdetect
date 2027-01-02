<script setup>
import { computed, useTemplateRef } from 'vue'
import AppButton from './AppButton.vue'
import { useNumberStep } from './useNumberStep.js'

const value = defineModel({ type: [Number, null], required: true })
const emit = defineEmits(['commit'])

const props = defineProps({
  label: { type: String, required: true },
  unit: String,
  min: Number,
  max: Number,
  displayMax: Number,
  step: { type: Number, default: 1 },
  increment: { type: Number, default: 1 },
  precision: Number,
  compact: Boolean,
  disabled: Boolean,
  live: Boolean,
})

const input = useTemplateRef('input')
// Display a nominal upper limit without rounding the model used for +/- and arrow keys.
const displayValue = computed(() => {
  if (props.displayMax != null && props.displayMax !== props.max && value.value === props.max) return props.displayMax
  if (value.value === null || props.precision == null) return value.value
  const rounded = Number(value.value.toFixed(props.precision))
  return rounded < props.min || rounded > props.max ? value.value : rounded
})
const { handleIncrement, handleKeydown } = useNumberStep(value, props, displayValue)

// Manual entry. An unchanged rounded display must not replace the precise device value.
function isValidInput(field) {
  const next = field.valueAsNumber
  return Number.isFinite(next) && field.validity.valid
    && (props.max == null || next <= props.max || (props.displayMax != null && next === props.displayMax))
}

function handleInput(field) {
  if (!props.live || props.disabled || !isValidInput(field)) return
  const raw = field.value.trim()
  if (!raw || raw.endsWith('.') || String(field.valueAsNumber) !== raw) return
  if (field.valueAsNumber !== value.value) value.value = field.valueAsNumber
}

function handleChange(field, commit = true) {
  if (!props.disabled && isValidInput(field)) {
    if (commit && field.valueAsNumber === displayValue.value) return
    value.value = field.valueAsNumber
    if (commit) emit('commit')
  } else {
    field.value = displayValue.value ?? ''
  }
}

// Enter confirms an existing +/- draft immediately without rounding an unchanged display value.
function handleEnter(field) {
  if (props.disabled) return
  if (!isValidInput(field)) {
    field.value = displayValue.value ?? ''
    return
  }
  if (field.valueAsNumber !== displayValue.value) value.value = field.valueAsNumber
  emit('commit')
}

// Use native step alignment when the device supplies a fixed increment.
function handleStep(direction) {
  if (props.disabled || !Number.isFinite(value.value)) return
  if (props.step == null) return handleIncrement(direction)
  const field = input.value
  field.value = value.value
  field.stepUp(direction)
  handleChange(field, false)
}
</script>

<template>
  <div class="flex min-w-0 items-center gap-[3px]">
    <AppButton :variant="compact ? 'parameter' : 'outline'" icon-only :aria-label="'Decrease ' + label"
      :disabled="disabled || !Number.isFinite(value) || value <= (props.min ?? -Infinity)" @click="handleStep(-1)">−</AppButton>
    <label class="number-field flex min-w-0 flex-1 items-center gap-1" :class="{ compact }">
      <input
        ref="input"
        class="min-w-0 flex-1 border-0 bg-transparent p-0 text-right"
        type="number"
        :aria-label="unit ? label + ' (' + unit + ')' : label"
        :value="displayValue"
        :placeholder="value === null ? '—' : undefined"
        :min="min"
        :max="displayMax ?? max"
        :step="step ?? 'any'"
        :disabled="disabled"
        @keydown.enter="handleEnter($event.currentTarget)"
        @keydown="handleKeydown"
        @input="handleInput($event.currentTarget)"
        @change="handleChange($event.currentTarget)"
      />
      <span v-if="unit" aria-hidden="true">{{ unit }}</span>
    </label>
    <AppButton :variant="compact ? 'parameter' : 'outline'" icon-only :aria-label="'Increase ' + label"
      :disabled="disabled || !Number.isFinite(value) || value >= (props.max ?? Infinity)" @click="handleStep(1)">+</AppButton>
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
.number-field.compact {
  min-height: var(--hk-parameter-height);
  padding-inline: 6px;
  background: var(--hk-panel-bg);
  color: var(--hk-accent-ink);
  font-size: var(--hk-font-size-panel-body);
  font-weight: 700;
}
.number-field:focus-within { outline: 2px solid var(--hk-accent-ink); }
input { appearance: textfield; outline: none; font: inherit; font-variant-numeric: tabular-nums; color: inherit; }
input::-webkit-inner-spin-button, input::-webkit-outer-spin-button { appearance: none; margin: 0; }
</style>
